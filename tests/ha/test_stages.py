"""A burglar alarm rises in steps, heat counts as fire."""
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service
from test_integration import A, H, _e, k  # noqa: F401

PANEL, INNER, OUTER, LAMP, BOX = "alarm_control_panel.haus", "siren.innen", "siren.aussen", "light.flur", "media_player.flur"


class House:
    def __init__(self, k, hass):
        self.k, self.hass = k, hass

    async def start(self, **options):
        hass = self.hass
        self.played = async_mock_service(hass, "media_player", "play_media")
        self.lit = async_mock_service(hass, "light", "turn_on")
        self.remote = async_mock_service(hass, "notify", "mobile_app_nachbar")
        self.sirens = []

        async def siren(call):
            for entity in [call.data["entity_id"]] if isinstance(call.data["entity_id"], str) else call.data["entity_id"]:
                self.sirens.append((entity, call.service))
                hass.states.async_set(entity, call.service.removeprefix("turn_"))
        for name in ("turn_on", "turn_off"):
            hass.services.async_register("siren", name, siren)
        for entity in (INNER, OUTER):
            hass.states.async_set(entity, "off")
        hass.states.async_set(BOX, "idle", {"volume_level": 0.2})
        hass.states.async_set(LAMP, "off", {"supported_color_modes": ["xy"]})
        hass.states.async_set(PANEL, "armed_away", {"friendly_name": "Alarmanlage"})
        await self.k.setup(**{"speakers": [BOX], "tts_entity": "tts.stimme", "signal_lights": [LAMP], "alarm_trigger_entity": INNER,
                              "alarm_outer_entity": OUTER, "alarm_remote_actions": ["notify.mobile_app_nachbar"], **options})
        await self.k.go(seconds=62)
        self.clear()

    def clear(self):
        self.k.new()
        for calls in (self.played, self.lit, self.remote, self.sirens):
            calls.clear()

    def now(self):
        return bool(self.played), bool(self.lit), [s for s in self.sirens], len(self.remote)

    async def acknowledge(self, message):
        button = next(a for a in message[2]["actions"] if a["title"] == "Quittieren")
        self.hass.bus.async_fire("mobile_app_notification_action", {"action": button["action"]})
        await self.hass.async_block_till_done(wait_background_tasks=True)
        await self.k.go(seconds=1)


@pytest.fixture
def house(k, hass):  # noqa: F811
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        yield House(k, hass)


async def test_steps_one_after_the_other(house, k):  # noqa: F811
    await house.start()
    k.set(PANEL, "triggered")
    await k.go(seconds=1)
    assert len(k.new()) == 1 and house.now() == (False, False, [], 0)
    await k.go(seconds=17)
    assert house.now() == (False, False, [], 0)
    await k.go(seconds=4)
    assert house.now() == (True, False, [], 0)
    await k.go(seconds=20)
    assert house.now() == (True, True, [], 0)
    await k.go(seconds=50)
    assert house.sirens == [(INNER, "turn_on")]
    await k.go(seconds=60)
    assert house.sirens == [(INNER, "turn_on"), (OUTER, "turn_on")] and not house.remote
    await k.go(seconds=150)
    assert len(house.remote) == 1 and "nicht quittiert" in house.remote[0].data["message"]
    await k.go(seconds=40)
    assert house.sirens[-1] == (OUTER, "turn_off")          # three minutes at most
    await k.go(minutes=10)
    assert house.sirens[-1] == (INNER, "turn_off") and len(house.sirens) == 4
    house.clear()
    await k.go(minutes=11)
    assert house.now() == (False, False, [], 0) and len(house.remote) == 0      # only the phone goes on


async def test_acknowledging_early_keeps_the_house_quiet(house, k):  # noqa: F811
    await house.start()
    k.set(PANEL, "triggered")
    await k.go(seconds=1)
    await house.acknowledge(k.new()[0])
    await k.go(minutes=8)
    assert house.now() == (False, False, [], 0)


async def test_acknowledging_late_and_disarming_stop_the_sirens(house, k):  # noqa: F811
    await house.start()
    k.set(PANEL, "triggered")
    await k.go(seconds=1)
    message = k.new()[0]
    await k.go(seconds=160)
    await house.acknowledge(message)
    assert house.sirens[2:] == [(INNER, "turn_off"), (OUTER, "turn_off")]
    k.set(PANEL, "disarmed")
    await k.go(seconds=62)
    house.clear()
    k.set(PANEL, "triggered")                               # a new alarm starts from the beginning
    await k.go(seconds=100)
    assert house.sirens == [(INNER, "turn_on")]
    k.set(PANEL, "disarmed")
    await k.go(seconds=2)
    assert house.sirens[-1] == (INNER, "turn_off")
    house.clear()
    await k.go(minutes=6)
    assert house.now() == (False, False, [], 0)


