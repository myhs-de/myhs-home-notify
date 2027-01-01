"""Every alarm has its own minimum volume; louder music raises it."""
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.home_notify.custom_audio import AUDIO_CATEGORIES, with_gas_defaults
from test_integration import _e, k, open_section  # noqa: F401

QUIET, LOUD, PAUSED = "media_player.leise", "media_player.laut", "media_player.pause"


@pytest.mark.parametrize(("device_class", "volume"), [
    ("smoke", 41), ("gas", 42), ("carbon_monoxide", 43), ("moisture", 44)])
async def test_each_danger_has_its_own_volume(k, hass, device_class, volume):
    played = async_mock_service(hass, "media_player", "play_media")
    hass.states.async_set(QUIET, "playing", {"volume_level": 0.2})
    hass.states.async_set(LOUD, "playing", {"volume_level": 0.8})
    hass.states.async_set(PAUSED, "paused", {"volume_level": 0.9})  # no music, so its level does not count
    k.ent("binary_sensor.melder", "off", "Melder", device_class)
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await k.setup(speakers=[QUIET, LOUD, PAUSED], tts_entity="tts.stimme", water_seconds=0, gong=False,
                      firealarm_audio_volume=41, gas_audio_volume=42, co_audio_volume=43, water_audio_volume=44)
        await k.go(seconds=62)
        played.clear()
        k.set("binary_sensor.melder", "on")
        await k.go(seconds=62)
    volumes = {}
    for call in played:
        ids = call.data["entity_id"]
        for entity_id in [ids] if isinstance(ids, str) else ids:
            volumes[entity_id] = call.data["extra"]["volume"]
    assert volumes == {QUIET: volume, LOUD: 80, PAUSED: volume}


async def test_volume_page(k, hass):
    await k.setup(firealarm_audio_volume=55)
    form = await open_section(k, hass, "alarm_volumes")
    shown = form["data_schema"]({})
    assert set(shown) == {c + "_audio_volume" for c in AUDIO_CATEGORIES}
    assert shown["gas_audio_volume"] == shown["co_audio_volume"] == 55  # shared with fire up to 0.27
    result = await hass.config_entries.options.async_configure(form["flow_id"], {**shown, "gas_audio_volume": 90})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    settings = hass.data["home_notify"][k.e.entry_id].settings
    assert (settings["firealarm_audio_volume"], settings["gas_audio_volume"], settings["co_audio_volume"]) == (55, 90, 55)


def test_gas_keeps_the_former_fire_sound():
    old = {"firealarm_audio_enabled": True, "firealarm_audio_file": "a.wav", "firealarm_speakers": ["media_player.x"]}
    new = with_gas_defaults(old)
    assert new["gas_audio_file"] == new["co_audio_file"] == "a.wav" and new["gas_speakers"] == ["media_player.x"]
    assert with_gas_defaults({**old, "gas_audio_volume": 70, "co_audio_volume": 70}).get("gas_audio_file") is None
