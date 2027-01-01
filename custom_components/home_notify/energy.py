"""One message for each light or device which clearly wastes energy."""
import re

from homeassistant.helpers import entity_registry as er

from .rules import Event, headline

PRESENCE = {"motion", "occupancy", "presence"}
INDICATOR = re.compile(r"(?<![a-zäöü])(led|status|anzeige|backlight)", re.I)
AWAY_MINUTES = 5
ON = {"on", "playing", "heat", "cool"}


class Energy:
    """Mixed into Profile."""

    def empty_minutes(self, area_id, now):
        """Minutes without anybody in the room; None without a presence sensor, 0 while occupied."""
        since = []
        for state in self.hass.states.async_all("binary_sensor"):
            if state.attributes.get("device_class") in PRESENCE and area_id and self.info(state).area_id == area_id:
                if state.state == "on":
                    return 0
                if state.state == "off":
                    since.append(state.last_changed.timestamp())
        return (now - max(since)) / 60 if since else None

    def energy_candidates(self, everything=False):
        s = self.settings
        states = []
        if s["energy_lights"]:
            registry = er.async_get(self.hass)
            for state in self.hass.states.async_all("light"):
                a = state.attributes
                entry = registry.async_get(state.entity_id)
                # Groups repeat their members; indicator lamps are not worth a message.
                if (a.get("entity_id") or a.get("is_hue_group") or (entry and entry.entity_category)
                        or INDICATOR.search(str(a.get("friendly_name") or state.entity_id))):
                    continue
                states.append(state)
        states += [x for x in map(self.hass.states.get, s["energy_devices"]) if x is not None]
        return [x for x in states if x.entity_id not in s["exclude_entities"]
                and (everything or self.allowed(x.entity_id))]

    def energy_events(self, current, now, silent):
        """Lights count per room, every other device on its own."""
        s = self.settings
        away = s["energy_away"] and self.nobody_home()
        known, groups = set(), {}
        for state in self.energy_candidates():
            eid = state.entity_id
            known.add(eid)
            if eid in self.flashing or eid in self.window_red:
                continue
            if state.state not in ON:
                if state.state not in ("unknown", "unavailable"):
                    self.lit.pop(eid, None)
                continue
            since = min(self.lit.get(eid, now), state.last_changed.timestamp())
            self.lit[eid] = since
            info = self.info(state)
            if info.area_id not in s["exclude_areas"]:
                groups.setdefault(self.energy_key(state), []).append((since, state, info))
        for eid in set(self.lit) - known:
            if self.hass.states.get(eid) is not None:
                del self.lit[eid]
        for key, members in groups.items():
            since, state, info = min(members, key=lambda item: item[0])
            light = state.entity_id.startswith("light.")
            limit = s["light_minutes"] if light else s["device_minutes"]
            reason = f"Seit über {duration(limit)} an"
            if away:
                limit, reason = AWAY_MINUTES, "Niemand zu Hause"
            elif light:
                empty = self.empty_minutes(info.area_id, now)
                if empty is not None:
                    if empty < s["empty_minutes"]:
                        continue
                    limit = s["empty_minutes"]
                    reason = f"Raum seit über {duration(limit)} leer"
            if (now - since) / 60 < limit:
                continue
            name = "Licht" if light and info.area else str(state.attributes.get("friendly_name") or state.entity_id)
            title = headline("energy", name, info.area, "Licht" if light else "Gerät")
            current[key] = Event(key, "energy", title, f"{reason} • Ausschalten empfohlen!", {}, "energy",
                                 area=info.area_id)
            if key in self.records:
                silent.add(key)

    def energy_key(self, state):
        area_id = self.info(state).area_id
        if state.entity_id.startswith("light.") and area_id:
            return "energy:room_" + area_id
        return "energy:" + state.entity_id

    async def switch_off(self, key):
        """Whatever of this message is still selected and on."""
        targets = [x.entity_id for x in self.energy_candidates()
                   if x.state in ON and self.energy_key(x) == key]
        if targets:
            await self.hass.services.async_call("homeassistant", "turn_off", {"entity_id": targets}, blocking=False)


def duration(minutes):
    return f"{minutes // 60} Std." if minutes >= 60 and not minutes % 60 else f"{minutes} Min."
