"""A room lamp stays red while its window should be closed and somebody is there.

With window_light_until_closed an advice counts until the window is closed, even if it ends earlier."""
from datetime import time as clock_time

from homeassistant.util import dt as dt_util

from .light_restore import restore_data, capture, pause_adaptive, restore_saved, light_targets

RED = [255, 0, 0]
HOLD_MINUTES = 3   # a motion sensor may report "empty" while somebody sits still
SETTLE = 10        # seconds until a lamp has taken over the colour


def still_red(state):
    if state.state != "on":
        return False
    rgb = state.attributes.get("rgb_color")
    return rgb is None or (rgb[0] > 200 and rgb[1] < 60 and rgb[2] < 60)


class WindowLight:
    """Mixed into Profile."""

    def window_lamps(self):
        """The lamps chosen for this, otherwise the signal lamps."""
        if not self.settings["window_light"]:
            return []
        return self.settings["window_lights"] or self.settings["signal_lights"]

    def night(self):
        """The quiet hours, whether or not they are used for messages."""
        now = dt_util.now().time().replace(tzinfo=None)
        start = clock_time.fromisoformat(self.settings["quiet_start"])
        end = clock_time.fromisoformat(self.settings["quiet_end"])
        if start == end:
            return False
        return start <= now < end if start < end else now >= start or now < end

    def open_rooms(self, current):
        """(rooms with a current advice to close, rooms which cannot be judged right now)."""
        advised, unknown = set(), set()
        for key in set(current) | set(self.records):
            category, _, entity_id = key.partition(":")
            state = self.hass.states.get(entity_id) if category == "windows" else None
            if state is None or self.muted_now(key):
                continue
            event = current.get(key)
            if event is None:
                if key in current:
                    unknown.add(self.info(state).area_id)
            elif "schließen" in event.message:
                advised.add(self.info(state).area_id)
                if self.settings["window_light_until_closed"]:
                    self.window_latch.add(entity_id)
        self.keep_latched(advised, unknown)
        advised.discard(None)
        return advised, unknown

    def keep_latched(self, advised, unknown):
        for entity_id in list(self.window_latch):
            state = self.hass.states.get(entity_id)
            if not self.settings["window_light_until_closed"] or (state and state.state in {"off", "closed"}):
                self.window_latch.discard(entity_id)
            elif state is not None and not self.muted_now("windows:" + entity_id):
                (unknown if state.state in {"unknown", "unavailable"} else advised).add(self.info(state).area_id)

    async def update_window_lights(self, current, now):
        before = repr((self.window_red, sorted(self.window_latch)))
        advised, unknown = self.open_rooms(current)
        selected = [e for e in self.guest_targets(light_targets(self, self.window_lamps())) if e not in self.settings["exclude_entities"]]
        night = self.night()
        pending, manual_areas = {}, set()
        for entity_id in {*selected, *self.window_red}:
            state = self.hass.states.get(entity_id)
            if state is None or state.state not in {"on", "off"} or entity_id in self.flashing:
                continue
            area_id = self.info(state).area_id
            saved = self.window_red.get(entity_id)
            open_window = entity_id in selected and area_id in advised
            if saved and entity_id in selected and area_id in unknown and not open_window:
                continue
            empty = self.empty_minutes(area_id, now)
            present = empty is not None and (empty < HOLD_MINUTES if saved and not saved["manual"] else empty == 0)
            if saved is None:
                if not open_window or not present or night \
                        or (self.settings["window_light_only_on"] and state.state != "on"):
                    continue
                plan = capture(self, [state])
                # Keep the optional restoration plan in the existing persisted record.
                plan["manual"] = list(plan["manual"])
                self.window_red[entity_id] = {"on": state.state == "on", "data": restore_data(state),
                                              "at": now, "manual": False, "restore": plan}
                await pause_adaptive(self, plan)
                await self.call("light", "turn_on", {"entity_id": entity_id, "rgb_color": RED,
                                                     "brightness_pct": 100})
                continue
            if not saved["manual"] and now - saved["at"] >= SETTLE and not still_red(state):
                saved["manual"] = True  # somebody used the switch; that counts
            if open_window and (saved["manual"] or (present and not night)):
                continue
            if not saved["manual"]:
                pending.setdefault(area_id, []).append((entity_id, saved))
            else:
                manual_areas.add(area_id)
            del self.window_red[entity_id]
        # Restore a room scene only after all of its red signals have ended.
        blocked = set(manual_areas)
        for eid in set(self.window_red) | self.flashing:
            state = self.hass.states.get(eid)
            if state is not None:
                blocked.add(self.info(state).area_id)
        for area, snapshots in pending.items():
            if area in blocked:
                # A partially ended room indication must not later recall an old
                # scene over a lamp that has already been individually restored.
                for eid, saved in self.window_red.items():
                    state = self.hass.states.get(eid)
                    if state and self.info(state).area_id == area and saved.get("restore"):
                        saved["restore"]["hue"] = []
            adaptive, manual, hue = {}, set(), []
            for _, saved in snapshots:
                plan = saved.get("restore", {})
                adaptive.update(plan.get("adaptive", {}))
                manual.update(plan.get("manual", []))
                hue.extend(plan.get("hue", []))
            apply_hue = []
            if area and area not in blocked and not adaptive and hue and all(s["on"] for _, s in snapshots):
                domain, service, data, _ = hue[0]
                apply_hue = [(domain, service, data, [eid for eid, _ in snapshots])]
            await restore_saved(self, snapshots, {"adaptive": adaptive, "manual": manual, "hue": apply_hue})
        return before != repr((self.window_red, sorted(self.window_latch)))
