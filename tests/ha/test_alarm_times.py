"""Each alarm can be limited to a period; only the speakers stay quiet outside it."""
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.home_notify.custom_audio import AUDIO_CATEGORIES
from test_integration import _e, k, open_section  # noqa: F401

BOX = "media_player.box"


@pytest.mark.parametrize(("start", "end", "heard"), [
    ("00:00:00", "00:00:00", True), ("08:00:00", "21:00:00", False),
    ("22:00:00", "06:00:00", True), ("23:30:00", "06:00:00", False)])
async def test_period_of_a_detected_alarm(k, hass, start, end, heard):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-07-10 21:00:00+00:00")  # 23:00 local
    played = async_mock_service(hass, "media_player", "play_media")
    lamps = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    hass.states.async_set(BOX, "idle", {})
    hass.states.async_set("light.signal", "off", {})
    k.ent("binary_sensor.melder", "off", "Melder", "smoke")
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await k.setup(speakers=[BOX], tts_entity="tts.stimme", signal_lights=["light.signal"],
                      firealarm_audio_start=start, firealarm_audio_end=end,
                      gas_audio_start="08:00:00", gas_audio_end="09:00:00")  # another alarm does not matter
        await k.go(seconds=62)
        k.new()
        played.clear()
        k.set("binary_sensor.melder", "on")
        await k.go(seconds=62)
    assert k.msgs() and lamps
    assert bool(played) == heard


@pytest.mark.parametrize("text", [False, True])
async def test_announce_action_follows_the_alarm(k, hass, text):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-07-10 10:00:00+00:00")
    played = async_mock_service(hass, "media_player", "play_media")
    hass.states.async_set(BOX, "idle", {})
    data = {"person": "person.max", "speakers": [BOX], "respect_quiet": False, "alarm": "firealarm",
            **({"message": "Feuer"} if text else {"audio": "media-source://media_source/local/feuer.mp3"})}
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await k.setup(tts_entity="tts.stimme", firealarm_audio_volume=66, firealarm_audio_start="08:00:00",
                      firealarm_audio_end="21:00:00", alarm_audio_enabled=True, alarm_audio_file="falsch.mp3")
        profile = hass.data["home_notify"][k.e.entry_id]
        async with profile.speak_lock:  # an ordinary announcement is running: a danger does not wait
            await hass.services.async_call("home_notify", "announce", data, blocking=True)
        assert [c.data["extra"]["volume"] for c in played] == [66]
        assert ("message=Feuer" if text else "feuer.mp3") in played[0].data["media_content_id"]
        played.clear()
        k.f.move_to("2026-07-10 20:00:00+00:00")
        await hass.services.async_call("home_notify", "announce", data, blocking=True)
        assert not played


async def test_time_page(k, hass):
    await k.setup()
    form = await open_section(k, hass, "alarm_times")
    shown = form["data_schema"]({})
    assert (shown.pop("silent_alarm"), shown.pop("silent_alarm_lights"), shown.pop("silent_alarm_seconds")) == (True, [], 30)
    assert shown == {f"{c}_audio_{x}": "00:00:00" for c in AUDIO_CATEGORIES for x in ("start", "end")}
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {**shown, "doorbell_audio_start": "08:00:00", "doorbell_audio_end": "20:00:00"})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    settings = hass.data["home_notify"][k.e.entry_id].settings
    assert (settings["doorbell_audio_start"], settings["firealarm_audio_end"]) == ("08:00:00", "00:00:00")


@pytest.mark.parametrize(("night", "options", "expected"), [
    (True, {"silent_alarm_lights": ["light.bett"]}, {"light.bett"}),
    (True, {"signal_lights": ["light.signal"]}, {"light.signal"}),
    (True, {"signal_lights": ["light.signal"], "silent_alarm": False}, set()),
    (False, {"silent_alarm_lights": ["light.bett"]}, set())])
@pytest.mark.parametrize("by_action", [False, True])
async def test_silent_alarm(k, hass, night, options, expected, by_action):
    """Lamps replace the sound, even if light is not chosen for this kind of message."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-07-10 21:00:00+00:00" if night else "2026-07-10 10:00:00+00:00")
    played = async_mock_service(hass, "media_player", "play_media")
    on = async_mock_service(hass, "light", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")
    hass.states.async_set(BOX, "idle", {})
    for lamp in ("light.signal", "light.bett"):
        hass.states.async_set(lamp, "off", {})
    k.ent("binary_sensor.melder", "off", "Melder", "smoke")
    waited = AsyncMock()
    with patch("custom_components.home_notify.signals.pause", waited):
        await k.setup(speakers=[BOX], tts_entity="tts.stimme", light_categories=[],
                      firealarm_audio_start="08:00:00", firealarm_audio_end="21:00:00", **options)
        await k.go(seconds=62)
        for calls in (played, on, off):
            calls.clear()
        data = {"person": "person.max", "speakers": [BOX], "respect_quiet": False, "message": "Feuer", "alarm": "firealarm"}
        if by_action:
            await hass.services.async_call("home_notify", "announce", data, blocking=True)
            await hass.async_block_till_done(wait_background_tasks=True)
        else:
            k.set("binary_sensor.melder", "on")
            await k.go(seconds=31)
        lit = {e for c in on for e in c.data["entity_id"]}
        assert lit == expected and bool(played) == (not night)
        if expected:
            assert on[0].data["rgb_color"] == [255, 0, 0] and 30 in [c.args[0] for c in waited.call_args_list]
            assert off  # back to the previous state
        if by_action:  # an all-clear message does not flash
            on.clear()
            await hass.services.async_call("home_notify", "announce", {**data, "silent_light": False}, blocking=True)
            await hass.async_block_till_done(wait_background_tasks=True)
            assert not on
