"""Commands for the sidebar page: what happens right now, missing entities, backup and restore.

Nothing in here sends a message. The settings themselves are still saved by the options flow."""
from difflib import SequenceMatcher
import re

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er

from .config_flow import PAGES, cleaned, mobile_actions, settings_schema, validate
from .const import CATEGORIES, DEFAULTS, DOMAIN
from .custom_audio import AUDIO_CATEGORIES, with_gas_defaults
from .display_security import split_ids, valid_path, validate_rooms
from .displays import DISPLAY_CATEGORIES
from .rules import CRITICAL
from .signals import presence_mode
from .stages import STAGES
from .topics import LEGACY, TOPICS, shown

ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
# Not entities although they look like some, or nothing which may leave this installation.
TEXTS = ("voice_", "sound_", "image_", "custom_image", "goodnight_alarm_disabled_value", "display_pin", "ack_switch_event_type")
SECRET = {"display_pin", "display_pin_hash"}
FILES = {f"{c}_audio_{k}" for c in AUDIO_CATEGORIES for k in ("media", "upload", "file", "name", "seconds")}
PAGE_OF = {name: page for page, names in reversed(PAGES.items()) for name in names}
PAGE_OF["selected_entities"] = "selection"
KINDS = {c for parts in TOPICS.values() for part in parts for c in part}
HIDDEN = {"categories": set(CATEGORIES), "speak_categories": KINDS, "light_categories": KINDS, "phone_off": {*TOPICS, *LEGACY}}
STAGE_TEXT = {"sound": "Ton oder Ansage", "light": "Licht", "inner": "Sirene innen", "outer": "Sirene außen", "remote": "Weitere Handys"}
PHONES = ("actions", "alarm_remote_actions", "display_android_actions", "display_legacy_actions", "display_kiosk_actions", "display_ios_actions")
BOOLS = {"window_light"}
KNOWN = {"actions": [], **DEFAULTS}


class ImportProblem(ValueError):
    """Shown as is."""


def stored(entry):
    return with_gas_defaults({k: v for k, v in {**entry.data, **entry.options}.items() if k != "person"})


# ---------------------------------------------------------------- entities which are gone
def _walk(value, found):
    if isinstance(value, str):
        if ENTITY.match(value):
            found.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            _walk(item, found)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _walk(item, found)


def used(settings):
    """Every entity and phone in the settings: {id: [setting, …]}."""
    result = {}
    for name, value in settings.items():
        if name not in KNOWN or name.startswith(TEXTS) or name in FILES:
            continue
        found = []
        _walk(value, found)
        for entity in dict.fromkeys(found):
            result.setdefault(entity, []).append(name)
    return result


def _words(entity):
    return " ".join(sorted(entity.split(".", 1)[1].split("_")))


def missing(hass, settings):
    """Ids which exist neither as a state nor in the registry, e.g. after renaming, with what could be meant."""
    registry, phones, result = er.async_get(hass), set(mobile_actions(hass)), []
    for entity, names in used(settings).items():
        domain = entity.split(".", 1)[0]
        if domain == "notify":
            if entity in phones:
                continue
            others = [(p, p.removeprefix("notify.mobile_app_").replace("_", " ")) for p in phones]
        else:
            if hass.states.get(entity) or registry.async_get(entity):
                continue
            others = [(s.entity_id, s.name) for s in hass.states.async_all(domain)]
        others.sort(key=lambda o: -SequenceMatcher(None, _words(entity), _words(o[0])).ratio())
        result.append({"entity": entity, "settings": [{"name": n, "page": PAGE_OF.get(n, "")} for n in names],
                       "choices": [{"value": value, "label": label} for value, label in others[:200]]})
    return sorted(result, key=lambda item: item["entity"])


