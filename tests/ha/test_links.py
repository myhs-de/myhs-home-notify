"""What other integrations learn from Adaptive Notification and what it learns from them."""
from unittest.mock import AsyncMock, patch

from test_integration import H, _e, k  # noqa: F401

ALARM = "binary_sensor.home_notify_max_alarm"


async def test_alarm_entity(k, hass):
    k.ent("binary_sensor.rauch", "off", "Rauchmelder", "smoke")
    k.ent("binary_sensor.wasser", "off", "Wassermelder", "moisture")
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await k.setup(morning_summary=False)
        await k.go(seconds=62)
        assert hass.states.get(ALARM).state == "off"
        await hass.services.async_call("home_notify", "test", {"person": "person.max", "kind": "alarm"}, blocking=True)
        k.set("binary_sensor.wasser", "on")
        await k.go(minutes=2)
        assert hass.states.get(ALARM).state == "off"        # neither a test nor water
        k.set("binary_sensor.rauch", "on")
        await k.go(seconds=62)
        assert hass.states.get(ALARM).state == "on"
        k.set("binary_sensor.rauch", "off")
        await k.go(seconds=62)
        assert hass.states.get(ALARM).state == "off"


async def greetings(k, hass, times, **wake):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-28 05:30:00+00:00")                # 6:30
    hass.states.async_set("event.sunrise", "unknown", wake)
    hass.states.async_set("weather.w", "sunny", {"temperature": 5, "temperature_unit": "°C"})
    await k.setup(morning_wake_entity="event.sunrise")
    result = []
    for _ in range(times):
        await k.go(minutes=5)
        result.append(any(title == "Zuhause → Guten Morgen" for title, _ in k.msgs()))
    return result


async def test_morning_waits_for_the_alarm(k, hass):
    # The alarm is at 7:10, the fixed time at 7:00.
    early = await greetings(k, hass, 8, next_wake="2026-12-28T07:10:00+01:00", last_wake=None)
    assert not any(early)
    k.set("event.sunrise", "x", next_wake="2026-12-29T07:10:00+01:00", last_wake="2026-12-28T07:10:00+01:00")
    await k.go(minutes=3)
    assert not k.msgs()
    await k.go(minutes=3)
    assert any(title == "Zuhause → Guten Morgen" for title, _ in k.msgs())


async def test_morning_without_alarm_uses_the_time(k, hass):
    found = await greetings(k, hass, 8, next_wake="2026-12-29T07:10:00+01:00", last_wake=None)
    assert found.index(True) in (5, 6) and found.count(True) == 1


async def test_morning_when_sunrise_fails(k, hass):
    await greetings(k, hass, 1, next_wake="2026-12-28T07:10:00+01:00", last_wake=None)
    hass.states.async_set("event.sunrise", "unavailable")
    found = []
    for _ in range(7):
        await k.go(minutes=5)
        found.append(any(title == "Zuhause → Guten Morgen" for title, _ in k.msgs()))
    assert found.count(True) == 1
