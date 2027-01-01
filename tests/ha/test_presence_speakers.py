from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.home_notify.config_flow import settings_schema
from test_integration import _e, k
from types import SimpleNamespace

from custom_components.home_notify.signals import Signals


def house(selected, empty, setting=True):
    """Speakers named after their room; empty = minutes per room, None without a sensor."""
    profile = SimpleNamespace(
        settings={"speakers": selected, "announce_presence": setting},
        hass=SimpleNamespace(states=SimpleNamespace(get=lambda e: SimpleNamespace(entity_id=e, state="idle"))),
        info=lambda e: SimpleNamespace(area_id=e.entity_id.split(".")[1]),
        empty_minutes=lambda area, now: empty.get(area))
    profile.reachable_speakers = lambda targets: list(targets)
    profile.guest_targets = lambda targets: list(targets)
    profile.greeting_speakers = lambda category: []
    profile.configured_speakers = lambda category: selected
    profile.room_occupied = lambda area, now: Signals.room_occupied(profile, area, now)
    return lambda category, room=None: (Signals.announce_route(profile, category)[0] if room is None
                                        else Signals.announce_route(profile, category, room))


def test_only_where_somebody_is():
    both = ["media_player.bad", "media_player.buero"]
    speakers = house(both, {"bad": 0, "buero": 20, "kueche": 0})
    assert speakers("windows") == ["media_player.bad"]  # the kitchen speaker is not selected
    assert speakers("water") == both and speakers("alarm") == both
    assert house(both, {"bad": 20, "buero": None})("windows") == both
    assert house(both, {"bad": 0}, setting=False)("finished") == both


BOTH = ["media_player.bad", "media_player.wohnen"]


def test_modes_and_old_switch():
    nobody = {"bad": 20, "wohnen": None}
    for setting, expected in (("all", BOTH), (False, BOTH), ("prefer", BOTH), (True, BOTH), ("strict", [])):
        assert house(BOTH, nobody, setting)("finished") == expected, setting
    for danger in ("water", "alarm", "firealarm", "doorbell", "wake_alarm"):
        assert house(BOTH, nobody, "strict")(danger) == BOTH
    assert house(BOTH, {"bad": 0}, "strict")("finished") == ["media_player.bad"]


def test_not_in_the_room_it_is_about():
    for mode in ("prefer", "strict"):
        assert house(BOTH, {"wohnen": 0}, mode)("windows", "bad") == (["media_player.wohnen"], False)
        assert house(BOTH, {"bad": 0, "wohnen": 0}, mode)("windows", "bad") == (["media_player.wohnen"], False)
        assert house(BOTH, {"bad": 0, "wohnen": 9}, mode)("windows", "bad") == ([], True)
        # also when the room has no speaker of its own
        assert house(["media_player.wohnen"], {"bad": 0, "wohnen": 9}, mode)("windows", "bad") == ([], True)
    assert house(BOTH, {"bad": 9, "wohnen": 9}, "prefer")("windows", "bad") == (["media_player.wohnen"], False)
    assert house(BOTH, {"bad": 9, "wohnen": 9}, "strict")("windows", "bad") == ([], False)


def test_window_upstairs_is_announced_downstairs():
    everywhere = ["media_player.og_bad", "media_player.og_flur", "media_player.eg_kueche", "media_player.eg_wohnen"]
    empty = {"og_bad": 30, "og_flur": 30, "eg_kueche": 30, "eg_wohnen": 0}
    for mode in ("prefer", "strict"):
        assert house(everywhere, empty, mode)("windows", "og_bad") == (["media_player.eg_wohnen"], False)


@pytest.mark.parametrize("closed", [False, True])
async def test_announced_after_leaving_the_room(k, hass, closed):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-07-10 10:00:00+00:00")
    bath = ar.async_get(hass).async_create("Bad").id
    living = ar.async_get(hass).async_create("Wohnzimmer").id
    for name, area in (("bad", bath), ("wohnen", living)):
        k.ent("media_player." + name, "idle", "Box " + name, None, area)
        k.ent("binary_sensor.praesenz_" + name, "off", "Präsenz " + name, "occupancy", area)
    k.ent("binary_sensor.fenster", "off", "Fenster", "window", bath)
    hass.states.async_set("weather.w", "rainy", {"temperature": 18, "temperature_unit": "°C"})
    played = async_mock_service(hass, "media_player", "play_media")

    def spoken():
        return [c.data["entity_id"] for c in played if c.data["media_content_id"].startswith("media-source://")]

    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await k.setup(speakers=BOTH, tts_entity="tts.stimme", announce_presence="strict",
                      speak_categories=["windows"], weather_entity="weather.w", rain_delay_minutes=1)
        await k.go(minutes=5)  # a room counts as occupied for 3 minutes after the last detection
        k.set("binary_sensor.praesenz_bad", "on")
        k.set("binary_sensor.fenster", "on")
        await k.go(minutes=6)
        assert k.msgs() and spoken() == []  # the phone knows, the bathroom stays quiet
        if closed:
            k.set("binary_sensor.fenster", "off")
            await k.go(minutes=1)
        # survives a restart of the integration
        assert await hass.config_entries.async_reload(k.e.entry_id)
        k.set("binary_sensor.praesenz_bad", "off")
        k.set("binary_sensor.praesenz_wohnen", "on")
        await k.go(minutes=6)
        assert spoken() == ([] if closed else ["media_player.wohnen"])  # once, not repeatedly


async def test_old_switch_is_shown_as_selection(k, hass):
    for old, new in ((True, "prefer"), (False, "all")):
        schema = settings_schema(["announce_presence"], [], {"announce_presence": old})
        assert schema({}) == {"announce_presence": new}
