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
    assert not siren
    assert not k.new()
