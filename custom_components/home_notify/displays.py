"""Explicit, event-driven tablet wake & MYHS hash navigation."""
import asyncio
import logging
import time
import secrets
from urllib.parse import urlencode

from .const import DOMAIN
from .custom_audio import sound_kind
from .display_security import PinGate, choose_path, music_start, split_ids
from .rules import CRITICAL, UNKNOWN

_LOGGER = logging.getLogger(__name__)
HUB = "home_notify_display_hub"
DISPLAY_CATEGORIES = {
    "alarm":"Einbruchalarm", "firealarm":"Feuer/Rauch/Gas", "water":"Wasser", "modes":"Alarm-/Hausmodus geändert",
    "doorbell":"Klingel", "calls":"Telefon", "wake_alarm":"Wecker", "weather":"Wetterwarnung",
    "windows":"Fenster", "doors":"Türen", "away":"Abwesenheitswarnung", "warnings":"Fehler/Warnungen",
    "finished":"Vorgang beendet", "reminder":"Erinnerung", "manual":"Eigene Meldung",
    "battery":"Batterie", "offline":"Gerät offline", "energy":"Energie", "cooling":"Kühlhinweis",
    "humidity":"Luftfeuchte", "vehicles":"Fahrzeug", "morning":"Morgen", "goodnight":"Gute Nacht",
    "updates":"Update", "processes":"Vorgang", "outdoor":"Außenbereich", "sensorcheck":"Sensorprüfung",
    "service":"Wartung", "newdevice":"Neues Gerät", "suggest":"Vorschlag",
}

class DisplayHub:
    """Only subscribed, explicitly addressed browsers get navigation commands."""
    def __init__(self, hass):
        self.hass = hass
        self.listeners = {}
        self.pending = {}
        self.current = {}
        self.pin_gates = {}
        self.last_config = {}

    def routes(self, browser):
        return [p for p in self.hass.data.get(DOMAIN, {}).values()
                if any(browser in r["browser_ids"] for r in p.display_routes())]

    def configure(self,browser):
        routes = [(p,r) for p in self.routes(browser) for r in p.display_routes() if browser in r["browser_ids"]]
        if not routes:
            return {"action":"settings","eco_minutes":0,"brightness":10,"hold":False}
        p,room = routes[0]
        hold = p.settings["display_enabled"] and p.settings["display_hold_presence"] and p.display_allowed("presence") and any(
            getattr(self.hass.states.get(e),"state",None) == "on" for e in room["presence"])
        return {"action":"settings","eco_minutes":p.settings["display_eco_minutes"] if p.settings["display_enabled"] else 0,
                "brightness":p.settings["display_eco_brightness"],"hold":hold,"alarm_hold":self.critical_pending(browser)}

    def control(self,browser,payload):
        for callback in list(self.listeners.get(browser,())):
            callback(payload)

    def subscribe(self, browser, callback):
        self.listeners.setdefault(browser, set()).add(callback)
        config = self.configure(browser)
        self.last_config[browser] = config
        callback(config)
        item = self.pending.get(browser)
        if item and item[0] > time.monotonic() and self.is_current(item[1]):
            callback(item[1])
            self.pending.pop(browser,None)
        def remove():
            listeners = self.listeners.get(browser, set())
            listeners.discard(callback)
            if not listeners:
                self.listeners.pop(browser, None)
        return remove

    def is_current(self, payload):
        """Do not show a stale alarm event after it was resolved or acknowledged."""
        if payload.get("event_id"):
            profile = self.hass.data.get(DOMAIN, {}).get(payload["profile"])
            record = profile.records.get(payload["event_id"]) if profile else None
            return bool(record and record.get("incident") == payload.get("incident")
                        and not record.get("condition_cleared") and not record.get("ack"))
        return True

    def critical_pending(self, browser):
        p = self.current.get(browser)
        return bool(p and p.get("critical") and self.is_current(p))

    def publish(self, browser, payload):
        if not payload.get("critical") and self.critical_pending(browser):
            return
        if payload.get("event_id") and not self.is_current(payload):
            return
        self.current[browser] = payload
        listeners = list(self.listeners.get(browser, ()))
        if not listeners:
            self.pending[browser] = (time.monotonic() + (300 if payload.get("critical") else 30), payload)
        else:
            self.pending.pop(browser,None)
        for callback in listeners:
            callback(payload)

    def update(self, profile):
        # Push only changed Eco settings/hold state, not periodic duplicate traffic.
        for browser in tuple(self.listeners):
            if profile in self.routes(browser):
                config = self.configure(browser)
                if self.last_config.get(browser) != config:
                    self.last_config[browser]=config
                    self.control(browser,config)
        # Acknowledgement/resolution changes the card but never closes a user's other popup.
        for browser, payload in list(self.current.items()):
            if payload.get("profile") == profile.entry.entry_id and payload.get("event_id") and not self.is_current(payload):
                for callback in list(self.listeners.get(browser, ())):
                    callback({"action":"status", "profile":payload["profile"], "event_id":payload["event_id"],
                              "incident":payload["incident"]})
                self.pending.pop(browser, None)
                self.current.pop(browser, None)

