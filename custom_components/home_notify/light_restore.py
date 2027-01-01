"""Capture notification light states and optional, explicitly selected restore targets."""
from datetime import datetime, timezone


def restore_data(state):
    """Preserve native color mode, brightness and effect, not only HS."""
    a = state.attributes
    data = {"entity_id": state.entity_id}
    if a.get("brightness") is not None:
        data["brightness"] = a["brightness"]
    mode = a.get("color_mode")
    if mode == "color_temp":
        if a.get("color_temp_kelvin"):
            data["color_temp_kelvin"] = a["color_temp_kelvin"]
        elif a.get("color_temp"):
            data["color_temp_kelvin"] = round(1000000 / a["color_temp"])
    elif mode in {"hs", "rgb", "rgbw", "rgbww", "xy"}:
        key = mode + "_color"
        if a.get(key) is not None:
            data[key] = list(a[key])
        elif a.get("hs_color") is not None:
            data["hs_color"] = list(a["hs_color"])
    if a.get("effect") and a["effect"] in (a.get("effect_list") or []):
        data["effect"] = a["effect"]
    return data


def _scene_time(value):
    try:
        dt = datetime.fromisoformat(value)
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, TypeError):
        return 0


def _members(profile, ids):
    """Expand known light groups while keeping scope limited to configured lights."""
    result = set()
    for eid in ids or []:
        if not isinstance(eid, str) or eid in result:
            continue
        result.add(eid)
        state = profile.hass.states.get(eid)
        children = state.attributes.get("entity_id", []) if state else []
        if isinstance(children, (list, tuple)):
            result.update(c for c in children if isinstance(c, str) and c.startswith("light."))
    return result



def light_targets(profile, ids):
    """Expand ordinary HA light groups so mixed on/off/color states are saved."""
    seen, result = set(), []
    def visit(eid):
        if eid in seen:
            return
        seen.add(eid)
        state = profile.hass.states.get(eid)
        members = state.attributes.get("entity_id", []) if state else []
        if isinstance(members, (list, tuple)) and members:
            for member in members:
                if isinstance(member, str) and member.startswith("light."):
                    visit(member)
        else:
            result.append(eid)
    for eid in ids:
        visit(eid)
    return result


def _discover(profile, setting, domain, integration):
    selected = profile.settings.get(setting, [])
    if selected:
        return selected
    all_states = getattr(profile.hass.states, "async_all", None)
    if not all_states:
        return []
    return [s.entity_id for s in all_states(domain)
            if getattr(profile.info(s), "platform", "") == integration]

def capture(profile, before):
    """Capture active Adaptive Lighting switches and the Hue scene before signaling."""
    mode = profile.settings.get("light_restore_mode", "state")
    adaptive, already_manual = {}, set()
    if mode in {"adaptive", "auto"} and profile.hass.services.has_service("adaptive_lighting", "set_manual_control"):
        for eid in _discover(profile, "restore_adaptive_switches", "switch", "adaptive_lighting"):
            sw = profile.hass.states.get(eid)
            if sw is None or sw.state != "on":
                continue
            attrs = sw.attributes
            cfg = attrs.get("configuration") or {}
            lights = _members(profile, cfg.get("lights") or attrs.get("lights") or [])
            manual = _members(profile, attrs.get("manual_control") or [])
            for lamp in before:
                if lamp.entity_id in lights and lamp.entity_id not in adaptive:
                    adaptive[lamp.entity_id] = eid
                    if lamp.entity_id in manual or lamp.entity_id in profile.window_red:
                        already_manual.add(lamp.entity_id)
    hue = []
    if mode in {"hue", "auto"}:
        areas = {}
        for lamp in before:
            area = profile.info(lamp).area_id
            if area:
                areas.setdefault(area, []).append(lamp)
        for area, lamps in areas.items():
            # A room scene can affect the whole room. Never activate one to restore
            # an initially dark lamp or a room with an Adaptive Lighting target.
            if any(l.state != "on" or l.entity_id in adaptive for l in lamps):
                continue
            ids = [l.entity_id for l in lamps]
            if any(i in profile.window_red for i in ids):
                continue
            choice = None
            for eid in _discover(profile, "restore_hue_selects", "select", "hue"):
                scene = profile.hass.states.get(eid)
                if scene and profile.info(scene).area_id == area and scene.state in scene.attributes.get("options", []):
                    choice = ("select", "select_option", {"entity_id": eid, "option": scene.state}, ids)
                    break
            if choice is None:
                candidates = [profile.hass.states.get(eid) for eid in profile.settings.get("restore_hue_scenes", [])]
                candidates = [s for s in candidates if s and profile.info(s).area_id == area and _scene_time(s.state)]
                if candidates:
                    scene = max(candidates, key=lambda s: _scene_time(s.state))
                    choice = ("scene", "turn_on", {"entity_id": scene.entity_id}, ids)
            if choice:
                hue.append(choice)
    return {"adaptive": adaptive, "manual": already_manual, "hue": hue}


async def pause_adaptive(profile, plan):
    for lamp, switch in plan["adaptive"].items():
        if lamp in plan.get("manual", set()):
            continue
        await profile.call("adaptive_lighting", "set_manual_control",
                           {"entity_id": switch, "lights": [lamp], "manual_control": True})


async def restore(profile, before, plan):
    snapshots = [(lamp.entity_id, {"on": lamp.state == "on", "data": restore_data(lamp)}) for lamp in before]
    await restore_saved(profile, snapshots, plan)


async def restore_saved(profile, snapshots, plan):
    """Restore serializable snapshots, usable for both brief and persistent signals."""
    restored = set()
    for domain, service, data, ids in plan["hue"]:
        # Do not activate a room scene if the guest mode has since muted its room.
        current = profile.hass.states.get(data["entity_id"])
        if (current and current.state != "unavailable" and
                (domain != "select" or data["option"] in current.attributes.get("options", [])) and
                set(profile.guest_targets(ids)) == set(ids)):
            if await profile.call(domain, service, data):
                restored.update(ids)
    for entity_id, saved in snapshots:
        if entity_id in restored:
            continue
        if saved["on"]:
            await profile.call("light", "turn_on", saved["data"])
        else:
            await profile.call("light", "turn_off", {"entity_id": entity_id})
    # Reset *only* control that Adaptive Notification paused. set_manual_control(false)
    # reapplies the active switch's settings, without changing its on/off state.
    for lamp, switch in plan["adaptive"].items():
        if lamp in plan.get("manual", set()):
            continue
        await profile.call("adaptive_lighting", "set_manual_control",
                           {"entity_id": switch, "lights": [lamp], "manual_control": False})
