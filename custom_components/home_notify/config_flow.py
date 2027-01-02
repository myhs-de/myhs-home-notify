"""One config entry per person; options are configured through the UI."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector, entity_registry as er
from homeassistant.util import slugify
from .signals import presence_mode
from .custom_audio import AUDIO_CATEGORIES, with_gas_defaults, audio_reference, stored_audio, library_audio, browsable_selection, media_selection, LOCAL_MEDIA
from .const import DOMAIN, CATEGORIES, DEFAULTS, IMAGE_CATEGORIES, TEST_KINDS
from .displays import DISPLAY_CATEGORIES
from .display_security import valid_path, valid_pin, hash_pin, validate_rooms, split_ids
import re
from .selection import GROUPS, group_of
from .speech_templates import GREETING_DEFAULTS, VARIANTS, CATEGORY_FIELDS, TEMPLATE_DEFAULTS, valid_template
from .topics import TOPICS, OUTPUTS, shown as topic_shown, changes as topic_changes

# Flat pages: nothing is folded away.
PAGES = {
    "output": ["actions", "speakers", "signal_lights", "tts_entity"],
    "home": ["doorbell_entity", "doorbell_camera", "weather_entity", "mode_entity"],
    "selection": ["only_selected", *GROUPS],
    "displays": ["display_enabled","display_categories","display_presence","display_music_players",
                 "display_screen_switches","display_android_actions","display_legacy_actions","display_kiosk_actions","display_ios_actions",
                 "display_browser_ids","display_default_path","display_music_path","display_alarm_path","display_message_path",
                 "display_android_foreground","display_music_ios_push","display_respect_quiet","display_respect_guest",
                 "display_home_only","display_eco_minutes","display_eco_brightness","display_hold_presence","display_pin","display_room_routes"],
    "telephone": ["call_monitor", "call_log", "call_list_entity", "call_show_number",
                  "call_speakers", "call_volume", "call_extra_speakers", "call_extra_door",
                  "call_mode_entity", "call_pause_entity", "call_start", "call_end",
                  "call_extra_start", "call_extra_end"],
    "quiet": ["quiet_enabled", "quiet_start", "quiet_end", "guest_mode_entity", "guest_areas"],
    "delivery": ["enabled", "home_only", "exclude_areas", "action_buttons", "snooze_minutes", "reminder_minutes",
                 "repeat_minutes", "learn_mutes"],
    "speech": ["tts_voice", "tts_speed", "announce_volume", "gong", "announce_presence", "speaker_fallback"],
    "morning_texts": [k for k in GREETING_DEFAULTS if k.startswith("voice_morning_")],
    "night_texts": [k for k in GREETING_DEFAULTS if k.startswith("voice_night_")],
    "situation_texts": list(VARIANTS),
    "category_texts": [*CATEGORY_FIELDS, "voice_category_other"],
    "notification_audio": [k for c in AUDIO_CATEGORIES for k in
                           (c + "_audio_enabled", c + "_audio_media", c + "_audio_upload", c + "_speakers")]
                           + ["wake_alarm_entity", "alarm_trigger_entity", "ack_switches", "ack_switch_event_type", "ack_shared"],
    "alarm_volumes": [c + "_audio_volume" for c in AUDIO_CATEGORIES],
    "alarm_times": [c + "_audio_" + k for c in AUDIO_CATEGORIES for k in ("start", "end")]
                   + ["silent_alarm", "silent_alarm_lights", "silent_alarm_seconds"],
    "alarm_steps": ["alarm_stages", "alarm_outer_entity", "alarm_remote_actions", "heat_entities", "heat_limit"],
    "lights": ["signal_seconds", "light_follow_audio", "window_lights", "window_light_until_closed", "window_light_only_on"],
    "light_restore": ["light_restore_mode", "restore_hue_selects", "restore_hue_scenes", "restore_adaptive_switches"],
    "images": ["area_pictures", "custom_image", "critical_alerts", "sound_normal", "sound_urgent", "sound_battery",
               "sound_reminder", "sound_modes"],
    "pictures": ["image_" + c for c in IMAGE_CATEGORIES],
    "openings": ["window_minutes", "door_minutes", "away_check", "smart_ventilation", "open_advice",
                 "rain_forecast", "rain_delay_minutes", "heating_warning", "winter_temperature"],
    "climate": ["mold_warning", "mold_humidity", "mold_hours", "frost_warning", "frost_temperature", "wind_limit",
                "pollen_limit", "outdoor_temperature", "outdoor_humidity", "rain_entity", "wind_entity",
                "pollen_entities"],
    "finished": ["notify_finished", "process_entities", "power_entities", "power_threshold", "power_idle_minutes",
                 "live_enabled"],
    "energy": ["energy_lights", "energy_devices", "energy_away", "light_minutes", "empty_minutes", "device_minutes",
               "surplus_entity", "surplus_negative", "surplus_watt", "car_plug_entity", "car_charging_entity",
               "car_battery_entity", "car_battery_low", "car_time"],
    "outdoor": ["awning_entities", "shade_entities", "shade_temperature", "irrigation_entities", "irrigation_minutes",
                "sauna_switch", "sauna_temperature", "sauna_ready", "sauna_minutes", "pool_temperature",
                "pool_minimum", "pool_ph"],
    "tech": ["battery_percent", "offline_entities", "offline_minutes", "warning_entities", "water_seconds",
             "sensor_check", "sensor_silent_days", "filter_entities", "filter_rest"],
    "morning_settings": ["morning_summary", "morning_time", "morning_wake_entity", "morning_speakers", "morning_gong"],
    "night_settings": ["goodnight_check", "goodnight_time", "goodnight_trigger_entity", "goodnight_speakers",
                       "goodnight_gong", "goodnight_alarm_entity", "goodnight_alarm_disabled_value",
                       "goodnight_windows", "goodnight_entities", "goodnight_notify_clean"],
    "trash_settings": ["trash_evening", "trash_evening_time", "trash_calendars", "trash_start", "trash_end"],
    "vehicle_settings": ["vehicle_entities", "vehicle_minutes"],
    "filter": ["relevant_only", "exclude_entities", "include_entities"],
}
MENU = ["menu_devices", "menu_topics", "quiet", "menu_test", "menu_advanced"]
ADVANCED_GROUPS = {
    "daily": ["morning_settings", "night_settings", "trash_settings", "vehicle_settings"],
    "audio": ["speech", "alarm_volumes", "alarm_times", "alarm_steps", "notification_audio", "morning_texts", "night_texts", "situation_texts", "category_texts"],
    "lighting": ["lights", "light_restore"],
    "home": ["openings", "climate", "finished", "energy", "outdoor"],
    "maintenance": ["tech", "delivery", "images", "pictures", "filter"],
}
SUBMENUS = {"menu_devices": ["output", "home", "selection", "telephone", "displays"],
            "menu_topics": ["topic_" + name for name in TOPICS],
            "menu_test": ["test", "preview"],
            "menu_advanced": [p for pages in ADVANCED_GROUPS.values() for p in pages]}
HOME_ONLY = {"windows": "Offene Fenster", "doors": "Offene Türen", "cooling": "Fenster öffnen sinnvoll",
             "processes": "Laufende Vorgänge", "finished": "Vorgang fertig", "battery": "Batterie",
             "updates": "Updates", "reminder": "Erinnerungen"}
SIGNAL_CHOICES = {"water": "Wasser", "alarm": "Alarm und Rauch", "doorbell": "Klingel", "windows": "Fenster",
                  "doors": "Türen", "finished": "Fertig", "energy": "Energie", "outdoor": "Garten und Freizeit",
                  "weather": "Wetter", "reminder": "Erinnerungen", "battery": "Batterie"}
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
    numbers = {"window_minutes": (1, 120), "rain_delay_minutes": (0, 60), "door_minutes": (1, 120), "battery_percent": (1, 50),
               "offline_minutes": (1, 120), "reminder_minutes": (0, 1440), "wind_limit": (0, 150),
               "winter_temperature": (0, 25), "pollen_limit": (1, 10), "vehicle_minutes": (1, 720),
               "snooze_minutes": (5, 480), "repeat_minutes": (0, 60), "frost_temperature": (-10, 10),
               "power_threshold": (1, 500), "power_idle_minutes": (1, 30), "sensor_silent_days": (1, 30),
               "mold_humidity": (50, 90), "light_minutes": (10, 1440), "empty_minutes": (5, 240),
               "device_minutes": (10, 1440), "surplus_watt": (200, 20000), "car_battery_low": (5, 90),
               "shade_temperature": (18, 35), "irrigation_minutes": (5, 480), "sauna_ready": (40, 110),
               "sauna_minutes": (30, 720), "pool_minimum": (0, 35), "filter_rest": (0, 100),
               "signal_seconds": (2, 60), "silent_alarm_seconds": (5, 300), "water_seconds": (0, 600), "heat_limit": (35, 100), "announce_volume": (0, 100), "tts_speed": (50, 200), "mold_hours": (1, 48)}
    numbers["call_volume"] = (1, 100)
    numbers.update({"display_eco_minutes": (0,120), "display_eco_brightness": (0,90)})
    lists = {"exclude_entities": None, "include_entities": None, "offline_entities": None,
             "heat_entities": ["sensor", "binary_sensor"],
             "warning_entities": ["binary_sensor", "sensor", "siren", "input_boolean"],
             "process_entities": ["binary_sensor", "sensor", "timer", "switch", "vacuum", "input_boolean"],
             "pollen_entities": ["sensor"], "energy_devices": ["switch", "media_player", "fan", "input_boolean", "light"], "trash_calendars": ["calendar"],
             "awning_entities": ["cover"], "shade_entities": ["cover"], "irrigation_entities": ["switch", "valve"],
             "filter_entities": ["sensor", "binary_sensor"], "signal_lights": ["light"], "selected_entities": None, "window_lights": ["light"], "silent_alarm_lights": ["light"],
             "call_speakers": ["media_player"], "call_extra_speakers": ["media_player"],
             "speakers": ["media_player"], "morning_speakers": ["media_player"], "goodnight_speakers": ["media_player"],
             "vehicle_entities": ["binary_sensor", "lock"], "power_entities": ["sensor"],
             "goodnight_entities": ["light", "switch", "lock", "cover", "binary_sensor", "fan", "input_boolean",
                                    "media_player"]}
    lists.update({c + "_speakers": ["media_player"] for c in AUDIO_CATEGORIES})
    lists["ack_switches"] = ["event", "input_button"]
    entities = {"wake_alarm_entity": entity_field("input_datetime"),"morning_wake_entity": entity_field("event"),"call_monitor": entity_field("sensor"), "call_list_entity": entity_field("input_text"),
                "call_extra_door": entity_field("binary_sensor", "cover"),
                "call_mode_entity": entity_field("alarm_control_panel", "input_select"),
                "call_pause_entity": entity_field("input_boolean", "switch"),
                "weather_entity": entity_field("weather"),
                "guest_mode_entity": entity_field("input_boolean", "switch"),
                "goodnight_trigger_entity": entity_field("input_boolean", "switch"),
                "goodnight_alarm_entity": entity_field("input_datetime"),
                "outdoor_temperature": entity_field("sensor", device_class="temperature"),
                "outdoor_humidity": entity_field("sensor", device_class="humidity"),
                "rain_entity": entity_field("sensor", "binary_sensor"),
                "wind_entity": entity_field("sensor"),
                "mode_entity": entity_field("alarm_control_panel", "input_select"),
                "doorbell_entity": entity_field("binary_sensor", "event"),
                "doorbell_camera": entity_field("camera"),
                "surplus_entity": entity_field("sensor", device_class="power"),
                "car_plug_entity": entity_field("binary_sensor"),
                "car_charging_entity": entity_field("binary_sensor", "sensor"),
                "car_battery_entity": entity_field("sensor", device_class="battery"),
                "sauna_switch": entity_field("switch", "climate", "input_boolean"),
                "sauna_temperature": entity_field("sensor", device_class="temperature"),
                "pool_temperature": entity_field("sensor", device_class="temperature"),
                "pool_ph": entity_field("sensor"), "tts_entity": entity_field("tts")}
    if name == "light_restore_mode":
        return select_list([{"value": "state", "label": "Vorheriger Lichtzustand"},
                            {"value": "hue", "label": "Hue-Szene"},
                            {"value": "adaptive", "label": "Adaptive Lighting"},
                            {"value": "auto", "label": "Automatisch: Adaptive Lighting, sonst Hue-Szene"}], multiple=False)
    if name.endswith("_audio_volume"):
        return selector.NumberSelector(selector.NumberSelectorConfig(
            min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.SLIDER))
    if name == "announce_presence":
        return select_list([{"value": "all", "label": "Immer alle Lautsprecher"},
                            {"value": "prefer", "label": "Bevorzugt bei Präsenz (niemand erkannt: alle)"},
                            {"value": "strict", "label": "Nur bei Präsenz (niemand erkannt: keine Ansage)"}], multiple=False)
    if name == "restore_hue_selects":
        return selector.EntitySelector(selector.EntitySelectorConfig(multiple=True, filter=[{"domain": "select", "integration": "hue"}]))
    if name == "restore_hue_scenes":
        return selector.EntitySelector(selector.EntitySelectorConfig(multiple=True, filter=[{"domain": "scene", "integration": "hue"}]))
    if name == "restore_adaptive_switches":
        return selector.EntitySelector(selector.EntitySelectorConfig(multiple=True, filter=[{"domain": "switch", "integration": "adaptive_lighting"}]))
    if name.endswith("_audio_media"):
        return selector.MediaSelector(selector.MediaSelectorConfig(accept=["audio/*"]))
    if name.endswith("_audio_upload"):
        return selector.FileSelector(selector.FileSelectorConfig(accept=".wav,.mp3"))
    if name == "heat_entities":
        return selector.EntitySelector(selector.EntitySelectorConfig(multiple=True, filter=[
            {"domain": "sensor", "device_class": "temperature"}, {"domain": "binary_sensor", "device_class": "heat"}]))
    if name == "alarm_remote_actions":
        return select_list(actions)
    if name in {"alarm_trigger_entity", "alarm_outer_entity"}:
        return entity_field("siren", "switch", "input_boolean")
    if name in TEMPLATE_DEFAULTS:
        return selector.TextSelector(selector.TextSelectorConfig(multiline=True))
    if name in {"display_android_actions","display_legacy_actions","display_kiosk_actions","display_ios_actions"}:
        return select_list(actions)
    if name == "display_categories":
        return select_list([{"value":k,"label":v} for k,v in DISPLAY_CATEGORIES.items()])
    if name in {"display_presence","display_music_players","display_screen_switches"}:
        return entity_list([{"display_presence":"binary_sensor","display_music_players":"media_player","display_screen_switches":"switch"}[name]])
    if name == "display_room_routes":
        return selector.ObjectSelector()
    if name == "display_pin":
        return selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))
    if name == "actions":
        return select_list(actions)
    if name == "categories":
        return select_list([{"value": k, "label": v} for k, v in CATEGORIES.items()])
    if name in ("light_categories", "speak_categories"):
        return select_list([{"value": k, "label": v} for k, v in SIGNAL_CHOICES.items()])
    if name == "home_only":
        return select_list([{"value": k, "label": v} for k, v in HOME_ONLY.items()])
    if name == "goodnight_windows":
        return selector.EntitySelector(selector.EntitySelectorConfig(multiple=True, filter=[
            {"domain": "binary_sensor", "device_class": "window"},
            {"domain": "cover", "device_class": "window"},
        ]))
    if name in {"exclude_areas", "guest_areas"}:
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
    v["announce_presence"] = presence_mode(v["announce_presence"])
    schema = {}
    for name in names:
        if name == "display_pin":
            key = vol.Optional(name)
        elif name == "actions":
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
        if name in TEMPLATE_DEFAULTS and not valid_template(name, value):
            errors[name] = "invalid_speech_template"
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
    """Devices once, then three switches per topic; everything else is under "advanced"."""

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id="init", menu_options=MENU)

    def _stored(self):
        return with_gas_defaults({k: v for k, v in {**self.config_entry.data, **self.config_entry.options}.items()
                                  if k != "person"})

    def _profile(self):
        return self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)

    async def _page(self, step, user_input):
        names = PAGES[step]
        actions = mobile_actions(self.hass)
        stored, errors = self._stored(), {}
        if user_input is not None:
            user_input = cleaned(names, user_input)
            errors = validate(user_input, actions)
            if step == "displays":
                pin = user_input.pop("display_pin","")
                # Validate and hash the code; no plaintext is ever written to options.
                if pin:
                    if not valid_pin(pin):
                        errors["display_pin"] = "display_invalid_pin"
                    else:
                        user_input["display_pin_hash"] = await self.hass.async_add_executor_job(hash_pin,pin)
                for name in ("display_default_path","display_music_path","display_alarm_path","display_message_path"):
                    if not valid_path(user_input.get(name,"")):
                        errors[name] = "display_invalid_path"
                for name in ("display_android_actions","display_legacy_actions","display_kiosk_actions","display_ios_actions"):
                    if not set(user_input.get(name,[])).issubset(actions):
                        errors[name] = "no_devices"
                try:
                    raw = user_input.get("display_browser_ids","")
                    parsed = split_ids(raw)
                    if len(parsed) != len(set(x for x in re.split(r"[,\s]+",raw.strip()) if x)):
                        raise ValueError("Invalid browser ID")
                    user_input["display_browser_ids"] = ", ".join(parsed)
                    user_input["display_room_routes"] = validate_rooms(user_input.get("display_room_routes",[]),actions,DISPLAY_CATEGORIES)
                except (ValueError,TypeError):
                    errors["base"] = "display_invalid_rooms"
            if step == "notification_audio" and not errors:
                media_form = {c + "_audio_media": user_input.get(c + "_audio_media") for c in AUDIO_CATEGORIES}
                uploads = {c: user_input.pop(c + "_audio_upload", "") for c in AUDIO_CATEGORIES}
                uploads = {c: token for c, token in uploads.items() if token}
                selected = {}
                for c in AUDIO_CATEGORIES:
                    chosen = user_input.pop(c + "_audio_media", "")
                    existing = stored.get(c + "_audio_file", "")
                    if c in uploads:
                        continue  # explicit upload replaces the pre-filled picker
                    if chosen and (not isinstance(chosen, dict) or chosen.get("media_content_id") != existing
                                   or user_input.get(c + "_audio_enabled")):
                        try:
                            result = await self.hass.async_add_executor_job(
                                library_audio, self.hass.config.media_dirs, c, chosen)
                            # Re-selecting a saved sound must not silently enable a disabled toggle.
                            if isinstance(chosen, dict) and chosen.get("media_content_id") == existing:
                                result[c + "_audio_enabled"] = bool(user_input.get(c + "_audio_enabled"))
                            selected.update(result)
                        except Exception:
                            errors[c + "_audio_media"] = "invalid_library_audio"
                    elif user_input.get(c + "_audio_enabled") and not existing:
                        errors[c + "_audio_enabled"] = "audio_missing"
                if not errors:
                    user_input.update(selected)
                    if uploads:
                        try:
                            user_input.update(await self.hass.async_add_executor_job(
                                stored_audio, self.hass, self.config_entry.entry_id, uploads))
                        except Exception:
                            errors["base"] = "invalid_audio"
                if errors:
                    user_input.update({k: v for k, v in media_form.items() if v})
            if not errors:
                return self.async_create_entry(data={**stored, **user_input})
        shown = {**stored, **(user_input or {})}
        shown.pop("display_pin",None)
        shown.pop("display_pin_hash",None)
        shown["actions"] = [a for a in shown.get("actions", []) if a in actions]
        if step == "notification_audio":
            for c in AUDIO_CATEGORIES:
                existing = shown.get(c + "_audio_file", "")
                if not shown.get(c + "_audio_media") and existing.startswith(LOCAL_MEDIA):
                    name = shown.get(c + "_audio_name") or existing.rsplit("/", 1)[-1]
                    mime = "audio/wav" if existing.lower().endswith(".wav") else "audio/mpeg"
                    shown[c + "_audio_media"] = media_selection(existing, name, mime)
                elif shown.get(c + "_audio_media"):
                    shown[c + "_audio_media"] = browsable_selection(shown[c + "_audio_media"])
                # Never resend consumed upload tokens or prefill the upload selector.
                shown.pop(c + "_audio_upload", None)
        schema = settings_schema(names, actions, shown)
        voices = self._voices(shown.get("tts_entity")) if step == "speech" else []
        if voices:
            schema.schema["tts_voice"] = selector.SelectSelector(selector.SelectSelectorConfig(
                options=voices, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN))
        return self.async_show_form(step_id=step, data_schema=schema, errors=errors)

    async def async_step_selection(self, user_input=None):
        """One list per kind of device; stored as one list."""
        stored, profile = self._stored(), self._profile()
        chosen = stored.get("selected_entities") if stored.get("only_selected") else None
        if profile is not None:
            # Filled with what is monitored today, so that only the unwanted has to be removed.
            chosen = sorted({*chosen, *profile.added}) if chosen else profile.current_devices()
        else:
            chosen = stored.get("selected_entities", [])
        grouped = {entity_id: group_of(self.hass.states.get(entity_id)) for entity_id in chosen}
        if user_input is not None:
            # What fits no field (e.g. a device which is gone for now) is not thrown away.
            picked = {e for e, group in grouped.items() if group is None}
            for name in GROUPS:
                picked.update(user_input.get(name, []))
            if profile is not None:
                await profile.selection_saved()
            return self.async_create_entry(data={**stored, "only_selected": user_input["only_selected"],
                                                 "selected_entities": sorted(picked)})
        schema = {vol.Required("only_selected", default=stored.get("only_selected", False)): selector.BooleanSelector()}
        for name, filters in GROUPS.items():
            listed = [e for e, group in grouped.items() if group == name]
            options = [{"domain": d, **({"device_class": list(c)} if c else {})} for d, c in filters]
            # suggested_value, so that a field can be emptied.
            schema[vol.Optional(name, description={"suggested_value": listed})] = selector.EntitySelector(
                selector.EntitySelectorConfig(multiple=True, filter=options))
        return self.async_show_form(step_id="selection", data_schema=vol.Schema(schema))

    async def _topic(self, topic, user_input):
        """One page per topic: phone, announcement, lamp."""
        stored, errors = self._stored(), {}
        settings = {**DEFAULTS, **stored}
        values = topic_shown(topic, settings, CATEGORIES)
        if user_input is not None:
            lamps = settings["signal_lights"] or (topic == "windows" and settings["window_lights"])
            special = (topic == "alarm" and bool(settings["alarm_trigger_entity"]))
            kinds = ("alarm", "firealarm", "gas", "co") if topic == "alarm" else (topic,)
            for kind in kinds:
                targets = settings.get(kind + "_speakers") or settings["speakers"]
                special |= bool(targets and (audio_reference(settings, kind) or settings["tts_entity"]))
            if topic == "calls":
                special |= bool((settings["call_speakers"] or settings["call_extra_speakers"]) and settings["tts_entity"])
            if user_input["topic_speak"] and not values["topic_speak"] and not (special or
                    settings["tts_entity"] and (settings["speakers"] or
                        (topic in {"morning", "goodnight"} and settings[f"{topic}_speakers"]))):
                errors["topic_speak"] = "no_speakers"
            if user_input["topic_light"] and not values["topic_light"] and not lamps:
                errors["topic_light"] = "no_lamps"
            if not errors:
                return self.async_create_entry(
                    data={**stored, **topic_changes(topic, settings, user_input, CATEGORIES)})
            values = user_input
        schema = vol.Schema({vol.Required(name, default=values[name]): selector.BooleanSelector()
                             for name in OUTPUTS})
        return self.async_show_form(step_id="topic_" + topic, data_schema=schema, errors=errors)

    def _voices(self, entity_id):
        """Voices of the saved TTS service for its default language, if it names any."""
        component = self.hass.data.get("entity_components", {}).get("tts")
        entity = component.get_entity(entity_id) if component and entity_id else None
        if entity is None:
            return []
        language = entity.default_language or "de"
        if not language.lower().startswith("de"):  # the announcements are German
            language = next((x for x in entity.supported_languages or [] if x.lower().startswith("de")), language)
        voices = entity.async_get_supported_voices(language) or []
        return [{"value": v.voice_id, "label": v.name} for v in voices]

    async def async_step_preview(self, user_input=None):
        if user_input is not None:
            return await self.async_step_init()
        profile = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        if profile is None:
            return self.async_abort(reason="not_loaded")
        return self.async_show_form(step_id="preview", data_schema=vol.Schema({}), last_step=False,
                                    description_placeholders=preview_text(profile.preview()))

    async def async_step_test(self, user_input=None):
        profile = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        if profile is None:
            return self.async_abort(reason="not_loaded")
        if user_input is not None:
            self._report = await profile.menu_test(user_input["kind"], user_input.get("room", ""))
            return await self.async_step_test_result()
        options = selector.SelectSelector(selector.SelectSelectorConfig(
            options=[{"value": k, "label": v} for k, v in TEST_KINDS.items()],
            mode=selector.SelectSelectorMode.DROPDOWN))
        return self.async_show_form(step_id="test", last_step=False,
                                    data_schema=vol.Schema({
                                        vol.Required("kind", default="windows"): options,
                                        vol.Optional("room", default=""): select_list(
                                            [{"value": "", "label": "Alle Displaygruppen"}] +
                                            [{"value": r["name"], "label": r["name"]} for r in profile.display_routes()],
                                            multiple=False),
                                    }))

    async def async_step_test_result(self, user_input=None):
        if user_input is not None:
            return await self.async_step_init()
        return self.async_show_form(step_id="test_result", data_schema=vol.Schema({}), last_step=False,
                                    description_placeholders={"report": self._report})


def _menu_step(name):
    async def step(self, user_input=None):
        return self.async_show_menu(step_id=name, menu_options=SUBMENUS[name])
    return step


def _page_step(name):
    async def step(self, user_input=None):
        return await self._page(name, user_input)
    return step


def _topic_step(name):
    async def step(self, user_input=None):
        return await self._topic(name, user_input)
    return step


for _name in SUBMENUS:
    setattr(HomeNotifyOptions, "async_step_" + _name, _menu_step(_name))
for _name in set(PAGES) - {"selection"}:
    setattr(HomeNotifyOptions, "async_step_" + _name, _page_step(_name))
for _name in TOPICS:
    setattr(HomeNotifyOptions, "async_step_topic_" + _name, _topic_step(_name))