async def test_restart_goes_on_and_switches_off(house, k, hass):  # noqa: F811
    await house.start()
    k.set(PANEL, "triggered")
    await k.go(seconds=100)
    assert house.sirens == [(INNER, "turn_on")]
    assert await hass.config_entries.async_reload(k.e.entry_id)
    await hass.async_block_till_done()
    await k.go(seconds=90)
    assert house.sirens == [(INNER, "turn_on"), (OUTER, "turn_on")]
    assert await hass.config_entries.async_unload(k.e.entry_id)
    k.set(PANEL, "disarmed")
    assert await hass.config_entries.async_setup(k.e.entry_id)
    await hass.async_block_till_done()
    await k.go(seconds=93)
    assert sorted(house.sirens[2:]) == [(OUTER, "turn_off"), (INNER, "turn_off")]


async def test_a_siren_which_was_on_already_stays(house, k, hass):  # noqa: F811
    await house.start()
    hass.states.async_set(INNER, "on")
    k.set(PANEL, "triggered")
    await k.go(seconds=120)
    k.set(PANEL, "disarmed")
    await k.go(seconds=62)
    assert house.sirens == []


async def test_without_steps_everything_is_loud_at_once(house, k):  # noqa: F811
    await house.start(alarm_stages=False)
    k.set(PANEL, "triggered")
    await k.go(seconds=1)
    assert house.now() == (True, True, [(INNER, "turn_on")], 0)


async def test_heat_is_a_fire_alarm(house, k, hass):  # noqa: F811
    hass.states.async_set("sensor.kueche", "22", {"device_class": "temperature", "friendly_name": "Küche Temperatur", "unit_of_measurement": "°C"})
    hass.states.async_set("sensor.kessel", "70", {"device_class": "temperature", "friendly_name": "Kessel", "unit_of_measurement": "°C"})
    await house.start(heat_entities=["sensor.kueche"])
    k.set("sensor.kueche", "44")
    await k.go(seconds=5)
    k.set("sensor.kueche", "22")                            # a single wrong value is no fire
    await k.go(seconds=62)
    assert k.new() == [] and house.now() == (False, False, [], 0)
    k.set("sensor.kueche", "43")
    await k.go(seconds=6)
    assert k.new() == []
    await k.go(seconds=7)
    messages = k.new()
    assert [m[1] for m in messages] == ["Hitze erkannt • Sofort prüfen!"] and "Temperatur" in messages[0][0]
    assert house.now() == (True, True, [(INNER, "turn_on")], 0)     # no steps
    assert hass.states.get("binary_sensor.home_notify_max_alarm").state == "on"
    k.set("sensor.kueche", "47")
    await k.go(seconds=62)
    k.set("sensor.kueche", "unavailable")
    await k.go(seconds=62)
    assert k.new() == []                                    # neither sent again nor taken back
    k.set("sensor.kueche", "42")
    await k.go(seconds=62)
    assert k.new() == []
    k.set("sensor.kueche", "40")
    await k.go(seconds=62)
    assert k.msgs() == [(None, "clear_notification")]


async def test_heat_in_fahrenheit_and_from_a_detector(house, k, hass):  # noqa: F811
    hass.states.async_set("sensor.f", "100", {"device_class": "temperature", "friendly_name": "F", "unit_of_measurement": "°F"})
    hass.states.async_set("binary_sensor.hitze", "off", {"device_class": "heat", "friendly_name": "Hitzemelder"})
    await house.start(heat_entities=["sensor.f", "binary_sensor.hitze"])
    assert k.new() == []
    k.set("sensor.f", "115")
    k.set("binary_sensor.hitze", "on")
    await k.go(seconds=31)
    assert len(k.new()) == 2


async def test_one_acknowledgement_is_enough_for_the_house(house, k, hass):  # noqa: F811
    await house.start()
    hass.states.async_set("person.zwei", "home")
    async_mock_service(hass, "notify", "mobile_app_zwei")
    second = MockConfigEntry(domain="home_notify", title="Zwei", unique_id="person.zwei", data={
        "person": "person.zwei", "actions": ["notify.mobile_app_zwei"], "live_enabled": False, "speakers": [BOX], "tts_entity": "tts.stimme",
        "signal_lights": [LAMP], "alarm_trigger_entity": INNER})
    second.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second.entry_id)
    await k.go(seconds=62)
    house.clear()
    k.set(PANEL, "triggered")
    await k.go(seconds=1)
    message = k.new()[0]
    await k.go(seconds=100)
    assert house.sirens == [(INNER, "turn_on")] and len(house.played) <= 2
    await house.acknowledge(message)
    assert house.sirens[-1] == (INNER, "turn_off")
    house.clear()
    await k.go(minutes=8)
    assert house.now() == (False, False, [], 0)
