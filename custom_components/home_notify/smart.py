"""Heating, silent sensors, trash eve, mold, morning overview and learning from buttons."""
from datetime import time as clock_time, timedelta
import re

from homeassistant.helpers import area_registry as ar
from homeassistant.util import dt as dt_util

from .rules import DANGER, Event, is_open, number
from .speech import morning_announcement

HEATING_MINUTES = 5
UNREACHABLE_SECONDS = 3600
STARTUP_SECONDS = 600
SAFETY_CLASSES = {"water", "moisture", *DANGER}
OUTDOOR_AREAS = re.compile(r"au(ß|ss)en|garten|terrasse|balkon|garage|carport|hof|draussen|draußen", re.I)
MUTES_BEFORE_SUGGESTION = 3
WEATHER_WORDS = {"sunny": "sonnig", "clear-night": "klar", "cloudy": "bewölkt", "partlycloudy": "leicht bewölkt",
                 "rainy": "Regen", "pouring": "starker Regen", "snowy": "Schnee", "snowy-rainy": "Schneeregen",
                 "fog": "Nebel", "windy": "windig", "windy-variant": "windig", "hail": "Hagel",
                 "lightning": "Gewitter", "lightning-rainy": "Gewitter"}


# Nobody wants the weather in the same second as the alarm.
WAKE_DELAY = 300


def clock_window(local, start, minutes):
    """True during the minutes following a time of day given as HH:MM:SS."""
    at = clock_time.fromisoformat(start)
    since = (local - local.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)).total_seconds()
    return 0 <= since < minutes * 60


