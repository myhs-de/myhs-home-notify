"""Small, testable helpers for display routing and acknowledgement PINs."""
import hashlib
import hmac
import re
import secrets
import time
from urllib.parse import urlsplit

PIN_ATTEMPTS = 5
PIN_WINDOW = 300
ROOM_LISTS = ("presence", "music_players", "screen_switches", "android_actions",
              "legacy_actions", "kiosk_actions", "ios_actions", "browser_ids")
ROOM_PATHS = ("default_path", "music_path", "alarm_path", "message_path")
ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,100}$")
ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")

def valid_pin(value):
    return isinstance(value, str) and value.isascii() and value.isdigit() and 6 <= len(value) <= 12

def hash_pin(pin, salt=None):
    if not valid_pin(pin):
        raise ValueError("PIN must contain 6–12 ASCII digits")
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 300_000).hex()
    return f"{salt}:{digest}"

def check_pin(pin, saved):
    if not valid_pin(pin) or not saved:
        return False
    try:
        salt, _ = saved.split(":", 1)
        return hmac.compare_digest(hash_pin(pin, salt), saved)
    except (ValueError, TypeError):
        return False

class PinGate:
    def __init__(self):
        self.attempts = []
    def take(self, now=None):
        now = time.monotonic() if now is None else now
        self.attempts = [at for at in self.attempts if now - at < PIN_WINDOW]
        if len(self.attempts) >= PIN_ATTEMPTS:
            return False
        self.attempts.append(now)
        return True
    def reset(self):
        self.attempts.clear()

def valid_path(path):
    if not isinstance(path, str) or len(path) > 400 or any(ord(x) < 32 for x in path):
        return False
    if not path:
        return True
    if path.startswith("#"):
        return bool(re.fullmatch(r"#[A-Za-z0-9_.-]+", path))
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        return False
    parts = urlsplit(path)
    return not parts.scheme and not parts.netloc

def split_ids(value):
    if isinstance(value, str):
        value = re.split(r"[,\s]+", value.strip())
    if not isinstance(value, list):
        raise ValueError("Browser IDs must be a list")
    return list(dict.fromkeys(x for x in value if isinstance(x,str) and x and ID_RE.fullmatch(x)))

def validate_rooms(value, actions, categories):
    if value in (None, {}, []):
        return []
    if not isinstance(value, list) or len(value) > 20:
        raise ValueError("Use a list of up to 20 room objects")
    result = []
    names = {"Standard"}
    for i, raw in enumerate(value):
        if not isinstance(raw, dict) or set(raw) - {"name", "categories", *ROOM_LISTS, *ROOM_PATHS}:
            raise ValueError("Unknown room field")
        room = {"name": str(raw.get("name", f"Raum {i+1}"))[:80]}
        if not room["name"] or room["name"] in names:
            raise ValueError("Room names must be unique")
        names.add(room["name"])
        for key in ROOM_LISTS:
            items = raw.get(key, [])
            if key == "browser_ids":
                parsed = split_ids(items)
                if isinstance(items, list) and len(parsed) != len(set(items)):
                    raise ValueError("Invalid browser ID")
                room[key] = parsed
                continue
            if not isinstance(items, list) or len(items) > 30 or not all(isinstance(x,str) for x in items):
                raise ValueError("Invalid room device list")
            if key.endswith("_actions"):
                if not set(items).issubset(actions):
                    raise ValueError("Unknown mobile app action")
            else:
                prefix = {"presence":"binary_sensor.", "music_players":"media_player.", "screen_switches":"switch."}[key]
                if not all(x.startswith(prefix) and ENTITY_RE.fullmatch(x) for x in items):
                    raise ValueError("Wrong entity type")
            room[key] = list(dict.fromkeys(items))
        for key in ROOM_PATHS:
            path = raw.get(key, "")
            if not valid_path(path):
                raise ValueError("Only local HA paths or MYHS hashes are allowed")
            room[key] = path
        if "categories" in raw:
            selected = raw["categories"]
            if not isinstance(selected,list) or not all(isinstance(x,str) for x in selected) or not set(selected).issubset(categories):
                raise ValueError("Invalid notification categories")
            room["categories"] = list(dict.fromkeys(selected))
        result.append(room)
    return result

def choose_path(room, kind):
    if kind == "music":
        return room.get("music_path", "")
    if kind in {"alarm", "firealarm", "modes"}:
        return room.get("alarm_path", "")
    if kind == "presence" or kind == "wake":
        return room.get("default_path", "")
    return room.get("message_path", "")

def music_start(old, new, media_type, buffered_start=False):
    """No reconnect or track-by-track retrigger."""
    return new == "playing" and (old in {"idle", "paused", "off", "standby", "on"} or old == "buffering" and buffered_start) and str(media_type or "").lower() not in {"video", "movie", "tv", "tvshow", "episode"}
