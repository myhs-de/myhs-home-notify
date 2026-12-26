"""Decide whether an automatically detected event matters. No Home Assistant imports."""
from dataclasses import dataclass, field
import re

# Safety events are never suppressed.
NEVER_FILTER = {"water", "alarm", "updates"}

VEHICLE_PLATFORMS = {
    "audiconnect", "bmw_connected_drive", "cardata", "cupra_connect", "fordpass",
    "kia_uvo", "mbapi2020", "mercedesme2020", "myskoda", "nissan_connect",
    "nissan_leaf", "polestar_api", "porscheconnect", "psa_car_controller",
    "renault", "skodaconnect", "smartcar", "stellantis_vehicles", "subaru",
    "tesla_custom", "tesla_fleet", "teslemetry", "tessie", "toyota",
    "volkswagen_we_connect_id", "volkswagencarnet", "volvo", "volvo2mqtt",
}
VEHICLE_WORDS = {
    "auto", "car", "kfz", "pkw", "vehicle", "trunk", "frunk", "tailgate", "sunroof",
    "odometer", "mileage", "kilometerstand",
    "audi", "bmw", "byd", "citroen", "cupra", "dacia", "fiat", "ford", "hyundai",
    "kia", "mazda", "mercedes", "nissan", "opel", "peugeot", "polestar", "porsche",
    "renault", "skoda", "tesla", "toyota", "volkswagen", "volvo", "vw",
}
VEHICLE_PARTS = ("fahrzeug", "autofenster", "autotuer", "kofferraum", "motorhaube",
                 "heckklappe", "beifahrer", "fahrertuer", "schiebedach", "tankdeckel")
APPLIANCE_WORDS = {"washer", "dryer", "oven", "backofen", "ofen", "microwave", "mikrowelle"}
APPLIANCE_PARTS = ("waschmaschine", "trockner", "geschirrspuel", "spuelmaschine",
                   "dishwasher", "washing_machine")
MOBILE_PLATFORMS = {"mobile_app", "icloud", "icloud3"}
MOBILE_WORDS = {"iphone", "ipad", "macbook", "laptop", "smartphone", "airpods", "handy", "tablet"}
STORAGE_WORDS = {"powerwall", "solarbank", "hausakku", "hausbatterie"}
STORAGE_PARTS = ("batteriespeicher", "stromspeicher", "solarspeicher", "pv_speicher")
SELF_CHARGING = {"vacuum", "lawn_mower"}

@dataclass(frozen=True)
class Info:
    """Registry facts about one entity."""
    platform: str = ""
    names: tuple = ()             # entity id, friendly name, device name, maker, model
    siblings: frozenset = field(default_factory=frozenset)  # entity ids of the same device
    area: str = ""
    area_id: str = ""
    picture: str = ""             # picture of the area
    covered_group: bool = False   # group whose members are reported individually

def normalize(text):
    text = str(text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")

def matches(names, words=(), parts=()):
    for name in names:
        n = normalize(name)
        if set(n.split("_")) & set(words) or any(p in n for p in parts):
            return True
    return False

def is_vehicle(info):
    own = [n.split(".", 1)[-1] if n and " " not in n else n for n in info.names if n]
    siblings = [s.split(".", 1)[-1] for s in info.siblings]
    return (info.platform in VEHICLE_PLATFORMS
            or matches(own, VEHICLE_WORDS, VEHICLE_PARTS)
            or matches(siblings, {"odometer", "mileage", "kilometerstand"}))

def is_relevant(category, entity_id, device_class, info, settings):
    return not hidden_reason(category, entity_id, device_class, info, settings)

def hidden_reason(category, entity_id, device_class, info, settings):
    """Why an event would only be noise; empty when it is relevant."""
    if not settings["relevant_only"] or category in NEVER_FILTER:
        return ""
    if entity_id in settings["include_entities"]:
        return ""
    # Explicitly selected by the user.
    if category in {"offline", "warnings"}:
        return ""
    domain = entity_id.split(".", 1)[0]
    if category == "processes":
        if domain == "timer" and entity_id not in settings["process_entities"]:
            return "Timer nicht als Vorgang ausgewählt"
        return ""
    if info.covered_group:
        return "Gruppe, Mitglieder melden einzeln"
    if category in {"windows", "doors"}:
        if device_class in {"garage", "garage_door"}:
            return ""
        if is_vehicle(info):
            return "Fahrzeug"
        if category == "windows":
            # Thermostats only guess an open window from a temperature drop.
            if any(s.startswith("climate.") for s in info.siblings):
                return "Fenstererkennung eines Thermostats"
        elif matches(info.names, APPLIANCE_WORDS, APPLIANCE_PARTS):
            return "Haushaltsgerät"
        return ""
    if category == "battery":
        if is_vehicle(info):
            return "Fahrzeug"
        if info.platform in MOBILE_PLATFORMS or matches(info.names, MOBILE_WORDS):
            return "Mobilgerät"
        if matches(info.names, STORAGE_WORDS, STORAGE_PARTS):
            return "Stromspeicher"
        if any(s.split(".", 1)[0] in SELF_CHARGING for s in info.siblings):
            return "Lädt selbstständig"
    return ""

def process_image(entity_id, name):
    names = (entity_id.split(".", 1)[-1], name)
    if entity_id.startswith("timer."):
        return "timer"
    if entity_id.startswith("vacuum.") or matches(names, {"vacuum"}, ("staubsauger", "saugroboter")):
        return "vacuum"
    if matches(names, (), ("geschirrspuel", "spuelmaschine", "dishwasher")):
        return "dishwasher"
    if matches(names, {"washer", "dryer"}, ("waschmaschine", "trockner", "washing_machine")):
        return "laundry"
    if matches(names, VEHICLE_WORDS | {"wallbox", "charger", "laden"}, VEHICLE_PARTS + ("ladestation",)):
        return "charging"
    return "processes"

FINISHED = {
    "laundry": ("Fertig • Wäsche ausräumen!", "laundry_done"),
    "dishwasher": ("Fertig • Geschirr ausräumen!", "dishwasher_done"),
    "charging": ("Laden beendet • Stecker kann abgezogen werden!", "charging_done"),
    "vacuum": ("Reinigung beendet • Alles erledigt!", "vacuum_done"),
    "timer": ("Zeit abgelaufen • Jetzt nachsehen!", "timer_done"),
}

def finished_text(image):
    return FINISHED.get(image, ("Vorgang beendet • Alles erledigt!", "finished"))
