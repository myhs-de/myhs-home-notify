"""Authenticated Adaptive Notification display bridge. PINs never travel in HA service events."""
from datetime import datetime, timezone
import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_READ, POLICY_CONTROL
from homeassistant.components import websocket_api
from homeassistant.core import callback

from .const import DOMAIN
from .displays import HUB, DisplayHub
from .display_security import PinGate, check_pin, ID_RE
from .rules import CRITICAL

ID = vol.All(str, vol.Length(min=1,max=100), vol.Match(ID_RE))
EVENT = vol.All(str, vol.Length(max=250))
BASE = {vol.Required("browser_id"):ID, vol.Optional("profile",default=""):str,
        vol.Optional("event_id",default=""):EVENT, vol.Optional("incident",default=""):str}

def profile_for(hass, connection, msg):
    profile = hass.data.get(DOMAIN,{}).get(msg["profile"])
    if profile is None:
        return None
    if connection.user.is_admin or profile in hass.data[HUB].routes(msg["browser_id"]):
        return profile
    # iPad push may be opened before the foreground bridge is registered; allow
    # the actual HA user linked to this profile's person, not unrelated users.
    person = hass.states.get(profile.person)
    return profile if person and person.attributes.get("user_id") == connection.user.id else None

def entity_permission(user, key, policy):
    entity = key.partition(":")[2]
    # Non-entity manual events belong to the explicitly selected profile/browser.
    if not entity.startswith(("alarm_control_panel.","binary_sensor.","sensor.","cover.","lock.","media_player.","switch.","light.")):
        return True
    return user.permissions.check_entity(entity,policy)

@callback
@websocket_api.websocket_command({vol.Required("type"):"home_notify/display_subscribe",vol.Required("browser_id"):ID})
def subscribe(hass,connection,msg):
    hub = hass.data[HUB]
    browser = msg["browser_id"]
    if not hub.routes(browser):
        connection.send_error(msg["id"],"not_configured","Dieses Display ist noch nicht zugeordnet.")
        return
    connection.send_result(msg["id"])
    @callback
    def forward(data):
        # Re-evaluate authorization after a configuration change; emit no message text.
        if hub.routes(browser):
            connection.send_message(websocket_api.event_message(msg["id"],data))
    connection.subscriptions[msg["id"]] = hub.subscribe(browser,forward)

@callback
@websocket_api.websocket_command({vol.Required("type"):"home_notify/display_status",**BASE})
def status(hass,connection,msg):
    hub = hass.data[HUB]
    payload = hub.current.get(msg["browser_id"],{})
    if not msg["profile"]:
        msg = {**msg,"profile":payload.get("profile",""),"event_id":payload.get("event_id",""),"incident":payload.get("incident","")}
    profile = profile_for(hass,connection,msg)
    if not profile:
        connection.send_result(msg["id"],{"status":"idle"})
        return
    key = msg["event_id"]
    record = profile.records.get(key)
    if not key:
        connection.send_result(msg["id"],{"status":"idle","player":payload.get("player","")})
        return
    if not record or record.get("incident") != msg["incident"] or record.get("condition_cleared"):
        connection.send_result(msg["id"],{"status":"resolved"})
        return
    if not entity_permission(connection.user,key,POLICY_READ):
        connection.send_error(msg["id"],"unauthorized","Keine Berechtigung.")
        return
    event = record["event"]
    can_ack = (event["category"] == "alarm" and event.get("image") != "smoke"
               and bool(profile.settings.get("display_pin_hash")) and not record.get("ack")
               and entity_permission(connection.user,key,POLICY_CONTROL))
    connection.send_result(msg["id"],{"status":"acknowledged" if record.get("ack") else "active",
        "title":event["title"],"message":event["message"],"category":event["category"],
        "can_ack":can_ack,"profile":profile.entry.entry_id,"event_id":key,"incident":record["incident"]})

@websocket_api.websocket_command({vol.Required("type"):"home_notify/display_ack",**BASE,
                                 vol.Required("pin"):vol.All(str,vol.Length(max=12))})
@websocket_api.async_response
async def acknowledge(hass,connection,msg):
    profile = profile_for(hass,connection,msg)
    key = msg["event_id"]
    if not profile or not entity_permission(connection.user,key,POLICY_CONTROL):
        connection.send_error(msg["id"],"unauthorized","Keine Berechtigung.")
        return
    gate = hass.data[HUB].pin_gates.setdefault(profile.entry.entry_id,PinGate())
    if not gate.take():
        connection.send_error(msg["id"],"rate_limited","Zu viele Versuche. Bitte fünf Minuten warten.")
        return
    saved = profile.settings.get("display_pin_hash","")
    ok = await hass.async_add_executor_job(check_pin,msg["pin"],saved)
    if not ok:
        connection.send_error(msg["id"],"invalid_pin","Code nicht korrekt.")
        return
    # The hash check takes time. Revalidate profile and incident inside the record lock.
    async with profile.lock:
        current = hass.data.get(DOMAIN,{}).get(profile.entry.entry_id)
        rec = profile.records.get(key)
        if (current is not profile or profile.settings.get("display_pin_hash") != saved
                or not rec or rec.get("incident") != msg["incident"] or rec.get("condition_cleared")
                or rec["event"]["category"] != "alarm" or rec["event"].get("image") == "smoke"):
            connection.send_error(msg["id"],"expired","Alarm ist nicht mehr aktuell.")
            return
        rec["ack"] = True
        rec["ack_at"] = datetime.now(timezone.utc).isoformat()
        await profile.acknowledged_stages()
        profile.log("Quittiert am Display",rec["event"],"display")
        await profile.save()
    gate.reset()
    if profile.settings["ack_shared"]:
        for other in hass.data.get(DOMAIN,{}).values():
            if other is not profile:
                other_record = other.records.get(key)
                if other_record and other_record.get("incident"):
                    hass.async_create_task(other.acknowledge(key,other_record["incident"]))
    connection.send_result(msg["id"],{"acknowledged":True})

def register(hass):
    hass.data[HUB] = DisplayHub(hass)
    for command in (subscribe,status,acknowledge):
        websocket_api.async_register_command(hass,command)
