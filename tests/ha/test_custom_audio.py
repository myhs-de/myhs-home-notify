from contextlib import contextmanager
from unittest.mock import AsyncMock, patch
import wave

from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k, open_section  # noqa: F401


async def test_custom_upload_and_siren(k, hass, tmp_path):
    played = async_mock_service(hass, "media_player", "play_media")
    siren = async_mock_service(hass, "siren", "turn_on")
    hass.states.async_set("media_player.kueche", "idle")
    hass.states.async_set("siren.feueralarm_zentral", "off")
    k.ent("binary_sensor.rauch", "off", "Rauchmelder", "smoke")
    k.ent("binary_sensor.klingel", "off", "Klingel", "door")
    await k.setup(speakers=["media_player.kueche"], doorbell_entity="binary_sensor.klingel", tts_entity="")
    k.new()
    wavefile = tmp_path / "ding.wav"
    with wave.open(str(wavefile), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        w.writeframes(b"\0\0" * 8000)

    @contextmanager
    def uploaded(hass, token):
        yield wavefile

    r = await open_section(k, hass, "notification_audio")
    with patch("homeassistant.components.file_upload.process_uploaded_file", uploaded), patch(
            "custom_components.home_notify.custom_audio.copyfile", wraps=__import__("shutil").copyfile):
        r = await hass.config_entries.options.async_configure(r["flow_id"], {
            "doorbell_audio_upload": "f57d44c5-e10e-4933-b484-8e4d815ddc9e",
            "alarm_trigger_entity": "siren.feueralarm_zentral"})
    assert r["type"] == "create_entry", r
    await hass.async_block_till_done()
    audio = k.e.options["doorbell_audio_file"]
    assert audio.startswith("media-source://media_source/") and audio.endswith(".wav")
    assert k.e.options["doorbell_audio_enabled"]
    assert "doorbell_audio_upload" not in k.e.options
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        k.set("binary_sensor.klingel", "on")
        await k.go(seconds=62)
        assert [c.data["media_content_id"] for c in played] == [audio]
        played.clear()
        k.set("binary_sensor.rauch", "on")
        await k.go(seconds=31)
        assert [c.data["entity_id"] for c in siren] == ["siren.feueralarm_zentral"]
        assert not played
