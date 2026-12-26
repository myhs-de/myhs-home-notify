"""Solar power, vehicle, awning, shading, irrigation, sauna, pool and filters."""
from datetime import time as clock_time

from homeassistant.util import dt as dt_util

from .energy import duration
from .rules import UNKNOWN, Event, headline, number
from .ventilation import BAD_WEATHER

RUNNING = {"on", "open", "opening", "heat", "heat_cool", "auto"}
SURPLUS_MINUTES = 10
PH = (7.0, 7.6)


def decimal(value):
    return f"{value:g}".replace(".", ",")


class Outdoor:
    """Mixed into Profile. Without a selected entity a helper stays silent."""

    def state_of(self, entity_id):
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or state.state in UNKNOWN or entity_id in self.settings["exclude_entities"]:
            return None
        return state

    def amount(self, entity_id):
        state = self.state_of(entity_id)
        return number(state.state) if state else None

    def started(self, key, on, now, state=None):
        """Minutes since something is on, kept across restarts."""
        if not on:
            self.since.pop(key, None)
            return None
        first = self.since.get(key, now)
        if state is not None:
            first = min(first, state.last_changed.timestamp())
        self.since[key] = first
        return (now - first) / 60

    def put(self, current, category, entity_id, title, message, image):
        key = f"{category}:{entity_id}"
        current[key] = Event(key, category, title, message, {}, image)

    def named(self, category, state, label):
        name = str(state.attributes.get("friendly_name") or state.entity_id)
        return headline(category, name, self.info(state).area, label)

    def outdoor_events(self, current, now, weather):
        stamp = now.timestamp()
        raining = weather[0] in BAD_WEATHER
        self.solar_events(current, now, stamp)
        self.vehicle_charge_events(current, now)
        self.cover_events(current, weather, raining)
        self.irrigation_events(current, stamp, raining)
        self.sauna_events(current, stamp)
        self.pool_events(current)
        self.filter_events(current)

    def solar_events(self, current, now, stamp):
        entity_id = self.settings["surplus_entity"]
        value = self.amount(entity_id)
        if value is None:
            return
        state = self.state_of(entity_id)
        if str(state.attributes.get("unit_of_measurement", "")).lower() == "kw":
            value *= 1000
        if self.settings["surplus_negative"]:
            value = -value
        limit = self.settings["surplus_watt"]
        key = "energy:" + entity_id
        minutes = self.started(key, value >= limit, stamp)
        today = dt_util.as_local(now).date().isoformat()
        shown = key in self.records and value >= limit / 2
        fresh = minutes is not None and minutes >= SURPLUS_MINUTES and self.since.get("solar_day") != today
        if shown or fresh:
            self.since["solar_day"] = today
            self.put(current, "energy", entity_id, "Energie → PV-Überschuss",
                     f"Über {decimal(limit / 1000)} kW frei • Jetzt Geräte starten!", "solar")

    def vehicle_charge_events(self, current, now):
        s = self.settings
        plug = self.state_of(s["car_plug_entity"])
        charging = self.state_of(s["car_charging_entity"])
        battery = self.amount(s["car_battery_entity"])
        late = dt_util.as_local(now).time() >= clock_time.fromisoformat(s["car_time"])
        if plug and plug.state == "off" and late and not self.nobody_home() \
                and battery is not None and battery < s["car_battery_low"]:
            self.put(current, "energy", plug.entity_id, "Fahrzeug → Ladekabel",
                     f"Akku unter {s['car_battery_low']} % • Bitte einstecken!", "charging")
        if charging is None:
            return
        flag = "charged:" + charging.entity_id
        if charging.state in {"on", "charging"}:
            self.since[flag] = 1
        elif self.since.get(flag):
            if plug and plug.state == "off":
                del self.since[flag]
            else:
                self.put(current, "energy", charging.entity_id, "Fahrzeug → Laden",
                         "Fertig • Kabel kann ab!", "charging_done")

    def cover_events(self, current, weather, raining):
        s = self.settings
        for entity_id in s["awning_entities"]:
            state = self.state_of(entity_id)
            if raining and state and state.state in {"open", "opening"}:
                self.put(current, "outdoor", entity_id, self.named("outdoor", state, "Markise"),
                         "Regen • Markise einfahren!", "awning")
        sun = self.hass.states.get("sun.sun")
        if not (sun and (number(sun.attributes.get("elevation")) or 0) > 15
                and weather[0] in {"sunny", "partlycloudy"}):
            return
        for entity_id in s["shade_entities"]:
            state = self.state_of(entity_id)
            if not state or state.state != "open":
                continue
            temperature = self.room_temperature(self.info(state).area_id)
            key = "outdoor:" + entity_id
            limit = s["shade_temperature"] - (1 if key in self.records else 0)
            if temperature is not None and temperature >= limit:
                self.put(current, "outdoor", entity_id, self.named("outdoor", state, "Beschattung"),
                         f"Sonne und über {s['shade_temperature']} °C • Beschattung schließen empfohlen!", "shade")

    def room_temperature(self, area_id):
        """The room's climate sensor, else the coolest temperature sensor assigned to it."""
        from .manager import celsius  # imported here: manager imports this module
        if not area_id:
            return None
        climate = self.room(area_id)
        if climate.temperature is not None:
            return climate.temperature
        own = {self.settings["sauna_temperature"], self.settings["pool_temperature"]}
        values = [celsius(s.state, s.attributes.get("unit_of_measurement"))
                  for s in self.hass.states.async_all("sensor")
                  if s.attributes.get("device_class") == "temperature" and s.entity_id not in own
                  and self.info(s).area_id == area_id]
        return min((v for v in values if v is not None), default=None)

    def irrigation_events(self, current, stamp, raining):
        limit = self.settings["irrigation_minutes"]
        for entity_id in self.settings["irrigation_entities"]:
            state = self.state_of(entity_id)
            if state is None:
                continue
            minutes = self.started("water:" + entity_id, state.state in RUNNING, stamp, state)
            if minutes is None:
                continue
            if raining:
                message = "Läuft trotz Regen • Bewässerung ausschalten!"
            elif minutes >= limit:
                message = f"Läuft seit über {duration(limit)} • Ausschalten empfohlen!"
            else:
                continue
            self.put(current, "outdoor", entity_id, self.named("outdoor", state, "Bewässerung"),
                     message, "irrigation")

    def sauna_events(self, current, stamp):
        s = self.settings
        state = self.state_of(s["sauna_switch"])
        temperature = self.amount(s["sauna_temperature"])
        entity_id = s["sauna_switch"] or s["sauna_temperature"]
        if not entity_id:
            return
        key = "outdoor:" + entity_id
        minutes = self.started(key, bool(state) and state.state in RUNNING, stamp, state) if state else None
        if minutes is not None and minutes >= s["sauna_minutes"]:
            self.put(current, "outdoor", entity_id, "Sauna → Ofen",
                     f"Seit über {duration(s['sauna_minutes'])} an • Ausschalten empfohlen!", "sauna")
            return
        # Opening the door must not clear the message and send it again.
        limit = s["sauna_ready"] - (15 if key in self.records else 0)
        if temperature is not None and temperature >= limit and (not s["sauna_switch"] or minutes is not None):
            self.put(current, "outdoor", entity_id, "Sauna → Bereit",
                     "Temperatur erreicht • Viel Spaß!", "sauna")

    def pool_events(self, current):
        s = self.settings
        temperature = self.amount(s["pool_temperature"])
        if s["pool_minimum"] and temperature is not None and temperature < s["pool_minimum"]:
            self.put(current, "outdoor", s["pool_temperature"], "Pool → Temperatur",
                     f"Unter {s['pool_minimum']} °C • Abdeckung und Heizung prüfen!", "pool")
        ph = self.amount(s["pool_ph"])
        if ph is not None and not PH[0] <= ph <= PH[1]:
            self.put(current, "outdoor", s["pool_ph"], "Pool → pH-Wert",
                     "Außerhalb 7,0 bis 7,6 • Wasser prüfen!", "pool")

    def filter_events(self, current):
        for entity_id in self.settings["filter_entities"]:
            state = self.state_of(entity_id)
            if state is None:
                continue
            value = number(state.state)
            if state.state == "on" or value is not None and value <= self.settings["filter_rest"]:
                self.put(current, "service", entity_id, self.named("service", state, "Filter"),
                         "Wechsel fällig • Filter tauschen!", "filter")

    # Buttons ---------------------------------------------------------------
    def action_of(self, event):
        """(title, domain, service, entity) of the button which solves this message."""
        entity_id = event.key.partition(":")[2]
        s = self.settings
        if event.key.startswith("energy:room_") or event.category == "energy" and (
                entity_id.startswith("light.") or entity_id in s["energy_devices"]):
            return ("Ausschalten", None, None, entity_id)
        state = self.hass.states.get(entity_id) if "." in entity_id else None
        if entity_id.startswith("cover.") and state:
            if entity_id in s["awning_entities"]:
                return ("Einfahren", "cover", "close_cover", entity_id)
            if entity_id in s["shade_entities"] or state.attributes.get("device_class") == "garage":
                return ("Schließen", "cover", "close_cover", entity_id)
        if event.category == "outdoor":
            if entity_id in s["irrigation_entities"]:
                if entity_id.startswith("valve."):
                    return ("Ausschalten", "valve", "close_valve", entity_id)
                return ("Ausschalten", "homeassistant", "turn_off", entity_id)
            if entity_id == s["sauna_switch"] and event.title == "Sauna → Ofen":
                return ("Ausschalten", "homeassistant", "turn_off", entity_id)
        return None

    async def act(self, event):
        action = self.action_of(event)
        if action is None:
            return
        _, domain, service, entity_id = action
        if domain is None:
            await self.switch_off(event.key)
        else:
            await self.hass.services.async_call(domain, service, {"entity_id": entity_id}, blocking=False)
