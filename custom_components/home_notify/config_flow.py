"""One config entry per person; options are configured through the UI."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector, entity_registry as er
from homeassistant.util import slugify
from .const import DOMAIN, DEFAULTS, CATEGORIES

TEXT_FIELDS = ("custom_image", "sound_normal", "sound_urgent")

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

def settings_schema(actions, settings):
    v = dict(DEFAULTS, **settings)
    def opt(name, widget):
        return vol.Optional(name, default=v[name]), widget
    def text(name):
        # suggested_value instead of default, so the field can be emptied.
        return vol.Optional(name, description={"suggested_value": v[name]}), selector.TextSelector()
    return vol.Schema(dict([
        (vol.Required("actions", default=v.get("actions", [])), select_list(actions)),
        opt("enabled", selector.BooleanSelector()),
        opt("categories", select_list([{"value": k, "label": val} for k, val in CATEGORIES.items()])),
        opt("window_minutes", number_field(1, 120)),
        opt("door_minutes", number_field(1, 120)),
        opt("battery_percent", number_field(1, 50)),
        opt("offline_minutes", number_field(1, 120)),
        opt("relevant_only", selector.BooleanSelector()),
        opt("exclude_entities", entity_list()),
        opt("include_entities", entity_list()),
        opt("offline_entities", entity_list()),
        opt("warning_entities", entity_list(["binary_sensor", "sensor"])),
        opt("process_entities", entity_list(["binary_sensor", "sensor", "timer", "switch", "vacuum"])),
        text("custom_image"),
        text("sound_normal"),
        text("sound_urgent"),
        opt("live_enabled", selector.BooleanSelector()),
        opt("reminder_minutes", number_field(0, 1440)),
        opt("quiet_enabled", selector.BooleanSelector()),
        opt("quiet_start", selector.TimeSelector()),
        opt("quiet_end", selector.TimeSelector()),
    ]))

def cleaned(user_input):
    """The frontend omits emptied text fields; store them as empty."""
    return {**{name: "" for name in TEXT_FIELDS}, **user_input}

def validate(user_input, actions):
    errors = {}
    if not user_input["actions"] or not set(user_input["actions"]).issubset(actions):
        errors["actions"] = "no_devices"
    image = user_input.get("custom_image", "")
    if image and not image.startswith(("/", "https://", "http://")):
        errors["custom_image"] = "invalid_image"
    return errors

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
            user_input = cleaned(user_input)
            errors = validate(user_input, actions)
            if not errors:
                s = self.hass.states.get(self._person)
                return self.async_create_entry(
                    title=s.name if s else self._person,
                    data={"person": self._person, **user_input})
        defaults = {"actions": suggestions(self.hass, self._person, actions)}
        return self.async_show_form(step_id="devices",
            data_schema=settings_schema(actions, user_input or defaults), errors=errors,
            description_placeholders={"person": self._person})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return HomeNotifyOptions()

class HomeNotifyOptions(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        actions = mobile_actions(self.hass)
        v = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            user_input = cleaned(user_input)
            errors = validate(user_input, actions)
            if not errors:
                return self.async_create_entry(data=user_input)
        else:
            v["actions"] = [a for a in v.get("actions", []) if a in actions]
        return self.async_show_form(step_id="init", data_schema=settings_schema(actions, user_input or v), errors=errors)