def _swap(value, old, new):
    if isinstance(value, str):
        return new if value == old else value
    if isinstance(value, dict):
        return {k: _swap(v, old, new) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        changed = [_swap(v, old, new) for v in value]
        plain = all(isinstance(v, str) for v in changed)
        return list(dict.fromkeys(v for v in changed if v)) if plain and old in value else changed
    return value


def swapped(settings, old, new):
    return {name: _swap(value, old, new) if name in names else value
            for names in [used(settings).get(old, [])] for name, value in settings.items()}


# ---------------------------------------------------------------- backup and restore
def exported(settings):
    return {k: v for k, v in settings.items() if k in KNOWN and k not in SECRET and k not in FILES and v != KNOWN[k]}


def without_lost_phones(hass, given):
    """A phone which is no longer connected must not stop a restore: (the rest, what was left out)."""
    there, lost, result = set(mobile_actions(hass)), [], dict(given)
    for name in PHONES:
        if isinstance(value := given.get(name), list) and all(isinstance(v, str) for v in value):
            result[name] = [v for v in value if v in there]
            lost += [v for v in value if v not in there]
    if given.get("actions") and not result.get("actions"):
        result.pop("actions")       # the phones chosen now stay
    return result, sorted(set(lost))


def imported(hass, settings, given):
    """The settings after pasting a backup. Every value has to pass the same checks as in the forms."""
    if not isinstance(given, dict):
        raise ImportProblem("Der Text ist keine gültige Einrichtung.")
    unknown = sorted(k for k in given if k not in KNOWN)
    if unknown:
        raise ImportProblem(f"Das kennt diese Version nicht: {', '.join(unknown[:5])}")
    given = {k: v for k, v in given.items() if k not in SECRET and k not in FILES}
    actions, result = mobile_actions(hass), {}
    for name, value in given.items():
        try:
            if name == "announce_presence":
                value = presence_mode(value)        # a switch in old setups
            if name in HIDDEN:
                if not isinstance(value, list) or not set(value) <= HIDDEN[name]:
                    raise ValueError
            elif name == "selected_entities":
                if not isinstance(value, list) or not all(isinstance(v, str) and ENTITY.match(v) for v in value):
                    raise ValueError
            elif name in BOOLS:
                if not isinstance(value, bool):
                    raise ValueError
            elif value != "":
                value = settings_schema([name], actions, {})({name: value})[name]
            elif KNOWN[name] != "":
                raise ValueError
            if name in {"display_default_path", "display_music_path", "display_alarm_path", "display_message_path"} and not valid_path(value):
                raise ValueError
            if name == "display_browser_ids":
                value = ", ".join(split_ids(value))
            if name == "display_room_routes":
                value = validate_rooms(value, actions, DISPLAY_CATEGORIES)
        except (vol.Invalid, ValueError, TypeError, KeyError) as err:
            raise ImportProblem(f"Die Angabe „{name}“ ist ungültig.") from err
        result[name] = value
    for name in PHONES:
        gone = [a for a in result.get(name, []) if a not in actions]
        if gone:
            raise ImportProblem(f"Dieses Handy gibt es hier nicht: {gone[0]}")
    if problems := validate(cleaned([], result), actions):
        raise ImportProblem(f"Die Angabe „{next(iter(problems))}“ ist ungültig.")
    # Sounds, the display code and the phones stay as they are if the text does not name them.
    keep = {k: v for k, v in settings.items() if k in SECRET or k in FILES or k == "actions" or k not in KNOWN}
    return {**keep, **result}


# ---------------------------------------------------------------- what happens right now
def _names(hass, entities):
    return [(s.name if (s := hass.states.get(e)) else e.removeprefix("notify.mobile_app_").replace("_", " ")) for e in entities]


def _output(name, on, targets, blocked, text=""):
    state = "off" if not on else "stop" if blocked or not targets else "yes"
    return {"name": name, "state": state, "targets": targets if on else [],
            "text": "Ausgeschaltet" if not on else blocked or (text if targets else "Nichts ausgewählt")}


def flow(profile, topic):
    """The way of one kind of message from the trigger to phone, speakers and lamps, as it would be now."""
    hass, s = profile.hass, profile.settings
    phone, speak, light = TOPICS[topic]
    category = phone[0]
    kind = speak[0] if speak else category
    danger, on = category in CRITICAL, shown(topic, s, CATEGORIES)
    quiet, absent, empty, guest = profile.quiet(category), profile.absent(category), profile.nobody_home(), profile.guest_mode_active()
    general = "Meldungen sind ganz ausgeschaltet" if not s["enabled"] else "Ruhezeit" if quiet else "Nur wenn du zu Hause bist" if absent else ""
    speakers = profile.configured_speakers(kind)
    route = profile.announce_route(kind)[0] if speakers else []
    heard = general or ("Niemand zu Hause" if empty and not danger else "") or \
        ("" if profile.sound_time(kind) else "Außerhalb der Ton-Zeiten") or ("" if not speakers or route else "Gerade ist kein Lautsprecher passend")
    if speakers and not heard and not profile.voice_configured(kind):
        heard = "Es fehlt eine Stimme oder ein eigener Ton"
    lamps = s["window_lights"] if topic == "windows" else s["signal_lights"]
    dark = general or ("Niemand zu Hause" if empty and not danger else "")
    watched = profile.preview()["monitored"].get(category, [])
    always = "Kommt immer durch" if danger else ""
    return {
        "watched": [w["name"] for w in watched][:60], "counted": category in CATEGORIES,
        "steps": [
            {"name": "Meldungen eingeschaltet", "ok": bool(s["enabled"]), "text": ""},
            {"name": "Keine Ruhezeit", "ok": not quiet, "text": always or (f"{s['quiet_start'][:5]} bis {s['quiet_end'][:5]} Uhr" if s["quiet_enabled"] else "Keine eingestellt")},
            {"name": "Passt zu deiner Anwesenheit", "ok": not absent, "text": "Nur wenn du zu Hause bist" if category in s["home_only"] else "Kommt auch unterwegs"},
            {"name": "Jemand ist zu Hause", "ok": not empty or danger, "text": "Zählt nur für Ansage und Licht" if not danger else always},
            *([{"name": "Gastmodus ist an", "ok": True, "text": "Gastbereiche bleiben still" + (", außer bei Gefahr" if danger else "")}] if guest else [])],
        "outputs": [
            _output("Handy", on["topic_phone"], _names(hass, s["actions"]), general),
            _output("Ansage", on["topic_speak"], _names(hass, route or speakers), heard),
            _output("Licht", on["topic_light"], _names(hass, lamps), dark)],
        "stages": [{"seconds": seconds, "text": STAGE_TEXT[name]} for name, seconds in STAGES] if topic == "alarm" and s["alarm_stages"] else []}


def overview(profile):
    hass, s = profile.hass, profile.settings
    active = [{"title": r["event"].get("title", ""), "message": r["event"].get("message", ""), "ack": bool(r.get("ack")),
               "waiting": not r.get("channels"), "danger": r["event"].get("category") in CRITICAL}
              for r in profile.records.values() if r.get("event") and not r.get("condition_cleared")]
    last, seen = [], set()
    for item in reversed(profile.history):
        mark = (item["time"][:16], item["event"], item["status"])
        if mark not in seen and item["status"] != "Löschen angefordert":
            seen.add(mark)
            last.append({"time": item["time"], "title": item["title"], "status": item["status"]})
    panels = [{"name": hass.states.get(i["entity_id"]).name, "state": hass.states.get(i["entity_id"]).state}
              for i in profile.preview()["monitored"].get("alarm", []) if i["entity_id"].startswith("alarm_control_panel.")]
    return {"loaded": True, "enabled": bool(s["enabled"]), "quiet": profile.quiet("windows"), "guest": profile.guest_mode_active(),
            "empty": profile.nobody_home(), "active": active, "last": last[:25], "panels": panels,
            "phones": _names(hass, s["actions"]), "missing": missing(hass, stored(profile.entry))}


# ---------------------------------------------------------------- commands
def _command(kind, **fields):
    """Every command is for administrators only."""
    def wrap(function):
        @callback
        def run(hass, connection, msg):
            entry = hass.config_entries.async_get_entry(msg["entry"])
            if entry is None or entry.domain != DOMAIN:
                connection.send_error(msg["id"], "not_found", "Dieses Profil gibt es nicht.")
                return
            try:
                connection.send_result(msg["id"], function(hass, entry, msg))
            except ImportProblem as err:
                connection.send_error(msg["id"], "invalid", str(err))
        return websocket_api.require_admin(websocket_api.websocket_command(
            {vol.Required("type"): f"{DOMAIN}/{kind}", vol.Required("entry"): str, **{vol.Required(k): v for k, v in fields.items()}})(run))
    return wrap


def _save(hass, entry, settings):
    hass.config_entries.async_update_entry(entry, options=settings)
    hass.config_entries.async_schedule_reload(entry.entry_id)


@_command("overview")
def ws_overview(hass, entry, msg):
    profile = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    return overview(profile) if profile else {"loaded": False, "missing": missing(hass, stored(entry))}


@_command("flow", topic=vol.In(list(TOPICS)))
def ws_flow(hass, entry, msg):
    profile = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if not profile:
        raise ImportProblem("Adaptive Notification startet gerade neu.")
    return flow(profile, msg["topic"])


@_command("replace", old=str, new=str)
def ws_replace(hass, entry, msg):
    """Put another entity in the place of a missing one, in the profiles of all persons."""
    old, new = msg["old"], msg["new"]
    if new and (new.split(".")[0] != old.split(".")[0] or not (hass.states.get(new) or new in mobile_actions(hass))):
        raise ImportProblem("Diese Entität passt hier nicht.")
    changed = 0
    for other in hass.config_entries.async_entries(DOMAIN):
        settings = stored(other)
        if old not in used(settings):
            continue
        fresh = swapped(settings, old, new)
        if not fresh.get("actions"):
            raise ImportProblem("Ein Handy muss ausgewählt bleiben.")
        _save(hass, other, fresh)
        changed += 1
    return {"changed": changed}


@_command("export")
def ws_export(hass, entry, msg):
    return exported(stored(entry))


@_command("import", config=dict)
def ws_import(hass, entry, msg):
    given, lost = without_lost_phones(hass, msg["config"])
    _save(hass, entry, imported(hass, stored(entry), given))
    return {"lost": _names(hass, lost)}


def async_register(hass):
    for command in (ws_overview, ws_flow, ws_replace, ws_export, ws_import):
        websocket_api.async_register_command(hass, command)
