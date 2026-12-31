"""Optional telephone monitor on the existing state_changed listener."""
from dataclasses import asdict
from datetime import time as clock_time
import time
from homeassistant.util import dt as dt_util

from .call_history import transition, display
from .rules import Event

CALL_KEY = "manual:telephone"

def in_window(start, end):
    now = dt_util.now().time().replace(tzinfo=None)
    a, b = clock_time.fromisoformat(start), clock_time.fromisoformat(end)
    return a == b or (a <= now < b if a < b else now >= a or now < b)

class Telephone:
    def call_paused(self):
        target = self.settings["call_pause_entity"]
        state = self.hass.states.get(target) if target else None
        return bool(target and (state is None or state.state != "off"))

    def call_output_allowed(self):
        if self.call_paused() or self.guest_mode_active() or not in_window(self.settings["call_start"], self.settings["call_end"]):
            return False
        target = self.settings["call_mode_entity"]
        state = self.hass.states.get(target) if target else None
        return not target or bool(state and state.state in {"armed_home", "home", "Anwesend", "anwesend"})

    def call_speakers(self):
        base = list(self.settings["call_speakers"])
        extra = self.settings["call_extra_speakers"]
        door = self.settings["call_extra_door"]
        state = self.hass.states.get(door) if door else None
        if extra and (not door or state and state.state in {"on", "open"}) and in_window(
                self.settings["call_extra_start"], self.settings["call_extra_end"]):
            base.extend(extra)
        return list(dict.fromkeys(base))

    async def call_changed(self, old, new, attrs, when):
        async with self.lock:
            if self.stopping or not self.settings["enabled"]:
                return
            # A paused monitor must never announce or retain an in-progress call.
            if self.call_paused():
                self.call_active = None
                if CALL_KEY in self.manual:
                    self.manual.pop(CALL_KEY, None)
                    self.manual_until.pop(CALL_KEY, None)
                    await self.reconcile(CALL_KEY, None)
                    await self.save()
                return
            before = self.call_history
            history, active, ringing = transition(
                before, self.call_active, old, new, attrs, when, self.settings["call_show_number"])
            self.call_active = active
            if history == before and not ringing:
                return
            # Opt-in: old dashboard helper belongs to just one selected profile.
            self.call_history = history if self.settings["call_show_number"] else [
                {k: v for k, v in e.items() if k != "number"} for e in history]
            target = self.settings["call_list_entity"]
            if target and self.settings["call_log"] and history:
                helper = self.hass.states.get(target)
                if helper and helper.state != "unavailable":
                    text = display(self.call_history[-1])[:int(helper.attributes.get("max", 100))]
                    if helper.state != text:
                        await self.call("input_text", "set_value", {"entity_id": target, "value": text})
            # Never send a delayed ringing notification after answering/hanging up.
            current = self.hass.states.get(self.settings["call_monitor"])
            if ringing and current and current.state == "ringing" and self.call_output_allowed():
                message = "Anruf von " + ringing["caller"]
                event = Event(CALL_KEY, "calls", "Telefon → Eingehender Anruf", message,
                              image="message", speech=message)
                self.manual[CALL_KEY] = asdict(event)
                self.manual_until[CALL_KEY] = time.time() + 120
                await self.reconcile(CALL_KEY, event)
            elif new != "ringing" and CALL_KEY in self.manual:
                self.manual.pop(CALL_KEY, None)
                self.manual_until.pop(CALL_KEY, None)
                await self.reconcile(CALL_KEY, None)
            await self.save()
