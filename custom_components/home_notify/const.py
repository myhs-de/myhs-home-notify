from .speech_templates import TEMPLATE_DEFAULTS

DOMAIN = "home_notify"
SCAN_SECONDS = 30
IMAGE_URL = "/home_notify/images"
CATEGORIES = {
    "updates": "Software-Updates",
    "windows": "Offene Fenster",
    "doors": "Offene Türen",
    "battery": "Batteriestand",
    "water": "Wasser erkannt",
    "alarm": "Alarmanlage",
    "offline": "Geräte nicht erreichbar",
    "warnings": "Weitere Warnsensoren",
    "processes": "Laufende Vorgänge",
}
# Categories which can have their own picture.
IMAGE_CATEGORIES = [*CATEGORIES, "finished", "away", "modes", "weather", "cooling", "reminder", "vehicles", "doorbell", "goodnight", "energy"]
DEFAULTS = {
    "categories": ["updates", "windows", "doors", "battery", "water", "alarm", "processes"],
    "window_minutes": 10, "door_minutes": 5, "battery_percent": 20,
    "offline_minutes": 5, "offline_entities": [], "warning_entities": [],
    "process_entities": [], "exclude_entities": [], "live_enabled": True, "enabled": True,
    "relevant_only": True, "include_entities": [], "custom_image": "", "area_pictures": True,
    "sound_normal": "EarInteraction_Complete.caf", "sound_urgent": "LiveTranslationStart.caf",
    "smart_ventilation": True, "weather_entity": "", "outdoor_temperature": "", "outdoor_humidity": "",
    "rain_forecast": True, "rain_delay_minutes": 5, "open_advice": True, "rain_entity": "", "wind_entity": "", "critical_alerts": False,
    "sound_battery": "Alert_BatteryLow_10p_Haptic.caf", "sound_reminder": "Alert_3rdParty_Haptic.caf",
    "sound_modes": "lock.caf",
    "mode_entity": "", "trash_calendars": [], "trash_start": "07:00:00", "trash_end": "11:00:00",
    "pollen_entities": [], "pollen_limit": 3, "wind_limit": 0, "winter_temperature": 0,
    "vehicle_entities": [], "vehicle_minutes": 30,
    "notify_finished": True, "away_check": True,
    "reminder_minutes": 0, "quiet_enabled": False,
    "action_buttons": True, "snooze_minutes": 60, "repeat_minutes": 5,
    "home_only": ["windows", "doors", "cooling"], "exclude_areas": [],
    "doorbell_entity": "", "doorbell_camera": "",
    "goodnight_check": True, "goodnight_time": "22:30:00", "goodnight_entities": [], "goodnight_windows": [],
    "goodnight_trigger_entity": "", "goodnight_alarm_entity": "", "goodnight_notify_clean": False,
    "goodnight_alarm_disabled_value": "2000-01-01 00:00:00", "goodnight_speakers": [], "goodnight_gong": True,
    "frost_warning": True, "frost_temperature": 2,
    "power_entities": [], "power_threshold": 5, "power_idle_minutes": 5,
    "heating_warning": True, "sensor_check": True, "sensor_silent_days": 3,
    "energy_lights": True, "energy_away": True, "light_minutes": 120, "empty_minutes": 30,
    "energy_devices": [], "device_minutes": 240,
    "surplus_entity": "", "surplus_negative": False, "surplus_watt": 1500,
    "car_plug_entity": "", "car_charging_entity": "", "car_battery_entity": "", "car_battery_low": 40,
    "car_time": "20:00:00", "awning_entities": [], "shade_entities": [], "shade_temperature": 25,
    "irrigation_entities": [], "irrigation_minutes": 60, "sauna_switch": "", "sauna_temperature": "",
    "sauna_ready": 80, "sauna_minutes": 180, "pool_temperature": "", "pool_minimum": 0, "pool_ph": "",
    "filter_entities": [], "filter_rest": 10, "signal_lights": [], "signal_seconds": 5, "gong": True, "announce_presence": True, "announce_volume": 35, "tts_voice": "", "tts_speed": 100,
    "light_categories": ["water", "alarm", "doorbell"], "speakers": [], "tts_entity": "",
    "speak_categories": ["water", "alarm", "doorbell", "finished"],
    "window_lights": [], "only_selected": False, "selected_entities": [], "water_seconds": 30, "window_light_until_closed": True, "window_light_only_on": False,
    "window_light": True, "phone_off": [],
    "light_restore_mode": "state", "restore_hue_selects": [], "restore_hue_scenes": [],
    "restore_adaptive_switches": [], "light_follow_audio": True,
    "trash_evening": True, "trash_evening_time": "19:00:00", "mold_warning": True, "mold_humidity": 65,
    "mold_hours": 6, "morning_summary": True, "morning_time": "07:00:00", "learn_mutes": True,
    "morning_speakers": [], "morning_gong": True,
    "quiet_start": "22:00:00", "quiet_end": "07:00:00",
    "guest_mode_entity": "", "guest_areas": [],
    "alarm_trigger_entity": "",
    **{f"{c}_audio_{k}": v for c in ("doorbell", "alarm") for k, v in {
        "enabled": False, "upload": "", "file": "", "seconds": 5, "name": ""}.items()},
    **TEMPLATE_DEFAULTS,
    **{"image_" + category: "" for category in IMAGE_CATEGORIES},
}

# Samples offered under "Testen" in the settings menu.
TEST_KINDS = {"windows": "Fenster bei Regen", "water": "Wasser", "doorbell": "Klingel", "finished": "Vorgang fertig",
              "energy": "Energie", "battery": "Batterie", "morning": "Morgenansage", "goodnight": "Gute-Nacht-Check", "away": "Beim Verlassen offen",
              "frost": "Frost", "wind": "Wind", "trash": "Müllabfuhr", "modes": "Hausmodus", "updates": "Update"}
