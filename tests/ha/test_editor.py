"""Overview, picture, repair of renamed entities, backup and restore."""
import json

import pytest

from custom_components.home_notify import editor
from custom_components.home_notify.const import DEFAULTS
from custom_components.home_notify.topics import TOPICS
from test_integration import A, H, _e, k  # noqa: F401

OLD, NEW = "alarm_control_panel.alarm_alt", "alarm_control_panel.alarmanlage"


@pytest.fixture
async def ask(k, hass, hass_ws_client):
    client = []

    async def run(kind, **data):
        if not client:
            client.append(await hass_ws_client(hass))
        await client[0].send_json_auto_id({"type": f"home_notify/{kind}", "entry": k.e.entry_id, **data})
        return await client[0].receive_json()
    return run


async def test_renamed_alarm_panel_is_found_and_repaired(k, hass, ask):
    hass.states.async_set(NEW, "disarmed", {"friendly_name": "Alarmanlage"})
    hass.states.async_set("alarm_control_panel.video", "disarmed", {"friendly_name": "Video"})
    await k.setup(only_selected=True, selected_entities=[OLD, "light.da"], mode_entity=OLD, signal_lights=["light.da"])
    hass.states.async_set("light.da", "off", {"friendly_name": "Da"})
    await k.go(seconds=62)
    found = (await ask("overview"))["result"]
    assert not found["panels"]
    [gone] = found["missing"]
    assert gone["entity"] == OLD and gone["choices"][0]["value"] == NEW
    assert {(s["name"], s["page"]) for s in gone["settings"]} == {("selected_entities", "selection"), ("mode_entity", "home")}
    assert (await ask("replace", old=OLD, new="light.da"))["error"]["message"] == "Diese Entität passt hier nicht."
    assert (await ask("replace", old=OLD, new=NEW))["result"] == {"changed": 1}
    await hass.async_block_till_done()
    assert k.e.options["mode_entity"] == NEW and sorted(k.e.options["selected_entities"]) == [NEW, "light.da"]
    await k.go(seconds=62)
    found = (await ask("overview"))["result"]
    assert found["panels"] == [{"name": "Alarmanlage", "state": "disarmed"}] and not found["missing"]
    k.new()
    k.set(NEW, "triggered")
    await k.go(seconds=31)
    assert any("Alarm" in text for _, text in k.msgs())
    assert (await ask("overview"))["result"]["active"][0]["danger"]


async def test_removing_keeps_the_phone(k, hass, ask):
    await k.setup(signal_lights=["light.weg"])
    await k.go(seconds=62)
    assert (await ask("replace", old="light.weg", new=""))["result"] == {"changed": 1}
    await hass.async_block_till_done()
    assert k.e.options["signal_lights"] == []
    assert not (await ask("replace", old=A, new=""))["success"] and k.e.options["actions"] == [A]


async def test_picture_follows_the_rules(k, hass, ask):
    hass.states.async_set("light.a", "off", {"friendly_name": "Lampe"})
    hass.states.async_set("binary_sensor.f", "off", {"device_class": "window", "friendly_name": "Fenster"})
    await k.setup(signal_lights=["light.a"], quiet_enabled=True, quiet_start="00:00:00", quiet_end="23:59:00", light_categories=["alarm", "doors"])
    await k.go(seconds=62)
    for topic in TOPICS:
        assert (await ask("flow", topic=topic))["success"], topic
    doors = (await ask("flow", topic="doors"))["result"]
    assert [(o["name"], o["state"]) for o in doors["outputs"]] == [("Handy", "stop"), ("Ansage", "off"), ("Licht", "stop")]
    assert doors["outputs"][0]["text"] == "Ruhezeit" and not doors["steps"][1]["ok"]
    alarm = (await ask("flow", topic="alarm"))["result"]
    assert [o["state"] for o in alarm["outputs"]] == ["yes", "stop", "yes"] and len(alarm["stages"]) == 5
    assert (await ask("flow", topic="windows"))["result"]["watched"] == ["Fenster"]


async def test_backup_and_restore(k, hass, ask):
    hass.states.async_set("light.a", "off")
    await k.setup(signal_lights=["light.a"], window_minutes=20, display_pin_hash="geheim", alarm_audio_file="media-source://x")
    text = (await ask("export"))["result"]
    assert text["window_minutes"] == 20 and text["actions"] == [A] and "display_pin_hash" not in text and "alarm_audio_file" not in text and "person" not in text
    json.dumps(text)
    for wrong in ({"window_minutes": 999}, {"window_minutes": "x"}, {"gibtsnicht": 1}, {"actions": []},
                  {"signal_lights": ["switch.a"]}, {"categories": ["x"]}, {"image_water": "falsch"}, {"display_alarm_path": "https://x"}, {"quiet_start": ""}):
        assert not (await ask("import", config=wrong))["success"], wrong
    assert (await ask("import", config={**text, "window_minutes": 25, "announce_presence": True}))["success"]
    await hass.async_block_till_done()
    options = k.e.options
    answer = await ask("import", config={**text, "window_minutes": 25, "actions": [A, "notify.mobile_app_altes_ipad"], "display_ios_actions": ["notify.mobile_app_altes_ipad"]})
    assert answer["result"] == {"lost": ["altes ipad"]}
    await hass.async_block_till_done()
    options = k.e.options
    assert options["display_ios_actions"] == [] and options["actions"] == [A]
    assert options["window_minutes"] == 25 and options["signal_lights"] == ["light.a"] and options["display_pin_hash"] == "geheim" and options["alarm_audio_file"] == "media-source://x"
    assert options["actions"] == [A] and options["signal_lights"] == ["light.a"]


def test_every_default_survives_a_restore(hass):
    hass.services.async_register("notify", "mobile_app_test", lambda call: None)
    values = {k: v for k, v in DEFAULTS.items() if k not in editor.SECRET and k not in editor.FILES}
    assert editor.imported(hass, {"actions": [A]}, values)["window_minutes"] == DEFAULTS["window_minutes"]


async def test_only_administrators(k, hass, hass_ws_client, hass_read_only_access_token):
    await k.setup()
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": "home_notify/export", "entry": k.e.entry_id})
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
