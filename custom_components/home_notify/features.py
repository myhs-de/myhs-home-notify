"""Buttons, doorbell, goodnight check, frost, power consumption and recipients."""
from datetime import time as clock_time, timedelta
import re
import time

from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .relevance import process_image
from .rules import CRITICAL, UNKNOWN, Event, headline, is_open, number, opening, tag
from .speech import alarm_time, goodnight_announcement, window_description

ACTION_EVENT = "mobile_app_notification_action"
NO_BUTTONS = {"calls", "manual", "doorbell", "modes", "goodnight", "finished", "morning", "suggest"}
ALWAYS_DELIVERED = CRITICAL | {"manual", "doorbell", "sensorcheck"}
MAX_REPEATS = 12
DOORBELL_DEBOUNCE = 30
DOORBELL_MINUTES = 10
GOODNIGHT_START_MINUTES = 30
GOODNIGHT_SECONDS = 2 * 3600
MIN_RUN_SECONDS = 300
ACTIVE = {"on", "open", "unlocked", "playing"}
POWER_SUFFIX = re.compile(
    r"[\s:_-]+(?:aktuelle leistung|leistung|power|stromverbrauch|verbrauch|current consumption)$", re.I)


class Features:
    """Mixed into Profile; uses its settings, records and locks."""

    # Recipients -----------------------------------------------------------
    def unwanted(self, event):
        """Rooms of somebody else; dangers are never filtered."""
        return (event.category not in ALWAYS_DELIVERED and bool(event.area)
                and event.area in self.settings["exclude_areas"])

    def absent(self, category):
        """True when this message is only wanted at home and the person is away."""
        if category not in self.settings["home_only"]:
            return False
        state = self.hass.states.get(self.person)
        return state is not None and state.state not in UNKNOWN | {"home"}

    # Buttons --------------------------------------------------------------
    def muted_now(self, key):
        mute = self.muted.get(key)
        if mute and mute["until"] <= time.time():
            del self.muted[key]
            return False
        return bool(mute)

    def buttons(self, event):
        if event.buttons:
            return [dict(b) for b in event.buttons]
        if not self.settings["action_buttons"]:
            return []
        t = tag(self.entry.entry_id, event.key)
        result = []
        entity_id = event.key.partition(":")[2]
        if event.category == "vehicles" and entity_id.startswith("lock."):
            result.append({"action": "HN_LOCK_" + t, "title": "Jetzt verriegeln",
                           "authenticationRequired": True})
        if event.key.startswith("manual:test_"):
            if event.category in CRITICAL:
                return [{"action": "HN_ACK_" + t, "title": "Test quittieren", "authenticationRequired": True}]
            if event.category not in NO_BUTTONS | {"suggest", "newdevice"}:
                return [{"action": "HN_LATER_" + t, "title": "Test später erinnern"},
                        {"action": "HN_MUTE_" + t, "title": "Test stumm"}]
            return []
        if event.category == "suggest":
            result.append({"action": "HN_STOP_" + t, "title": "Nicht mehr melden"})
            result.append({"action": "HN_KEEP_" + t, "title": "Weiter melden"})
        if event.category == "newdevice":
            result.append({"action": "HN_ADD_" + t, "title": "Hinzufügen"})
            result.append({"action": "HN_SKIP_" + t, "title": "Ignorieren"})
            return result
        solve = self.action_of(event)
        if solve:
            result.append({"action": "HN_OFF_" + t, "title": solve[0],
                           **({"authenticationRequired": True} if entity_id.startswith("cover.") else {})})
        if event.category in CRITICAL:
            result.append({"action": "HN_ACK_" + t, "title": "Quittieren", "authenticationRequired": True})
        elif event.category not in NO_BUTTONS:
            result.append({"action": "HN_LATER_" + t, "title": "Später erinnern"})
            result.append({"action": "HN_MUTE_" + t, "title": "Heute stumm"})
        return result

    @callback
    def action_event(self, event):
        action = str(event.data.get("action", ""))
        if self.stopping or not action.startswith("HN_"):
            return
        self.hass.async_create_task(self.handle_action(action))

    async def handle_action(self, action):
        """Only buttons of messages this profile has delivered are accepted."""
        try:
            _, verb, wanted = action.split("_", 2)
        except ValueError:
            return
        async with self.lock:
            key = next((k for k, r in self.records.items()
                        if r.get("channels") and tag(self.entry.entry_id, k) == wanted), None)
            if key is None:
                return
            event = Event(**self.records[key]["event"])
            if key.startswith("manual:test_") and verb not in {"ACK", "LATER", "MUTE"}:
                return
            if verb == "ACK" and event.category in CRITICAL:
                self.records[key]["ack"] = True
                self.records[key]["ack_at"] = dt_util.utcnow().isoformat()
                await self.acknowledged_stages()
                if self.settings["ack_shared"] and event.category == "alarm" and event.image != "smoke":
                    # Schedule after the current lock, never acquire two profile locks together.
                    for profile in self.hass.data.get("home_notify", {}).values():
                        if profile is not self:
                            self.hass.async_create_task(profile.acknowledge(key))
            elif verb in {"LATER", "MUTE"} and event.category not in CRITICAL | NO_BUTTONS:
                if verb == "LATER":
                    until = time.time() + self.settings["snooze_minutes"] * 60
                else:
                    now = dt_util.now()
                    until = (now + timedelta(days=1)).replace(
                        hour=0, minute=0, second=0, microsecond=0).timestamp()
                self.muted[key] = {"until": until, "kind": verb.lower()}
                if verb == "MUTE" and not key.startswith("manual:test_"):
                    self.count_mute(key, event.title)
                await self.reconcile(key, event)
            elif verb in {"STOP", "KEEP"} and event.category == "suggest":
                target = key.partition(":")[2]
                if target not in self.learned:
                    return
                self.learned[target]["answer"] = verb.lower()
                await self.reconcile(key, None)
                if verb == "STOP" and target in self.records:
                    await self.reconcile(target, None)
            elif verb in {"ADD", "SKIP"} and event.category == "newdevice":
                entity_id = key.partition(":")[2]
                self.pending.discard(entity_id)
                if verb == "ADD":
                    self.added.add(entity_id)
                await self.reconcile(key, None)
            elif verb == "OFF":
                await self.act(event)
            elif verb == "LOCK" and event.category == "vehicles":
                entity_id = key.partition(":")[2]
                if not (entity_id.startswith("lock.") and entity_id in self.settings["vehicle_entities"]):
                    return
                await self.hass.services.async_call("lock", "lock", {"entity_id": entity_id}, blocking=False)
            else:
                return
            self.log("Knopf " + verb, self.records.get(key, {}).get("event", {}), action[:20])
            await self.save()

    def wake_alarm_event(self, now):
        """One opt-in dated wake alarm, no stale/sentinel wakeups."""
        target = self.settings.get("wake_alarm_entity")
        alarm = self.hass.states.get(target) if target else None
        if not alarm or not alarm.attributes.get("has_date") or not alarm.attributes.get("has_time"):
            return
        try:
            ts = float(alarm.attributes["timestamp"])
        except (KeyError, ValueError, TypeError):
            return
        if not 0 <= now.timestamp() - ts < 60 or self.house.get("last_wake_alarm") == ts:
            return
        self.house["last_wake_alarm"] = ts
        event = Event("manual:wake_alarm", "wake_alarm", "Wecker", "Zeit aufzustehen!", image="timer_done")
        from dataclasses import asdict
        self.manual[event.key] = asdict(event)
        self.manual_until[event.key] = now.timestamp() + 120

    # Doorbell -------------------------------------------------------------
    def doorbell_pressed(self, old, new):
        if new.entity_id != self.settings["doorbell_entity"] or old is None or new.state in UNKNOWN:
            return False
        if new.entity_id.startswith("event."):
            return old.state != "unavailable"
        return old.state == "off" and new.state == "on"

    async def ring(self):
        now = time.time()
        if now - self.rang_at < DOORBELL_DEBOUNCE:
            return
        self.rang_at = now
        camera = self.settings["doorbell_camera"]
        message = f"Es hat um {dt_util.now():%H:%M} Uhr geklingelt • " + (
            "Kamera ansehen!" if camera else "Bitte nachsehen!")
        event = Event("doorbell:ring", "doorbell", "Eingang → Klingel", message, {}, "message",
                      "/api/camera_proxy/" + camera if camera else "", urgent=True, camera=camera)
        await self.manual_send(event, DOORBELL_MINUTES)

    # Goodnight check ------------------------------------------------------
    def goodnight_wake_time(self, local):
        """Read a configured date-and-time helper; no invented or expired alarms."""
        entity_id = self.settings["goodnight_alarm_entity"]
        alarm = self.hass.states.get(entity_id) if entity_id else None
        if alarm is None:
            return None
        return alarm_time(alarm.state, self.settings["goodnight_alarm_disabled_value"], local)

    def goodnight_due(self, local, now):
        """When a toggle is chosen it replaces the clock and legacy sleeping mode."""
        s = self.settings
        entity_id = s["goodnight_trigger_entity"]
        if entity_id != self.house.get("goodnight_trigger_entity", ""):
            self.house["goodnight_trigger_entity"] = entity_id
            self.house.pop("goodnight_trigger_state", None)
            self.house.pop("goodnight_at", None)
            self.house.pop("goodnight_key", None)
        if entity_id:
            state = self.hass.states.get(entity_id)
            value = state.state if state else None
            if value not in {"on", "off"}:
                return False
            previous = self.house.get("goodnight_trigger_state")
            self.house["goodnight_trigger_state"] = value
            due = value == "on" and (previous == "off" or self.goodnight_pending)
            self.goodnight_pending = False
            if value == "off":
                self.house.pop("goodnight_at", None)
                self.house.pop("goodnight_key", None)
            return due
        start = clock_time.fromisoformat(s["goodnight_time"])
        since = (local - local.replace(hour=start.hour, minute=start.minute, second=0,
                                       microsecond=0)).total_seconds()
        sleeping = self.house.get("mode") == "sleep" and 0 <= now - self.house.get("mode_at", 0) < 90
        return ((0 <= since < GOODNIGHT_START_MINUTES * 60 or sleeping)
                and self.house.get("goodnight_day") != local.strftime("%Y-%m-%d"))

    def goodnight_event(self, current, now, left_open, silent):
        s = self.settings
        if not s["goodnight_check"]:
            return
        local = dt_util.now()
        due = self.goodnight_due(local, now)
        running = 0 <= now - self.house.get("goodnight_at", 0) < GOODNIGHT_SECONDS
        if not (due or running) or self.nobody_home():
            return
        if due:
            self.house["goodnight_day"] = local.strftime("%Y-%m-%d")
            self.house["goodnight_at"] = now
            # Each real activation deserves one greeting, even after midnight or
            # a quick off/on toggle; scans and reloads retain the same event key.
            self.house["goodnight_key"] = f"goodnight:home:{int(now * 1000)}"
        items = list(left_open)
        windows, others = [], []
        for entity_id in dict.fromkeys([*s["goodnight_windows"], *s["goodnight_entities"]]):
            state = self.hass.states.get(entity_id)
            if state is None or entity_id in s["exclude_entities"] or self.settling(entity_id):
                continue
            name = state.attributes.get("friendly_name") or state.entity_id
            if opening(state) == "windows":
                if not is_open(state):
                    continue
                area = self.info(state).area
                windows.append(window_description(name, area))
                listed = name if not area or area.lower() in name.lower() else f"{name} ({area})"
            elif entity_id in s["goodnight_entities"] and state.state in ACTIVE:
                others.append(name)
                listed = name
            else:
                continue
            if listed not in items and not any(i.startswith(name + " (") for i in items):
                items.append(listed)
        items.sort(key=str.lower)
        shown = ", ".join(items[:4]) + (f" und {len(items) - 4} weitere" if len(items) > 4 else "")
        wake = self.goodnight_wake_time(local)
        speech = goodnight_announcement(wake, ", ".join(sorted(set(others), key=str.lower)),
                                        sorted(set(windows), key=str.lower), s)
        key = self.house.get("goodnight_key", "goodnight:home")
        # A clean check is a spoken greeting only. Open doors/lights still create
        # the usual phone warning, which clears if all issues are resolved.
        message = f"Noch offen oder an: {shown} • Bitte prüfen!" if items else speech
        current[key] = Event(key, "goodnight", "Zuhause → Gute-Nacht-Check",
                             message, {}, "mode_night", speech=speech, speech_only=not items and not s["goodnight_notify_clean"])
        if key in self.records:
            silent.add(key)

    # Frost ----------------------------------------------------------------
    async def frost_events(self, current, now, weather):
        """One evening warning per cold period for plants and outside water."""
        s = self.settings
        if not s["frost_warning"]:
            return
        limit, stamp, local = s["frost_temperature"], now.timestamp(), dt_util.now()
        if 15 <= local.hour < 21 and stamp - self.house.get("frost_checked", 0) >= 3 * 3600:
            self.house["frost_checked"] = stamp
            lows = [weather[1].temperature]
            entity_id = s["weather_entity"] or next(
                (x.entity_id for x in self.hass.states.async_all("weather") if x.state not in UNKNOWN), "")
            if entity_id:
                answer = await self.ask("weather", "get_forecasts", entity_id, type="daily")
                for item in answer.get("forecast", []):
                    when = dt_util.parse_datetime(str(item.get("datetime")))
                    if when is not None and when.tzinfo and now - timedelta(hours=18) < when <= now + timedelta(hours=24):
                        lows.append(number(item.get("templow")))
            lows = [v for v in lows if v is not None]
            if lows and min(lows) <= limit:
                if stamp - self.house.get("frost_last", 0) > 3 * 86400:
                    self.house["frost_at"] = stamp
                self.house["frost_last"] = stamp
        if 0 <= stamp - self.house.get("frost_at", 0) < 12 * 3600:
            current["weather:frost"] = Event(
                "weather:frost", "weather", "Außenbereich → Frost",
                "Frost erwartet • Pflanzen und Außenwasser schützen!", {}, "winter")

    # Finished, detected by power consumption ------------------------------
    def track_power(self, now):
        s = self.settings
        selected = [e for e in s["power_entities"] if e not in s["exclude_entities"]]
        for eid in set(self.power) - set(selected):
            del self.power[eid]
        for eid in selected:
            state = self.value(eid)
            watts = number(state.state) if state else None
            if watts is None:
                if eid in self.power:
                    self.power[eid]["last"] = now  # no reading is not the same as switched off
                continue
            if str(state.attributes.get("unit_of_measurement", "")).lower() == "kw":
                watts *= 1000
            run = self.power.get(eid)
            if watts > s["power_threshold"]:
                self.finished.pop(eid, None)
                self.power.setdefault(eid, {"since": now})["last"] = now
            elif run and now - run["last"] >= s["power_idle_minutes"] * 60:
                del self.power[eid]
                if run["last"] - run["since"] < MIN_RUN_SECONDS:
                    continue
                info = self.info(state)
                name = POWER_SUFFIX.sub("", state.attributes.get("friendly_name") or eid)
                self.finished[eid] = {
                    "title": headline("processes", name, info.area), "at": now, "area": info.area_id,
                    "image": process_image(eid, name),
                    "picture": info.picture if s["area_pictures"] else ""}
