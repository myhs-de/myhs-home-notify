"""Home Notify entry points and actions."""
import json
from pathlib import Path

import voluptuous as vol
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from . import panel
from .const import DOMAIN, IMAGE_URL
from .manager import SAMPLES, Profile
from .rules import Event

PLATFORMS = [Platform.SENSOR]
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
    await panel.async_register(hass, manifest["version"])

    def get_profile(call):
        person = call.data["person"]
        for profile in profiles.values():
            if profile.person == person:
                return profile
        raise HomeAssistantError(f"Kein Home-Notify-Profil für {person} eingerichtet.")

    async def send(call):
        profile = get_profile(call)
        live = {}
        if call.data.get("live", False):
            live = {"notification_icon": "mdi:progress-clock"}
            if "progress" in call.data:
                live.update({"progress": call.data["progress"], "progress_max": call.data.get("progress_max", 100)})
            if "when" in call.data:
                live.update({"chronometer": True, "when": call.data["when"]})
        ev = Event("manual:" + call.data["event_id"], "manual", call.data["title"], call.data["message"], live, call.data.get("image", ""),
                   urgent=call.data["urgent"], url=call.data.get("url", ""))
        await profile.manual_send(ev, call.data["duration"])

    async def clear(call):
        await get_profile(call).manual_clear(call.data["event_id"])

    async def test(call):
        await get_profile(call).test(call.data["kind"])

    async def reset_learned(call):
        await get_profile(call).reset_learned()

    async def preview(call):
        return get_profile(call).preview()

    async def clear_all(call):
        # Exposed for maintenance; active real conditions can be recreated next scan.
        await get_profile(call).clear_all()

    hass.services.async_register(DOMAIN, "send", send, schema=person_schema({
        vol.Required("event_id"): EVENT_ID,
        vol.Required("title"): cv.string,
        vol.Required("message"): cv.string,
        vol.Optional("image"): image_ref,
        vol.Optional("urgent", default=False): cv.boolean,
        vol.Optional("url"): cv.string,
        vol.Optional("duration", default=0): vol.All(vol.Coerce(int), vol.Range(min=0, max=1440)),
        vol.Optional("live", default=False): cv.boolean,
        vol.Optional("progress"): vol.All(vol.Coerce(int), vol.Range(min=0)),
        vol.Optional("progress_max", default=100): vol.All(vol.Coerce(int), vol.Range(min=1)),
        vol.Optional("when"): vol.Coerce(int),
    }))
    hass.services.async_register(DOMAIN, "clear", clear, schema=person_schema({vol.Required("event_id"): EVENT_ID}))
    hass.services.async_register(DOMAIN, "test", test, schema=person_schema({
        vol.Optional("kind", default="message"): vol.In(["message", "all", *SAMPLES])}))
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
