"""Optionally only hand-picked devices are monitored; new leak and smoke detectors are offered once."""
from .relevance import hidden_reason
from .rules import DANGER, Event, headline

# Whatever is named in one of these settings was picked by hand already.
PICKED = ("selected_entities", "include_entities", "offline_entities", "process_entities", "warning_entities",
          "power_entities", "energy_devices", "goodnight_entities", "vehicle_entities", "awning_entities",
          "shade_entities", "heat_entities", "irrigation_entities", "filter_entities", "trash_calendars")
# One field per kind on the page "monitored devices"; each offers only what fits.
OPENING_COVERS = ("window",), ("door", "garage", "garage_door")
GROUPS = {
    "pick_windows": [("binary_sensor", ("window",)), ("cover", OPENING_COVERS[0])],
    "pick_doors": [("binary_sensor", ("door", "garage_door", "opening")), ("cover", ("door", "garage"))],
    "pick_water": [("binary_sensor", ("moisture", "water"))],
    "pick_danger": [("binary_sensor", tuple(DANGER)), ("alarm_control_panel", ())],
    "pick_battery": [("sensor", ("battery",)), ("binary_sensor", ("battery",))],
    "pick_updates": [("update", ())],
    "pick_lights": [("light", ())],
    "pick_timers": [("timer", ())],
}


def group_of(state):
    if state is None:
        return None
    domain, cls = state.entity_id.split(".", 1)[0], state.attributes.get("device_class")
    return next((name for name, filters in GROUPS.items()
                 if any(domain == d and (not classes or cls in classes) for d, classes in filters)), None)


DETECTORS = {"water", "moisture", *DANGER}


class Selection:
    """Mixed into Profile."""

    def allowed(self, entity_id):
        return (not self.settings["only_selected"] or entity_id in self.added
                or any(entity_id in self.settings[name] for name in PICKED))

    def detectors(self):
        found = {}
        for state in self.hass.states.async_all("binary_sensor"):
            cls = state.attributes.get("device_class")
            if cls not in DETECTORS or state.entity_id in self.settings["exclude_entities"]:
                continue
            category = "alarm" if cls in DANGER else "water"
            if not hidden_reason(category, state.entity_id, cls, self.info(state), self.settings):
                found[state.entity_id] = state
        return found

    def detector_events(self, current):
        if not self.settings["only_selected"]:
            self.known_detectors, self.pending = None, set()
            return
        found = self.detectors()
        if self.known_detectors is None:  # everything there at the time of choosing is not new
            self.known_detectors = set(found)
        new = set(found) - self.known_detectors
        self.known_detectors |= new
        self.pending |= new
        for entity_id in sorted(self.pending):
            if self.allowed(entity_id):
                self.pending.discard(entity_id)
            elif entity_id in found:
                state = found[entity_id]
                name = state.attributes.get("friendly_name") or entity_id
                key = "newdevice:" + entity_id
                current[key] = Event(key, "newdevice", headline("water", name, self.info(state).area),
                                     "Neuer Melder gefunden • Hinzufügen?", {}, "message")

    def current_devices(self):
        """What is monitored without a selection; the starting point for choosing."""
        monitored = self.preview(everything=True)["monitored"]
        ids = {item["entity_id"] for items in monitored.values() for item in items}
        ids |= {state.entity_id for state in self.energy_candidates(everything=True)}
        ids |= set(self.detectors())
        return sorted(ids)

    async def selection_saved(self):
        """The saved list now holds the truth; detectors present now are not new."""
        async with self.lock:
            self.added, self.pending, self.known_detectors = set(), set(), None
            await self.save()