class Displays:
    def display_routes(self):
        s = self.settings
        main = {k:s.get("display_" + k, []) for k in ("presence","music_players","screen_switches",
                "android_actions","legacy_actions","kiosk_actions","ios_actions","browser_ids")}
        main["browser_ids"] = split_ids(main["browser_ids"])
        main.update({k:s.get("display_" + k, "") for k in ("default_path","music_path","alarm_path","message_path")})
        main["name"] = "Standard"
        rooms = [main, *(dict(room) for room in s.get("display_room_routes", []))]
        for room in rooms:
            room.setdefault("categories", s["display_categories"])
            room.setdefault("kiosk_actions", [])
        return rooms

    def display_allowed(self, kind, critical=False):
        if self.stopping or not self.settings["enabled"]:
            return False
        if critical or kind == "wake":
            return True
        if self.settings["display_respect_quiet"] and self.quiet("manual"):
            return False
        if self.settings["display_respect_guest"] and self.guest_mode_active():
            return False
        # Actual room presence is stronger evidence than person trackers. Explicit
        # mode changes can also be shown as the last resident leaves.
        return kind in {"presence","modes"} or not self.settings["display_home_only"] or not self.nobody_home()

    def display_spawn(self, coroutine):
        task = self.hass.async_create_task(coroutine)
        if task is not None:
            self.signal_tasks.add(task)
            task.add_done_callback(self.signal_tasks.discard)

    def display_state(self, old, new):
        if not self.settings["display_enabled"] or old is None or old.state in UNKNOWN or new.state in UNKNOWN:
            return
        rooms = self.display_routes()
        is_player = any(new.entity_id in room["music_players"] for room in rooms)
        buffered = False
        if is_player:
            if new.state == "buffering" and old.state in {"idle","paused","off","standby","on"}:
                self.display_music_buffer[new.entity_id] = time.monotonic()
            elif new.state != "buffering":
                buf_at = self.display_music_buffer.pop(new.entity_id,-1e9)
                buffered = time.monotonic() - buf_at < 30
        for room in rooms:
            if new.entity_id in room["presence"]:
                hub = self.hass.data[HUB]
                for browser in room["browser_ids"]:
                    config = hub.configure(browser)
                    if hub.last_config.get(browser) != config:
                        hub.last_config[browser]=config
                        hub.control(browser,config)
                if old.state == "off" and new.state == "on":
                    self.display_spawn(self.display_presence(room))
            if new.entity_id in room["music_players"] and music_start(old.state, new.state, new.attributes.get("media_content_type"),buffered):
                self.display_spawn(self.display_music(room, new.entity_id, new.last_changed))

    def display_debounce(self, key, seconds):
        now = time.monotonic()
        if now - self.display_last.get(key, -1e9) < seconds:
            return False
        self.display_last[key] = now
        return True

    async def display_presence(self, room):
        if not self.display_allowed("presence") or not self.display_debounce(("presence",room["name"]),30):
            return
        await self.display_wake(room, "presence")

    async def display_music(self, room, entity, changed):
        # Short sounds, notifications and quick play/pause transitions do not wake displays.
        await asyncio.sleep(4)
        state = self.hass.states.get(entity)
        if (not state or state.state != "playing" or state.last_changed != changed
                or not music_start("idle",state.state,state.attributes.get("media_content_type"))
                or not self.display_allowed("music") or not self.display_debounce(("music",room["name"]),20)):
            return
        # Do not mistake a Adaptive Notification Sonos announcement for music.
        if self.speak_lock.locked() or self.critical_audio_active:
            return
        await self.display_wake(room, "music", title="Musik läuft",
                                message=str(state.attributes.get("media_title") or state.name)[:160],
                                player=entity)

    def display_ios_targets(self, event):
        if not self.settings["display_enabled"]:
            return []
        kind = sound_kind(event)
        if not self.display_allowed(kind,event.category in CRITICAL):
            return []
        return list(dict.fromkeys(a for r in self.display_routes() if kind in r["categories"] for a in r["ios_actions"]))

    def display_event_selected(self, event):
        if not self.settings["display_enabled"]:
            return False
        kind = sound_kind(event)
        return any(kind in r["categories"] and any(r[k] for k in ("browser_ids","screen_switches","android_actions","legacy_actions","kiosk_actions"))
                   for r in self.display_routes()) and self.display_allowed(kind,event.category in CRITICAL)

    def display_event_url(self,event,record,action):
        kind = sound_kind(event)
        room = next((r for r in self.display_routes() if action in r["ios_actions"] and kind in r["categories"]),None)
        if room is None:
            return ""
        path = choose_path(room,kind)
        # Native panel is a reliable fallback after tapping an iPad push; a fully qualified
        # dashboard path with #hash opens the user's own MYHS popup.
        if path.startswith("/"):
            base,sep,frag = path.partition("#")
            params = urlencode({"hn_profile":self.entry.entry_id,"hn_event":event.key,"hn_incident":record["incident"]})
            return base + ("&" if "?" in base else "?") + params + (sep+frag if sep else "")
        return "/home-notify-display?" + urlencode({"hn_profile":self.entry.entry_id,"hn_event":event.key,"hn_incident":record["incident"]})

    async def display_event(self,event,incident):
        kind = sound_kind(event)
        critical = event.category in CRITICAL
        record = self.records.get(event.key)
        if not record or record.get("incident") != incident or record.get("ack") or record.get("condition_cleared"):
            return
        for room in self.display_routes():
            if kind in room["categories"]:
                await self.display_wake(room,kind,title=event.title,message=event.message,critical=critical,
                                        event_id=event.key,incident=incident)

    async def display_wake(self, room, kind, title="", message="", critical=False,
                           event_id="", incident="", player="", legacy_action=""):
        """Hardware wake and optional frontend navigation are independent."""
        if not self.display_allowed(kind,critical):
            return
        hub = self.hass.data[HUB]
        browsers = room["browser_ids"]
        path = choose_path(room,kind)
        if (not critical or event_id.startswith("manual:test_")) and any(hub.critical_pending(b) for b in browsers):
            path = ""
            # Presence can wake the display, but should not replace an alarm.
            if kind != "presence" and kind != "wake":
                return
        async def service(domain, action, data):
            if not self.hass.services.has_service(domain,action):
                _LOGGER.debug("Display action not configured: %s.%s",domain,action)
                return
            await self.call(domain,action,data)
        async def android(action):
            domain, name = action.split(".",1)
            await service(domain,name,{"message":"command_screen_on"})
            # Full local URL can open the Companion app; hash-only navigation uses the bridge.
            if self.settings["display_android_foreground"] and path.startswith("/"):
                await service(domain,name,{"message":"command_webview","data":{"command":path}})
        async def legacy(action):
            domain,name = action.split(".",1)
            tag = "hn_wake_" + secrets.token_hex(6)
            # Explicitly selected wake-only push for wall panels/iPads; never clear real notifications.
            await service(domain,name,{"message":"Wakeup Screen","data":{"push":{"sound":{"name":"default","critical":1,"volume":0}},"tag":tag}})
            try:
                await asyncio.sleep(2)
            finally:
                await service(domain,name,{"message":"clear_notification","data":{"tag":tag}})
        async def kiosk(action):
            domain,name = action.split(".",1)
            await service(domain,name,{"message":"kiosk_hide_screensaver"})
        configured = room["android_actions"] or room["legacy_actions"] or room["kiosk_actions"] or room["screen_switches"]
        legacies = room["legacy_actions"] or ([legacy_action] if legacy_action and not configured else [])
        tasks = [android(a) for a in room["android_actions"]]
        tasks += [kiosk(a) for a in room["kiosk_actions"] if a not in room["android_actions"]]
        tasks += [legacy(a) for a in legacies if a not in room["android_actions"] and a not in room["kiosk_actions"]]
        tasks += [service("switch","turn_on",{"entity_id":e}) for e in room["screen_switches"]
                  if getattr(self.hass.states.get(e),"state",None) == "off"]
        if kind == "music" and self.settings["display_music_ios_push"]:
            # Genuine iPad push, no critical/silent wake workaround. Tap to open the configured view.
            link = path if path.startswith("/") else ("/?more-info-entity-id=" + player if player else "/home-notify-display")
            for action in room["ios_actions"]:
                domain,name = action.split(".",1)
                tasks.append(service(domain,name,{"title":title,"message":message,"data":{"url":link,"clickAction":link,"tag":"hn_display_music","push":{"sound":"none"}}}))
        if browsers and not path:
            for browser in browsers:
                hub.control(browser,{"action":"wake"})
        if path and browsers:
            payload = {"action":"open", "profile":self.entry.entry_id,"kind":kind,"path":path,
                       "event_id":event_id,"incident":incident,"player":player,"critical":critical}
            # Store a bounded pending navigation before hardware wake: reconnect can retrieve it once.
            for browser in browsers:
                hub.publish(browser,payload)
        if tasks:
            await asyncio.gather(*tasks,return_exceptions=True)

    async def manual_display(self, room_name="", legacy_action=""):
        # Explicit wake is allowed even with automatic display rules disabled; keep quiet/guest in effect.
        routes = [r for r in self.display_routes() if not room_name or r["name"] == room_name]
        if room_name and not routes:
            raise ValueError("Unknown display room")
        for i, room in enumerate(routes):
            if self.display_debounce(("manual",room["name"]),2):
                await self.display_wake(room,"wake",legacy_action=legacy_action if i == 0 else "")
