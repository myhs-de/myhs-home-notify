"""Two people with the same announcement: every room hears it once, every phone gets it."""
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from test_integration import _e, k  # noqa: F401

LEFT, RIGHT, BATH, GROUP = ("media_player." + x for x in ("wohnen_links", "wohnen_rechts", "bad", "alle"))


async def both(k, hass, first, second, **options):
    living = ar.async_get(hass).async_create("Wohnzimmer").id
    bath = ar.async_get(hass).async_create("Bad").id
    for entity_id, area in ((LEFT, living), (RIGHT, living), (BATH, bath)):
        k.ent(entity_id, "idle", entity_id, "speaker", area)
    hass.states.async_set(GROUP, "idle", {"entity_id": [LEFT, BATH]})
    hass.states.async_set("light.signal", "off", {})
    k.ent("binary_sensor.melder", "off", "Melder", "smoke")
    common = {"tts_entity": "tts.stimme", "gong": False, "announce_presence": "all", "repeat_minutes": 5,
              "signal_lights": ["light.signal"], **options}
    await k.setup(speakers=first, **common)
    other = async_mock_service(hass, "notify", "mobile_app_zwei")
    hass.states.async_set("person.zwei", "home", {"device_trackers": ["device_tracker.y"]})
    entry = MockConfigEntry(domain="home_notify", title="Zwei", unique_id="person.zwei", data={
        "person": "person.zwei", "actions": ["notify.mobile_app_zwei"], "live_enabled": False, "speakers": second, **common})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return other


def heard(played):
    return sorted(e for c in played for e in ([c.data["entity_id"]] if isinstance(c.data["entity_id"], str) else c.data["entity_id"]))


@pytest.mark.parametrize(("first", "second", "expected"), [
    ([LEFT], [LEFT], [[LEFT]]),
    ([LEFT], [RIGHT], [[LEFT], [RIGHT]]),  # same room, other speaker: one of them
    ([LEFT], [BATH], [[BATH, LEFT]]),  # different rooms: both
    ([LEFT], [LEFT, BATH], [[BATH, LEFT]]),
    ([GROUP], [RIGHT], [[GROUP], [BATH, RIGHT]]),  # the group is split if the other one was faster
    ([GROUP], [GROUP], [[GROUP]])])
async def test_each_room_once(k, hass, first, second, expected):
    played = async_mock_service(hass, "media_player", "play_media")
    on = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        other = await both(k, hass, first, second)
        await k.go(seconds=62)
        for calls in (played, on, other):
            calls.clear()
        k.new()
        k.set("binary_sensor.melder", "on")
        await k.go(seconds=62)
        assert heard(played) in expected
        assert len(on) == 7  # the lamp flashes once
        assert k.msgs() and other  # both phones
        played.clear()
        await k.go(minutes=5)  # a repeated alarm is heard once again
        assert heard(played) in expected


async def test_sent_to_everybody_and_free_announcements(k, hass):
    played = async_mock_service(hass, "media_player", "play_media")
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await both(k, hass, [LEFT], [RIGHT], speak_categories=["manual"], signal_lights=[])
        send = {"all_profiles": True, "event_id": "essen", "title": "Essen", "message": "Fertig", "category": "manual"}
        await hass.services.async_call("home_notify", "send", send, blocking=True)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert len(played) == 1
        played.clear()
        say = lambda person, text: hass.services.async_call("home_notify", "announce", {  # noqa: E731
            "person": person, "message": text, "speakers": [LEFT], "respect_quiet": False}, blocking=True)
        await say("person.max", "Hallo")
        await say("person.zwei", "Hallo")
        assert len(played) == 1
        await say("person.zwei", "Etwas anderes")
        await say("person.max", "Hallo")  # deliberately repeated by the same person
        assert len(played) == 3


async def test_other_profile_takes_over_when_playing_fails(k, hass):
    await both(k, hass, [LEFT], [LEFT])
    one, two = hass.data["home_notify"].values()
    event = one.sample("finished")
    event = type(event)("finished:x", "finished", "Bad → Waschmaschine", "Fertig")
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        one.play, two.play = AsyncMock(return_value=False), AsyncMock(return_value=True)
        assert not await one.announce(event)
        assert await two.announce(event)
        one.play.return_value = True
        assert not await one.announce(event)
