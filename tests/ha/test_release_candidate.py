"""Regression tests for the installation and the new native media/test flows."""
from unittest.mock import AsyncMock, patch
import wave

from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k, open_section  # noqa: F401


async def test_media_library_selection_and_direct_audio_test(k, hass, tmp_path):
    """Select a finite but long sound without upload or a new Python dependency."""
    with wave.open(str(tmp_path / "alarm lang.wav"), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(1)
        stream.setframerate(1000)
        stream.writeframes(b"\x80" * 421000)
    hass.config.media_dirs["local"] = str(tmp_path)
    played = async_mock_service(hass, "media_player", "play_media")
    siren = async_mock_service(hass, "siren", "turn_on")
    hass.states.async_set("media_player.kueche", "idle")
    hass.states.async_set("siren.test", "off")
    await k.setup(alarm_trigger_entity="siren.test", speakers=["media_player.kueche"], tts_entity="")
    k.new()
    result = await open_section(k, hass, "notification_audio")
    identifier = "media-source://media_source/local/alarm lang.wav"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        "alarm_audio_enabled": True, "alarm_audio_media": {"media_content_id": identifier, "media_content_type": "audio/wav"}
    })
    assert result["type"] == "create_entry", result
    assert k.e.options["alarm_audio_file"] == identifier
    assert k.e.options["alarm_audio_seconds"] == 421
    await hass.async_block_till_done()
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await hass.services.async_call("home_notify", "test", {"person": "person.max", "kind": "sound_alarm"}, blocking=True)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert [c.data["media_content_id"] for c in played] == [identifier]
    assert [c.data["extra"]["volume"] for c in played] == [60]
    assert not siren
    assert not k.new()


async def test_display_bridge_and_pin(k, hass, hass_ws_client):
    from custom_components.home_notify.display_security import hash_pin
    browser = "hn-release-test"
    await k.setup(display_enabled=True, display_browser_ids=browser,
                  display_categories=["alarm"], display_pin_hash=hash_pin("123456"))
    k.new()
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "home_notify/display_subscribe", "browser_id": browser})
    assert (await client.receive_json())["success"]
    assert (await client.receive_json())["event"]["action"] == "settings"
    await hass.services.async_call("home_notify", "wake_display",
        {"person": "person.max", "room": "Standard", "path": "#audio"}, blocking=True)
    opened = await client.receive_json()
    assert opened["event"]["path"] == "#audio"
    await hass.services.async_call("home_notify", "send",
        {"person": "person.max", "event_id": "release_test_alarm", "category": "alarm",
         "title": "[TEST] Alarm", "message": "Test"}, blocking=True)
    await hass.async_block_till_done()
    for _ in range(3):
        event = (await client.receive_json()).get("event", {})
        if event.get("action") == "open":
            break
    assert event["path"] == "#alarm"
    body = {"browser_id": browser, "profile": event["profile"], "event_id": event["event_id"], "incident": event["incident"]}
    await client.send_json({"id": 2, "type": "home_notify/display_status", **body})
    result = await client.receive_json()
    assert result["result"]["can_ack"]
    await client.send_json({"id": 3, "type": "home_notify/display_ack", "pin": "654321", **body})
    assert (await client.receive_json())["success"] is False
    await client.send_json({"id": 4, "type": "home_notify/display_ack", "pin": "123456", **body})
    for _ in range(4):
        result = await client.receive_json()
        if result.get("id") == 4:
            break
    assert result["success"] and result["result"]["acknowledged"]
    assert hass.data["home_notify"][k.e.entry_id].records[event["event_id"]]["ack"]


async def test_telephone_ringing_and_history(k, hass):
    hass.states.async_set("sensor.call_monitor", "idle")
    hass.states.async_set("media_player.phone_test", "idle")
    played = async_mock_service(hass, "media_player", "play_media")
    await k.setup(call_monitor="sensor.call_monitor", call_speakers=["media_player.phone_test"],
                  call_start="00:00:00", call_end="00:00:00", tts_entity="tts.stimme",
                  speak_categories=["calls"])
    k.new()
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        hass.states.async_set("sensor.call_monitor", "ringing", {"from_name": "Testkontakt"})
        await hass.async_block_till_done(wait_background_tasks=True)
        assert any("Testkontakt" in m for _, m in k.msgs())
        assert played, "call announcement not submitted"
        hass.states.async_set("sensor.call_monitor", "idle")
        await hass.async_block_till_done(wait_background_tasks=True)
    history = hass.data["home_notify"][k.e.entry_id].call_history
    assert len(history) == 1 and history[0]["status"] == "Verpasst"
