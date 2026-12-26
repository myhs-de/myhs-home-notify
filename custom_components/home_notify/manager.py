"""Persistent notification lifecycle for a single person."""
import asyncio
from dataclasses import asdict
from datetime import time as clock_time, timedelta
import logging
import time

from homeassistant.core import callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import CATEGORIES, DOMAIN, DEFAULTS, IMAGE_URL, SCAN_SECONDS
from .relevance import Info, is_relevant
from .rules import Event, classify, tag, CRITICAL, URGENT

_LOGGER = logging.getLogger(__name__)
LIVE_MIN_SECONDS = 60

def image_url(event, custom=""):
    """Every push has an image: own path/URL, bundled image or category image."""
    if "/" in event.image:
        return event.image
    if custom:
        return custom
    name = event.image or (event.category if event.category in CATEGORIES else "message")
    return f"{IMAGE_URL}/{name}.png"

class Profile:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.settings = {**DEFAULTS, **entry.data, **entry.options}
        self.person = entry.data["person"]
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.records = {}
        self.history = []
        self.manual = {}
        self.retry_after = {}
        self.lock = asyncio.Lock()
        self.stopping = False
        self.unsub = []
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.started_at = time.monotonic()

    async def start(self):
        data = await self.store.async_load() or {}
        self.records = data.get("records", {})
        self.history = data.get("history", [])
        self.manual = data.get("manual", {})
        self.unsub.append(async_track_time_interval(
            self.hass, self.scan, timedelta(seconds=SCAN_SECONDS)))
        self.unsub.append(self.hass.bus.async_listen("state_changed", self.urgent_event))
        # Wait for the first scheduled scan to allow other integrations to initialize.

    async def stop(self):
        self.stopping = True
        for unsubscribe in self.unsub:
            unsubscribe()
        self.unsub.clear()
        async with self.lock:
            await self.save()

    @callback
    def urgent_event(self, event):
        if self.stopping or not self.settings["enabled"]:
            return
        old, new = event.data.get("old_state"), event.data.get("new_state")
        if new is None or (old is not None and old.state == new.state):
            return
        domain = new.entity_id.split(".", 1)[0]
        if (domain == "alarm_control_panel" or
            (domain == "binary_sensor" and new.attributes.get("device_class") in ("water", "moisture"))):
            if time.monotonic() - self.started_at >= 30:
                self.hass.async_create_task(self.scan())

    @property
    def active_count(self):
        return sum(1 for r in self.records.values() if r.get("channels"))

    def quiet(self, category):
        if category in CRITICAL or not self.settings["quiet_enabled"]:
            return False
        now = dt_util.now().time().replace(tzinfo=None)
        start = clock_time.fromisoformat(self.settings["quiet_start"])
        end = clock_time.fromisoformat(self.settings["quiet_end"])
        if start == end:
            return False
        return start <= now < end if start < end else now >= start or now < end

    async def save(self):
        await self.store.async_save({"records": self.records, "history": self.history[-100:], "manual": self.manual})
        async_dispatcher_send(self.hass, self.signal)

    def log(self, status, event, action):
        self.history.append({"time": dt_util.utcnow().isoformat(),
                             "status": status, "title": event.get("title", ""),
                             "event": event.get("key", ""), "action": action})
        self.history = self.history[-100:]

    async def send_payload(self, action, payload, retry_key):
        now = time.time()
        if self.retry_after.get(retry_key, 0) > now:
            return False
        if not action.startswith("notify.mobile_app_"):
            return False
        domain, service = action.split(".", 1)
        if not self.hass.services.has_service(domain, service):
            self.retry_after[retry_key] = now + 120
            _LOGGER.warning("Benachrichtigungsaktion nicht verfügbar: %s (%s)", action, self.person)
            return False
        try:
            await self.hass.services.async_call(domain, service, payload, blocking=True)
            self.retry_after.pop(retry_key, None)
            return True
        except Exception as exc:
            self.retry_after[retry_key] = now + 120
            _LOGGER.warning("Home Notify konnte %s nicht aufrufen (%s): %s", action, self.person, type(exc).__name__)
            return False

    async def reconcile(self, key, event, preserve=False):
        """One record per event, independent of how many destination devices it has."""
        rec = self.records.get(key)
        if event is None and preserve:
            return False
        if rec is None and event is None:
            return False
        if rec is None:
            rec = {"event": asdict(event), "channels": {}}
            self.records[key] = rec
            changed = True
        else:
            changed = False
        desired = {}
        if event is not None and self.settings["enabled"]:
            for action in self.settings.get("actions", []):
                desired[action + "|push"] = (action, False)
                if event.live and self.settings["live_enabled"]:
                    desired[action + "|live"] = (action, True)

        channels = rec["channels"]
        # End old destinations and channels even during quiet hours.
        for channel in list(channels):
            if channel in desired:
                continue
            action, kind = channel.rsplit("|", 1)
            t = tag(self.entry.entry_id, key, kind == "live")
            payload = {"message": "clear_notification", "data": {"tag": t}}
            if await self.send_payload(action, payload, (key, channel, "clear")):
                self.log("Löschen angefordert", rec["event"], action)
                del channels[channel]
                changed = True

        if event is not None:
            data = asdict(event)
            if rec["event"] != data:
                rec["event"] = data
                changed = True
            if not self.quiet(event.category):
                for channel, (action, live) in desired.items():
                    t = tag(self.entry.entry_id, key, live)
                    extra = {"tag": t}
                    if live:
                        extra.update({"live_update": True, **event.live})
                    else:
                        extra["group"] = "home_notify_" + self.entry.entry_id[:10] + "_" + event.category
                        extra["image"] = image_url(event, self.settings["custom_image"])
                        sound = self.settings["sound_urgent" if event.category in URGENT else "sound_normal"]
                        if sound:
                            extra["push"] = {"sound": sound}
                    old = channels.get(channel)
                    # Live Activity title is immutable; retain its initial title.
                    title = old.get("payload", {}).get("title", event.title) if old and live else event.title
                    payload = {"title": title, "message": event.message, "data": extra}
                    now = time.time()
                    identical = old and old["payload"] == payload
                    reminder = (not live and old and self.settings["reminder_minutes"]
                                and now - old["at"] >= self.settings["reminder_minutes"] * 60)
                    if identical and not reminder:
                        continue
                    if old and live and now - old["at"] < LIVE_MIN_SECONDS:
                        continue
                    outgoing = {**payload, "data": dict(extra)}
                    if live and old:
                        outgoing["data"]["silent"] = True
                    if old and not live and not reminder and event.category == "battery":
                        # A falling percentage refreshes the message without another sound.
                        outgoing["data"]["push"] = {"sound": "none"}
                    # Keep reminders as ordinary pushes with stable tags.
                    if await self.send_payload(action, outgoing, (key, channel, "send")):
                        channels[channel] = {"payload": payload, "at": now}
                        self.log("Aktualisiert" if old else "Gesendet", data, action)
                        changed = True

        # No delivery yet (e.g. quiet hours or unavailable destination) is retried
        # on the following scan; an unsent record is harmless.
        if event is None and not channels:
            del self.records[key]
            changed = True
        return changed

    async def scan(self, _now=None):
        if self.stopping or self.lock.locked():
            return
        async with self.lock:
            if self.stopping:
                return
            await self._scan_locked()

    def info(self, state):
        """Collect registry facts used to separate relevant entities from noise."""
        entities = er.async_get(self.hass)
        entry = entities.async_get(state.entity_id)
        names = [state.entity_id, state.attributes.get("friendly_name")]
        siblings = frozenset()
        area_id = entry.area_id if entry else None
        if entry and entry.device_id:
            device = dr.async_get(self.hass).async_get(entry.device_id)
            if device:
                area_id = area_id or device.area_id
                names += [device.name, device.name_by_user, device.manufacturer, device.model]
            siblings = frozenset(e.entity_id for e in er.async_entries_for_device(entities, entry.device_id))
        members = state.attributes.get("entity_id")
        covered = False
        if isinstance(members, (list, tuple)) and members:
            states = [self.hass.states.get(m) for m in members]
            cls = state.attributes.get("device_class")
            covered = all(s is not None and s.attributes.get("device_class") == cls
                          and s.entity_id not in self.settings["exclude_entities"] for s in states)
        area = ar.async_get(self.hass).async_get_area(area_id) if area_id else None
        return Info(entry.platform if entry else "", tuple(n for n in names if n), siblings,
                    area.name if area else "", covered)

    def evaluate(self, state, now):
        """Classify a state and drop events (and pending ones) which are only noise."""
        if not classify(state, self.settings, now):
            return {}
        info = self.info(state)
        found = classify(state, self.settings, now, info.area)
        cls = state.attributes.get("device_class")
        return {k: e for k, e in found.items()
                if is_relevant(k.split(":", 1)[0], state.entity_id, cls, info, self.settings)}

    async def _scan_locked(self):
        current = {}
        if self.settings["enabled"]:
            now = dt_util.utcnow()
            for state in self.hass.states.async_all():
                if state.entity_id in self.settings["exclude_entities"]:
                    continue
                domain = state.entity_id.split(".", 1)[0]
                if domain in {"update", "sensor", "binary_sensor", "cover", "alarm_control_panel", "timer"} or state.entity_id in self.settings["offline_entities"] or state.entity_id in self.settings["process_entities"] or state.entity_id in self.settings["warning_entities"]:
                    current.update(self.evaluate(state, now))
            # Temporarily unavailable entity registry states are not resolved events.
            # Missing states after startup/reload are preserved for 5 minutes.
            if time.monotonic() - self.started_at < 300:
                for k, rec in self.records.items():
                    if k.startswith("manual:"):
                        continue
                    category, _, eid = k.partition(":")
                    if category in self.settings["categories"] and eid and eid not in self.settings["exclude_entities"] and self.hass.states.get(eid) is None:
                        current.setdefault(k, None)
            for k, e in self.manual.items():
                current[k] = Event(**e)
        changed = False
        for k in set(current) | set(self.records):
            event = current.get(k)
            preserve = k in current and event is None
            changed |= await self.reconcile(k, event, preserve=preserve)
        if changed:
            await self.save()

    async def manual_send(self, event):
        async with self.lock:
            self.manual[event.key] = asdict(event)
            await self.reconcile(event.key, event)
            await self.save()

    async def manual_clear(self, event_id):
        k = "manual:" + event_id
        async with self.lock:
            self.manual.pop(k, None)
            await self.reconcile(k, None)
            await self.save()

    async def clear_all(self):
        async with self.lock:
            self.manual.clear()
            for k in list(self.records):
                await self.reconcile(k, None)
            await self.save()
