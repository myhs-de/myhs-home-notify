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
DEFAULTS = {
    "categories": ["updates", "windows", "doors", "battery", "water", "alarm", "processes"],
    "window_minutes": 10, "door_minutes": 5, "battery_percent": 20,
    "offline_minutes": 5, "offline_entities": [], "warning_entities": [],
    "process_entities": [], "exclude_entities": [], "live_enabled": True, "enabled": True,
    "relevant_only": True, "include_entities": [], "custom_image": "",
    "sound_normal": "EarInteraction_Complete.caf", "sound_urgent": "LiveTranslationStart.caf",
    "reminder_minutes": 0, "quiet_enabled": False,
    "quiet_start": "22:00:00", "quiet_end": "07:00:00",
}
