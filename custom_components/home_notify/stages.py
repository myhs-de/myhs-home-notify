"""A burglar alarm rises in steps, and heat counts as fire.

The phone knows at once. Sound, light, the siren inside, the siren outside and other people follow
one after the other, so a false alarm can be acknowledged before the whole street hears it."""
import logging

from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .rules import UNKNOWN, Event, number

_LOGGER = logging.getLogger(__name__)
STAGES = (("sound", 20), ("light", 40), ("inner", 90), ("outer", 150), ("remote", 300))
LONGEST = 900         # after that only the phone goes on
OUTER_SECONDS = 180   # a siren outside is usually allowed for three minutes at most
HEAT_BACK = 2         # degrees below the limit until it is over


class Stages:
    """Mixed into Profile."""

    def staged(self, event):
        """Only a real burglar alarm; fire, gas, water and samples are loud at once."""
        return (self.settings["alarm_stages"] and event.category == "alarm" and event.image != "smoke"
                and not event.key.startswith("manual:"))

    def start_stages(self, event):
        rec = self.records.get(event.key)
        if rec is None or (rec.get("stages") or {}).get("incident") == rec["incident"]:
            return
        rec["stages"] = {"incident": rec["incident"], "at": dt_util.utcnow().timestamp(), "done": []}
        self.plan_stages()

    def stages_over(self, key, rec):
        """One acknowledgement is enough: speakers, lamps and sirens belong to the whole house."""
        if rec.get("ack") or rec.get("condition_cleared"):
            return True
        others = (p.records.get(key) for p in self.hass.data.get(DOMAIN, {}).values() if p is not self)
        return any(other and other.get("ack") and not other.get("condition_cleared") for other in others)

    async def acknowledged_stages(self):
        """Called with our lock; the others follow with their own."""
        await self.run_stages()
        for profile in list(self.hass.data.get(DOMAIN, {}).values()):
            if profile is not self and profile.sirens:
                self.hass.async_create_task(profile.stage_due())

    def plan_stages(self):
        """Look again exactly when the next step is due."""
        if self.stage_timer:
            self.stage_timer()
            self.stage_timer = None
        now, times = dt_util.utcnow().timestamp(), [siren["until"] for siren in self.sirens.values()]
        for key, rec in self.records.items():
            stages = rec.get("stages")
            if stages and not self.stages_over(key, rec):
                times += [stages["at"] + seconds for name, seconds in STAGES if name not in stages["done"]]
        times = [t for t in times if t > now]
        if times and not self.stopping:
            self.stage_timer = async_call_later(self.hass, min(times) - now + 0.1, self.stage_due)

    async def stage_due(self, _now=None):
        self.stage_timer = None
        if self.stopping:
            return
        async with self.lock:
            await self.run_stages()
            await self.save()

    def loud_outputs(self, event):
        """What a repetition may use now: None means everything, as for all other alarms."""
        if not self.staged(event):
            return None
        stages = (self.records.get(event.key) or {}).get("stages")
        if not stages or self.stages_over(event.key, self.records[event.key]) or dt_util.utcnow().timestamp() - stages["at"] >= LONGEST:
            return set()
        return {"sound", "light"} & set(stages["done"])

    async def run_stages(self):
        """Take every step which is due; returns whether anything changed."""
        now, changed = dt_util.utcnow().timestamp(), False
        for key, rec in list(self.records.items()):
            stages = rec.get("stages")
            if (not stages or stages["incident"] != rec.get("incident") or self.stages_over(key, rec)
                    or not self.settings["enabled"] or self.muted_now(key)):
                continue
            elapsed = now - stages["at"]
            for name, seconds in STAGES:
                if name in stages["done"] or not seconds <= elapsed < LONGEST:
                    continue
                stages["done"].append(name)
                changed = True
                await self.take_stage(name, key, rec, stages["at"])
        changed |= await self.quiet_sirens(now)
        self.plan_stages()
        return changed

    async def take_stage(self, name, key, rec, started):
        event = Event(**rec["event"])
        if name in ("sound", "light"):
            self.signal_event(event, {name})
        elif name == "inner":
            target = self.alarm_target(event) if "alarm" in self.settings["speak_categories"] else ""
            await self.siren_on(target, key, started + LONGEST)
        elif name == "outer":
            await self.siren_on(self.settings["alarm_outer_entity"], key, started + STAGES[3][1] + OUTER_SECONDS)
        else:
            payload = {"title": event.title, "message": "Alarm seit 5 Min. nicht quittiert • Bitte kümmern!", "data": {
                "tag": "hn_remote_" + rec["incident"], "push": {"interruption-level": "time-sensitive"}}}
            if self.settings["critical_alerts"]:
                payload["data"]["push"] = {"sound": {"name": "default", "critical": 1, "volume": 1.0}}
            for action in self.settings["alarm_remote_actions"]:
                if await self.send_payload(action, payload, (key, action, "remote")):
                    self.log("Weitergemeldet", rec["event"], action)

    async def siren_on(self, target, key, until):
        """Only a siren which was off belongs to us and is switched off again."""
        state = self.hass.states.get(target) if target else None
        if state is None or state.state != "off":
            return
        self.sirens[target] = {"key": key, "until": until}
        await self.call(target.split(".", 1)[0], "turn_on", {"entity_id": target})

    async def quiet_sirens(self, now):
        changed = False
        for target, siren in list(self.sirens.items()):
            rec = self.records.get(siren["key"])
            if rec and not self.stages_over(siren["key"], rec) and now < siren["until"]:
                continue
            state = self.hass.states.get(target)
            if state is None or state.state in UNKNOWN:
                continue        # try again as soon as it answers
            changed = True
            fire = any(r["event"].get("image") == "smoke" and r["event"]["category"] == "alarm" and not r.get("condition_cleared")
                       and not k.startswith("manual:") for k, r in self.records.items())
            if fire and target == self.settings["alarm_trigger_entity"]:
                del self.sirens[target]      # it belongs to the fire alarm now
                continue
            if state.state == "off" or await self.call(target.split(".", 1)[0], "turn_off", {"entity_id": target}):
                del self.sirens[target]
        return changed

    # ------------------------------------------------------------ heat
    def too_hot(self, state):
        """Is this chosen sensor above the limit? It ends a little below, so it does not flutter."""
        if state.entity_id.startswith("binary_sensor."):
            return state.state == "on"
        value = number(state.state)
        if value is None:
            return False
        if state.attributes.get("unit_of_measurement") == "°F":
            value = (value - 32) / 1.8
        return value >= self.settings["heat_limit"] - (HEAT_BACK if state.entity_id in self.hot else 0)

    def heat_seconds(self, state):
        """How long it has been too hot, None for everything else."""
        entity_id = state.entity_id
        if entity_id not in self.settings["heat_entities"] or state.state in UNKNOWN:
            return None
        if not self.too_hot(state):
            self.hot.pop(entity_id, None)
            return None
        now = dt_util.utcnow().timestamp()
        return now - self.hot.setdefault(entity_id, now)

    @callback
    def heat_changed(self, state):
        """Look at once when a sensor crosses the limit, and again when that is certain."""
        if state.entity_id not in self.settings["heat_entities"] or state.state in UNKNOWN:
            return False
        return self.too_hot(state) != (state.entity_id in self.hot)
