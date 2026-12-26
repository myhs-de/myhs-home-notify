DOMAIN = "home_notify"
SCAN_SECONDS = 30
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
    "reminder_minutes": 0, "quiet_enabled": False,
    "quiet_start": "22:00:00", "quiet_end": "07:00:00",
}
