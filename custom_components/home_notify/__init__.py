"""Adaptive Notification entry points and actions."""
import asyncio
import json
from pathlib import Path

import voluptuous as vol
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from . import panel, display_api, editor
from .display_security import valid_path
from .custom_audio import AUDIO_CATEGORIES
from .const import DOMAIN, IMAGE_URL, TEST_KINDS
from .manager import SAMPLES, Profile
from .rules import Event
from .topics import TOPICS

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]
BUNDLED = {p.stem for p in (Path(__file__).parent / "images").glob("*.jpg")}
EVENT_ID = vol.All(cv.string, vol.Length(min=1, max=200))

def image_ref(value):
    value = cv.string(value)
    if value in BUNDLED:
        return value
    if not value.startswith(("/", "https://", "http://")):
        raise vol.Invalid("Bild muss ein mitgeliefertes Bild sein oder mit /, http:// oder https:// beginnen.")
    return value

def person_schema(extra):
    return vol.Schema({vol.Required("person"): cv.entity_id, **extra})

async def async_setup(hass: HomeAssistant, config):
    profiles = hass.data.setdefault(DOMAIN, {})
    await hass.http.async_register_static_paths([
        StaticPathConfig(IMAGE_URL, str(Path(__file__).parent / "images"), True),
        StaticPathConfig("/home_notify/sounds", str(Path(__file__).parent / "sounds"), True)])

    manifest = json.loads(await hass.async_add_executor_job((Path(__file__).parent / "manifest.json").read_text))
    display_api.register(hass)
    editor.async_register(hass)
    await panel.async_register(hass, manifest["version"])

    def get_profile(call):
        person = call.data["person"]
        for profile in profiles.values():
            if profile.person == person:
                return profile
        raise HomeAssistantError(f"Kein Home-Notify-Profil für {person} eingerichtet.")

    def recipients(call):
        if call.data.get("all_profiles"):
            if call.data.get("person"):
                raise HomeAssistantError("Bitte entweder Person oder alle Profile wählen.")
            if not profiles:
                raise HomeAssistantError("Kein Home-Notify-Profil eingerichtet.")
            return list(profiles.values())
        if not call.data.get("person"):
            raise HomeAssistantError("Bitte eine Person oder alle Profile wählen.")
        return [get_profile(call)]

    async def deliver(call, method, *args):
        chosen = recipients(call)
        results = await asyncio.gather(*(getattr(p, method)(*args) for p in chosen), return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                raise HomeAssistantError("Adaptive Notification konnte nicht alle Profile bedienen.") from result

    targets = {vol.Optional("person"): cv.entity_id,
               vol.Optional("all_profiles", default=False): cv.boolean}

    async def send(call):
        live = {}
        if call.data.get("live", False):
            live = {"notification_icon": "mdi:progress-clock"}
            if "progress" in call.data:
                live.update({"progress": call.data["progress"], "progress_max": call.data.get("progress_max", 100)})
            if "when" in call.data:
                live.update({"chronometer": True, "when": call.data["when"]})
        ev = Event("manual:" + call.data["event_id"], call.data["category"], call.data["title"], call.data["message"], live, call.data.get("image", ""),
                   urgent=call.data["urgent"], url=call.data.get("url", ""),
                   buttons=call.data.get("buttons", []))
        await deliver(call, "manual_send", ev, call.data["duration"])

    async def clear(call):
        await deliver(call, "manual_clear", call.data["event_id"])

    async def announce(call):
        profile = get_profile(call)
        if not profile.settings["enabled"]:
            return
        if call.data["respect_quiet"] and profile.quiet("manual"):
            return
        kind = call.data.get("alarm", "")
        audio = call.data.get("audio", "")
        message = call.data.get("message", "")
        if not message and not audio:
            raise HomeAssistantError("Text oder Audiodatei erforderlich.")
        if audio and not audio.startswith(("media-source://media_source/", "/local/")):
            raise HomeAssistantError("Nur lokale Audiodateien sind zulässig.")
        # An alarm is played at once, also in guest rooms, and uses the volume of its kind.
        category = {"firealarm": "alarm", "gas": "alarm", "co": "alarm"}.get(kind, kind) or "manual"
        ev = Event("manual:announce", category, "Ansage", message,
                   speech=message, speech_only=True)
        if kind and not profile.sound_time(kind):
            lamps = profile.silent_lamps(kind) if call.data["silent_light"] else []
            if lamps:
                profile.queue_output_test(profile.send_signal(ev, lamps, False, profile.settings["silent_alarm_seconds"]))
            return
        await profile.announce(ev, speaker_override=call.data.get("speakers"),
                               gong_override=call.data["gong"], audio_override=audio or None,
                               volume_override=call.data.get("volume"), kind_override=kind)

    async def acknowledge(call):
        if call.context.user_id:
            user = await hass.auth.async_get_user(call.context.user_id)
            if not user or not user.is_admin:
                raise HomeAssistantError("Quittierung am Display erfordert den eingerichteten Code.")
        await deliver(call, "acknowledge", call.data["event_id"])

    async def wake_display(call):
        profile = get_profile(call)
        legacy = call.data.get("legacy_action","")
        if legacy and not legacy.startswith("notify.mobile_app_"):
            raise HomeAssistantError("Nur Mobile-App-Aktionen sind erlaubt.")
        path = call.data.get("path","")
        if not valid_path(path):
            raise HomeAssistantError("Nur lokale HA-Pfade und MYHS-Hashes sind erlaubt.")
        room = call.data.get("room","")
        routes = [r for r in profile.display_routes() if not room or r["name"] == room]
        if not routes:
            raise HomeAssistantError("Displaygruppe nicht gefunden.")
        for i, route in enumerate(routes):
            if not profile.display_debounce(("manual",route["name"]),2):
                continue
            if path:
                route = {**route,"default_path":path}
            await profile.display_wake(route,"wake",legacy_action=legacy if i == 0 else "")

    async def test(call):
        await get_profile(call).test(call.data["kind"], call.data.get("room", ""))

    async def reset_learned(call):
        await get_profile(call).reset_learned()

    async def preview(call):
        return get_profile(call).preview()

    async def clear_all(call):
        # Exposed for maintenance; active real conditions can be recreated next scan.
        await get_profile(call).clear_all()

    hass.services.async_register(DOMAIN, "send", send, schema=vol.Schema({**targets,
        vol.Required("event_id"): EVENT_ID,
        vol.Required("title"): cv.string,
        vol.Required("message"): cv.string,
        vol.Optional("category", default="manual"): vol.In(sorted({c for v in TOPICS.values() for c in v[0]})),
        vol.Optional("image"): image_ref,
        vol.Optional("urgent", default=False): cv.boolean,
        vol.Optional("url"): cv.string,
        # HN_ belongs to the buttons of Adaptive Notification itself.
        vol.Optional("buttons"): vol.All(cv.ensure_list, vol.Length(max=3), [vol.Schema({
            vol.Required("action"): vol.All(cv.string, vol.Match(r"^(?!HN_|URI$)[A-Za-z0-9_]{1,64}$")),
            vol.Required("title"): vol.All(cv.string, vol.Length(min=1, max=40))})]),
        vol.Optional("duration", default=0): vol.All(vol.Coerce(int), vol.Range(min=0, max=1440)),
        vol.Optional("live", default=False): cv.boolean,
        vol.Optional("progress"): vol.All(vol.Coerce(int), vol.Range(min=0)),
        vol.Optional("progress_max", default=100): vol.All(vol.Coerce(int), vol.Range(min=1)),
        vol.Optional("when"): vol.Coerce(int),
    }))
    hass.services.async_register(DOMAIN, "clear", clear, schema=vol.Schema({**targets, vol.Required("event_id"): EVENT_ID}))
    hass.services.async_register(DOMAIN, "announce", announce, schema=person_schema({
        vol.Optional("message"): cv.string,
        vol.Optional("audio"): cv.string,
        vol.Optional("alarm"): vol.In(AUDIO_CATEGORIES),
        vol.Optional("silent_light", default=True): cv.boolean,
        vol.Optional("volume"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
        vol.Optional("speakers"): vol.All(cv.ensure_list, [cv.entity_id]),
        vol.Optional("gong", default=False): cv.boolean,
        vol.Optional("respect_quiet", default=True): cv.boolean,
    }))
    hass.services.async_register(DOMAIN, "wake_display", wake_display, schema=person_schema({
        vol.Optional("room"):cv.string, vol.Optional("path"):cv.string,
        vol.Optional("legacy_action"):cv.string}))
    hass.services.async_register(DOMAIN, "acknowledge", acknowledge, schema=vol.Schema({**targets, vol.Required("event_id"): EVENT_ID}))
    hass.services.async_register(DOMAIN, "test", test, schema=person_schema({
        vol.Optional("kind", default="message"): vol.In(["all", *TEST_KINDS]),
        vol.Optional("room", default=""): cv.string}))
    hass.services.async_register(DOMAIN, "preview", preview, schema=person_schema({}),
                                 supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "reset_learned", reset_learned, schema=person_schema({}))
    hass.services.async_register(DOMAIN, "clear_all", clear_all, schema=person_schema({}))
    return True

async def async_setup_entry(hass, entry):
    profile = Profile(hass, entry)
    hass.data[DOMAIN][entry.entry_id] = profile
    await profile.start()
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await profile.stop()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise
    return True

async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    profile = hass.data[DOMAIN].pop(entry.entry_id)
    await profile.stop()
    return True

async def async_remove_entry(hass, entry):
    from homeassistant.helpers.storage import Store
    store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
    data = await store.async_load() or {}
    profile = Profile(hass, entry)
    profile.records = data.get("records", {})
    profile.history = data.get("history", [])
    await profile.clear_all()
    await store.async_remove()
