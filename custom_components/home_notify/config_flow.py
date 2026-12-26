"""One config entry per person; options are configured through the UI."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector, entity_registry as er
from homeassistant.util import slugify
from .const import DOMAIN, CATEGORIES, DEFAULTS, IMAGE_CATEGORIES

SECTIONS = {
    "general": ["actions", "enabled", "categories", "process_entities", "notify_finished",
                "live_enabled", "reminder_minutes"],
    "recipients": ["home_only", "exclude_areas", "action_buttons", "snooze_minutes", "repeat_minutes"],
    "smart": ["heating_warning", "sensor_check", "sensor_silent_days", "mold_warning", "mold_humidity", "mold_hours", "morning_summary", "morning_time", "trash_evening", "trash_evening_time", "learn_mutes"],
    "extras": ["doorbell_entity", "doorbell_camera", "goodnight_check", "goodnight_time", "goodnight_entities",
               "frost_warning", "frost_temperature"],
    "openings": ["smart_ventilation", "rain_forecast", "open_advice", "window_minutes", "door_minutes",
                 "away_check"],
    "weather": ["weather_entity", "outdoor_temperature", "outdoor_humidity", "rain_entity", "wind_entity",
                "wind_limit", "winter_temperature", "pollen_entities", "pollen_limit"],
    "house": ["mode_entity", "trash_calendars", "trash_start", "trash_end", "vehicle_entities",
              "vehicle_minutes"],
    "devices": ["battery_percent", "offline_entities", "offline_minutes", "warning_entities",
                "power_entities", "power_threshold", "power_idle_minutes"],
    "filter": ["relevant_only", "exclude_entities", "include_entities"],
    "images": ["area_pictures", "custom_image", *("image_" + c for c in IMAGE_CATEGORIES)],
    "sounds": ["sound_normal", "sound_urgent", "sound_battery", "sound_reminder", "sound_modes",
               "critical_alerts", "quiet_enabled", "quiet_start", "quiet_end"],
}
HOME_ONLY = {"windows": "Offene Fenster", "doors": "Offene Türen", "cooling": "Fenster öffnen sinnvoll",
             "processes": "Laufende Vorgänge", "finished": "Vorgang fertig", "battery": "Batterie",
             "updates": "Updates", "reminder": "Erinnerungen"}
START = ["actions", "categories", "weather_entity", "process_entities"]

def mobile_actions(hass):
    return sorted("notify." + x for x in hass.services.async_services().get("notify", {})
                  if x.startswith("mobile_app_"))

def suggestions(hass, person_id, actions):
    """Suggest exact registry/device matches; never assign silently."""
    state = hass.states.get(person_id)
    registry = er.async_get(hass)
    candidates = set()
    for tracker in (state.attributes.get("device_trackers", []) if state else []):
        candidates.add("notify.mobile_app_" + tracker.split(".", 1)[-1])
        entry = registry.async_get(tracker)
        if entry and entry.device_id:
            for other in er.async_entries_for_device(registry, entry.device_id):
                if other.domain == "notify":
                    candidates.add("notify.mobile_app_" + other.entity_id.split(".", 1)[-1])
            from homeassistant.helpers import device_registry as dr
            device = dr.async_get(hass).async_get(entry.device_id)
            if device:
                for name in (device.name, device.name_by_user):
                    if name:
                        candidates.add("notify.mobile_app_" + slugify(name))
    return sorted(candidates.intersection(actions))

def select_list(options, multiple=True):
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=options, multiple=multiple, mode=selector.SelectSelectorMode.DROPDOWN))

def number_field(low, high):
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=low, max=high, step=1, mode=selector.NumberSelectorMode.BOX))

def entity_list(domains=None):
    if domains:
        return selector.EntitySelector(selector.EntitySelectorConfig(
            multiple=True, domain=domains))
    return selector.EntitySelector(selector.EntitySelectorConfig(multiple=True))

def entity_field(*domains, device_class=None):
    config = {"domain": list(domains)}
    if device_class:
        config["device_class"] = device_class
    return selector.EntitySelector(selector.EntitySelectorConfig(**config))

def field(name, actions):
    """Selector of one setting."""
    numbers = {"window_minutes": (1, 120), "door_minutes": (1, 120), "battery_percent": (1, 50),
               "offline_minutes": (1, 120), "reminder_minutes": (0, 1440), "wind_limit": (0, 150),
               "winter_temperature": (0, 25), "pollen_limit": (1, 10), "vehicle_minutes": (1, 720),
               "snooze_minutes": (5, 480), "repeat_minutes": (0, 60), "frost_temperature": (-10, 10),
               "power_threshold": (1, 500), "power_idle_minutes": (1, 30), "sensor_silent_days": (1, 30),
               "mold_humidity": (50, 90), "mold_hours": (1, 48)}
    lists = {"exclude_entities": None, "include_entities": None, "offline_entities": None,
             "warning_entities": ["binary_sensor", "sensor", "siren", "input_boolean"],
             "process_entities": ["binary_sensor", "sensor", "timer", "switch", "vacuum", "input_boolean"],
             "pollen_entities": ["sensor"], "trash_calendars": ["calendar"],
             "vehicle_entities": ["binary_sensor", "lock"], "power_entities": ["sensor"],
             "goodnight_entities": ["light", "switch", "lock", "cover", "binary_sensor", "fan", "input_boolean",
                                    "media_player"]}
    entities = {"weather_entity": entity_field("weather"),
                "outdoor_temperature": entity_field("sensor", device_class="temperature"),
                "outdoor_humidity": entity_field("sensor", device_class="humidity"),
                "rain_entity": entity_field("sensor", "binary_sensor"),
                "wind_entity": entity_field("sensor"),
                "mode_entity": entity_field("alarm_control_panel", "input_select"),
                "doorbell_entity": entity_field("binary_sensor", "event"),
                "doorbell_camera": entity_field("camera")}
    if name == "actions":
        return select_list(actions)
    if name == "categories":
        return select_list([{"value": k, "label": v} for k, v in CATEGORIES.items()])
    if name == "home_only":
        return select_list([{"value": k, "label": v} for k, v in HOME_ONLY.items()])
    if name == "exclude_areas":
        return selector.AreaSelector(selector.AreaSelectorConfig(multiple=True))
    if name in numbers:
        return number_field(*numbers[name])
    if name in lists:
        return entity_list(lists[name])
    if name in entities:
        return entities[name]
    if isinstance(DEFAULTS[name], bool):
        return selector.BooleanSelector()
    if name.endswith(("_start", "_end", "_time")):
        return selector.TimeSelector()
    return selector.TextSelector()

def settings_schema(names, actions, settings):
    v = {**DEFAULTS, **settings}
    schema = {}
    for name in names:
        if name == "actions":
            key = vol.Required(name, default=v.get(name, []))
        elif DEFAULTS[name] == "" or name.startswith("sound_"):
            # suggested_value instead of default, so the field can be emptied.
            key = vol.Optional(name, description={"suggested_value": v[name] or None})
        else:
            key = vol.Optional(name, default=v[name])
        schema[key] = field(name, actions)
    return vol.Schema(schema)

def cleaned(names, user_input):
    """The frontend omits emptied fields; store them as empty."""
    empty = {n: "" for n in names if n != "actions" and isinstance(DEFAULTS[n], str)
             and not n.endswith(("_start", "_end", "_time"))}
    return {**empty, **user_input}

def validate(user_input, actions):
    errors = {}
    if "actions" in user_input and (not user_input["actions"] or not set(user_input["actions"]).issubset(actions)):
        errors["actions"] = "no_devices"
    for name, value in user_input.items():
        if name == "custom_image" or name.startswith("image_"):
            if value and not value.startswith(("/", "https://", "http://")):
                errors[name] = "invalid_image"
    return errors

def preview_text(preview):
    """Markdown overview of monitored and hidden entities."""
    def lines(items, reason=False):
        text = [f"- {i['name']}" + (f" ({i['reason']})" if reason else "") for i in items[:40]]
        if len(items) > 40:
            text.append(f"- … +{len(items) - 40}")
        return "\n".join(text)
    monitored = "\n\n".join(f"**{CATEGORIES[c]} ({len(preview['monitored'][c])})**\n\n{lines(preview['monitored'][c])}"
                            for c in CATEGORIES if preview["monitored"].get(c))
    return {"monitored": monitored or "–", "hidden": lines(preview["hidden"], True) or "–",
            "hidden_count": str(len(preview["hidden"]))}

class HomeNotifyFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            self._person = user_input["person"]
            await self.async_set_unique_id(self._person)
            self._abort_if_unique_id_configured()
            return await self.async_step_devices()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("person"): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="person"))
        }))

    async def async_step_devices(self, user_input=None):
        actions = mobile_actions(self.hass)
        if not actions:
            return self.async_abort(reason="no_devices")
        errors = {}
        if user_input is not None:
            user_input = cleaned(START, user_input)
            errors = validate(user_input, actions)
            if not errors:
                s = self.hass.states.get(self._person)
                return self.async_create_entry(
                    title=s.name if s else self._person,
                    data={"person": self._person, **user_input})
        defaults = {"actions": suggestions(self.hass, self._person, actions)}
        return self.async_show_form(step_id="devices",
            data_schema=settings_schema(START, actions, user_input or defaults), errors=errors,
            description_placeholders={"person": self._person})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return HomeNotifyOptions()

class HomeNotifyOptions(config_entries.OptionsFlowWithReload):
    """Menu with one short form per topic."""

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id="init", menu_options=[*SECTIONS, "preview"])

    async def _section(self, step, user_input):
        names = SECTIONS[step]
        actions = mobile_actions(self.hass)
        stored = {k: v for k, v in {**self.config_entry.data, **self.config_entry.options}.items() if k != "person"}
        errors = {}
        if user_input is not None:
            user_input = cleaned(names, user_input)
            errors = validate(user_input, actions)
            if not errors:
                return self.async_create_entry(data={**stored, **user_input})
        shown = {**stored, **(user_input or {})}
        shown["actions"] = [a for a in shown.get("actions", []) if a in actions]
        return self.async_show_form(step_id=step, data_schema=settings_schema(names, actions, shown), errors=errors)

    async def async_step_preview(self, user_input=None):
        if user_input is not None:
            return await self.async_step_init()
        profile = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        if profile is None:
            return self.async_abort(reason="not_loaded")
        return self.async_show_form(step_id="preview", data_schema=vol.Schema({}), last_step=False,
                                    description_placeholders=preview_text(profile.preview()))

    async def async_step_general(self, user_input=None):
        return await self._section("general", user_input)

    async def async_step_openings(self, user_input=None):
        return await self._section("openings", user_input)

    async def async_step_weather(self, user_input=None):
        return await self._section("weather", user_input)

    async def async_step_house(self, user_input=None):
        return await self._section("house", user_input)

    async def async_step_recipients(self, user_input=None):
        return await self._section("recipients", user_input)

    async def async_step_smart(self, user_input=None):
        return await self._section("smart", user_input)

    async def async_step_extras(self, user_input=None):
        return await self._section("extras", user_input)

    async def async_step_devices(self, user_input=None):
        return await self._section("devices", user_input)

    async def async_step_filter(self, user_input=None):
        return await self._section("filter", user_input)

    async def async_step_images(self, user_input=None):
        return await self._section("images", user_input)

    async def async_step_sounds(self, user_input=None):
        return await self._section("sounds", user_input)