class Smart:
    """Mixed into Profile."""

    # Heating --------------------------------------------------------------
    def heating(self, area_id):
        if not (self.settings["heating_warning"] and area_id):
            return ""
        for state in self.hass.states.async_all("climate"):
            action = {"heating": "Heizung", "cooling": "Klimaanlage"}.get(state.attributes.get("hvac_action"))
            if action and self.info(state).area_id == area_id:
                return action
        return ""

    # Silent safety sensors -------------------------------------------------
    def sensor_events(self, current, now):
        if not self.settings["sensor_check"]:
            return
        limit = self.settings["sensor_silent_days"] * 86400
        for state in self.hass.states.async_all("binary_sensor"):
            eid = state.entity_id
            if state.attributes.get("device_class") not in SAFETY_CLASSES or eid in self.settings["exclude_entities"] or not self.allowed(eid):
                continue
            key = "sensorcheck:" + eid
            info = self.info(state)
            message = ""
            if state.state == "unavailable":
                since = self.gone.setdefault(eid, now)
                if now - since >= UNREACHABLE_SECONDS:
                    message = "Nicht erreichbar • Sensor prüfen!"
                else:
                    current[key] = None
            else:
                self.gone.pop(eid, None)
                reports = []
                for other in {eid, *info.siblings}:
                    sibling = self.hass.states.get(other)
                    when = getattr(sibling, "last_reported", None) if sibling else None
                    if when is not None and sibling.state != "unavailable":
                        reports.append(when.timestamp())
                last = self.seen.setdefault(eid, now)
                # Values restored during a restart are no sign of life.
                fresh = [r for r in reports if r > self.started_wall + STARTUP_SECONDS]
                if fresh:
                    last = self.seen[eid] = max(last, *fresh)
                if now - last >= limit:
                    message = f"Seit {self.settings['sensor_silent_days']} Tagen keine Meldung • Sensor prüfen!"
            if message:
                name = state.attributes.get("friendly_name") or eid
                title = f"{info.area} → {name}" if info.area else f"{name} → Sensor"
                current[key] = Event(key, "sensorcheck", title, message, {}, "offline", area=info.area_id)

    # Mold ------------------------------------------------------------------
    def mold_events(self, current, now, rooms):
        if not self.settings["mold_warning"]:
            return
        limit, hours = self.settings["mold_humidity"], self.settings["mold_hours"]
        for area in ar.async_get(self.hass).async_list_areas():
            key = "humidity:" + area.id
            if OUTDOOR_AREAS.search(area.name):
                continue
            humidity = self.room(area.id).humidity
            if humidity is None:
                if key in self.records:
                    current[key] = None
                continue
            threshold = limit - 3 if area.id in self.damp else limit
            if humidity < threshold:
                self.damp.pop(area.id, None)
                continue
            since = self.damp.setdefault(area.id, now)
            if now - since >= hours * 3600:
                if rooms.get(area.id, {}).get("open"):
                    continue
                current[key] = Event(key, "humidity", area.name + " → Luftfeuchte",
                                     f"Seit {hours} Std. über {limit} % • Lüften empfohlen!", {},
                                     "window_humid", area=area.id)

    # Trash on the evening before ------------------------------------------
    async def collections(self, day):
        """Calendar entries of one day."""
        start = day.replace(hour=0, minute=0, second=0, microsecond=0)
        names = []
        for calendar in self.settings["trash_calendars"]:
            answer = await self.ask("calendar", "get_events", calendar, start_date_time=start.isoformat(),
                                    end_date_time=(start + timedelta(days=1)).isoformat())
            names += [e["summary"] for e in answer.get("events", [])
                      if e.get("summary") and e["summary"] not in names]
        return names

    async def trash_eve(self, current):
        if not (self.settings["trash_evening"] and self.settings["trash_calendars"]):
            return
        local = dt_util.now()
        if not clock_window(local, self.settings["trash_evening_time"], 240):
            return
        stamp = local.strftime("%Y-%m-%d %H")
        if self.eve.get("stamp") != stamp:
            names = await self.collections(local + timedelta(days=1))
            if not names and any(self.value(c) is None for c in self.settings["trash_calendars"]):
                return
            self.eve = {"stamp": stamp, "names": names}
        if self.eve["names"]:
            current["reminder:trash_eve"] = Event(
                "reminder:trash_eve", "reminder", "Erinnerung → Müllabfuhr",
                f"Morgen {', '.join(self.eve['names'])} • Tonne heute rausstellen!", {}, "trash")

    def morning_due(self, local):
        """At the fixed time, or a few minutes after Adaptive Sunrise woke somebody up today."""
        state = self.hass.states.get(self.settings["morning_wake_entity"] or "-")

        def today(name):
            moment = dt_util.parse_datetime(str(state.attributes.get(name) or "")) if state else None
            moment = dt_util.as_local(moment) if moment else None
            # An alarm in the afternoon has nothing to do with the morning.
            return moment if moment and moment.date() == local.date() and moment.hour < 12 else None

        if woke := today("last_wake"):
            return WAKE_DELAY <= (local - woke).total_seconds() < WAKE_DELAY + 1800
        if (planned := today("next_wake")) and planned > local:
            return False
        return clock_window(local, self.settings["morning_time"], 30)

    # Morning overview ------------------------------------------------------
    async def morning_events(self, current, now, weather, left_open):
        s = self.settings
        if not s["morning_summary"]:
            return
        local, stamp = dt_util.now(), now.timestamp()
        day = local.strftime("%Y-%m-%d")
        if (self.house.get("morning_day") != day and self.morning_due(local)
                and not self.absent("morning")):
            parts = []
            condition, outdoor = weather
            low = high = None
            forecast_condition = ""
            entity_id = s["weather_entity"] or next(
                (x.entity_id for x in self.hass.states.async_all("weather")), "")
            if entity_id:
                answer = await self.ask("weather", "get_forecasts", entity_id, type="daily")
                first = next(iter(answer.get("forecast", [])), {})
                low, high = number(first.get("templow")), number(first.get("temperature"))
                forecast_condition = first.get("condition") or ""
                condition = forecast_condition or condition
            if low is not None and high is not None:
                parts.append(f"{low:.0f} bis {high:.0f} °C")
            elif outdoor.temperature is not None:
                parts.append(f"{outdoor.temperature:.0f} °C")
            if condition in WEATHER_WORDS:
                parts.append(WEATHER_WORDS[condition])
            # The voice overview always includes today's collections. The shorter
            # phone overview avoids duplicating a separate active trash reminder.
            all_names = await self.trash_names(local) if s["trash_calendars"] else []
            names = [] if "reminder:trash" in current else all_names
            if names:
                parts.append(", ".join(names))
            if left_open:
                items = sorted(left_open, key=str.lower)
                parts.append("Offen: " + ", ".join(items[:3]) + (f" +{len(items) - 3}" if len(items) > 3 else ""))
            advice = "Tonne rausstellen!" if names else (
                "Pflanzen schützen!" if low is not None and low <= s["frost_temperature"] else "Schönen Tag!")
            self.house.update(morning_day=day, morning_at=stamp,
                              morning_text=f"{' · '.join(parts)} • {advice}" if parts else advice,
                              morning_speech=morning_announcement(local, outdoor.temperature, high,
                                                                   forecast_condition, all_names, s))
        if 0 <= stamp - self.house.get("morning_at", 0) < 4 * 3600:
            current["morning:home"] = Event("morning:home", "morning", "Zuhause → Guten Morgen",
                                            self.house["morning_text"], {}, "weather",
                                            speech=self.house.get("morning_speech", ""))

    # Learning from buttons -------------------------------------------------
    def count_mute(self, key, title):
        if not self.settings["learn_mutes"]:
            return
        entry = self.learned.setdefault(key, {"days": [], "title": title, "answer": ""})
        day = dt_util.now().strftime("%Y-%m-%d")
        if day not in entry["days"]:
            entry["days"] = (entry["days"] + [day])[-MUTES_BEFORE_SUGGESTION:]
        entry["title"] = title

    def ignored(self, key):
        return self.learned.get(key, {}).get("answer") == "stop"

    def suggestion_events(self, current):
        for key, entry in self.learned.items():
            if not entry["answer"] and len(entry["days"]) >= MUTES_BEFORE_SUGGESTION:
                current["suggest:" + key] = Event(
                    "suggest:" + key, "suggest", "Adaptive Notification → Vorschlag",
                    f"„{entry['title']}“ oft stummgeschaltet • Künftig nicht mehr melden?", {}, "message")

    async def reset_learned(self):
        async with self.lock:
            self.learned.clear()
            await self.save()
