"""An unavailable speaker is replaced by another one in the same room."""
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import async_mock_service

from test_integration import _e, k  # noqa: F401

DESK, BAR, BATH, GROUP = ("media_player." + x for x in ("schreibtisch", "heimkino", "bad", "alle"))
ANNOUNCE = 512 | 1048576


def house(k, hass, desk="unavailable", bar="idle", **bar_attributes):
    office = ar.async_get(hass).async_create("Büro").id
    bath = ar.async_get(hass).async_create("Bad").id
    k.ent(DESK, desk, "Schreibtisch", "speaker", office, plat="sonos", supported_features=ANNOUNCE)
    k.ent(BAR, bar, "Heimkino", "speaker", office, plat="sonos", **{"supported_features": ANNOUNCE, **bar_attributes})
    k.ent("media_player.a_andere", "idle", "Andere", "speaker", office, plat="cast", supported_features=ANNOUNCE)
    k.ent("media_player.a_tv", "on", "Fernseher", "tv", office, supported_features=ANNOUNCE)
    k.ent("media_player.a_box", "idle", "Box ohne Ansage", "speaker", office, supported_features=512)
    k.ent(BATH, "idle", "Bad", "speaker", bath, plat="sonos", supported_features=ANNOUNCE)
    hass.states.async_set(GROUP, "idle", {"entity_id": [DESK, BATH], "supported_features": ANNOUNCE})


@pytest.mark.parametrize(("selected", "expected", "setup"), [
    ([DESK], [BAR], {}),  # same brand first, no television, nothing without announce
    ([DESK], [DESK], {"desk": "idle"}),
    ([DESK], ["media_player.a_andere"], {"bar": "unavailable"}),
    ([DESK, BAR], [BAR], {}),  # the room is already reached
    ([DESK, BATH], [BATH, BAR], {}),
    ([GROUP], [GROUP, BAR], {}),  # a group stays available although one member is missing
    ([GROUP], [GROUP], {"desk": "idle"})])
@pytest.mark.parametrize("by_action", [False, True])
async def test_substitute(k, hass, selected, expected, setup, by_action):
    house(k, hass, **setup)
    played = async_mock_service(hass, "media_player", "play_media")
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await k.setup(speakers=[] if by_action else selected, tts_entity="tts.stimme", gong=False, announce_presence="all")
        profile = hass.data["home_notify"][k.e.entry_id]
        if by_action:
            await hass.services.async_call("home_notify", "announce", {
                "person": "person.max", "speakers": selected, "message": "Hallo", "respect_quiet": False}, blocking=True)
            ids = played[0].data["entity_id"]
            assert ([ids] if isinstance(ids, str) else ids) == expected
        else:
            assert profile.speakers_for("finished") == profile.speakers_for("alarm") == expected


async def test_switched_off_and_without_substitute(k, hass):
    house(k, hass)
    await k.setup(speakers=[DESK], tts_entity="tts.stimme", speaker_fallback=False)
    profile = hass.data["home_notify"][k.e.entry_id]
    assert profile.speakers_for("finished") == []
    profile.settings["speaker_fallback"] = True
    assert profile.speakers_for("finished") == [BAR]
    k.set(BAR, "unavailable")
    k.set("media_player.a_andere", "unavailable")
    assert profile.speakers_for("finished") == []
