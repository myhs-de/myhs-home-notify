from types import SimpleNamespace

from custom_components.home_notify.windowlight import WindowLight
from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k  # noqa: F401


def latched(option, window_state):
    """No advice any more, but there was one while this window was open."""
    state = SimpleNamespace(state=window_state)
    profile = SimpleNamespace(
        settings={"window_light_until_closed": option}, records={}, window_latch={"binary_sensor.f"},
        hass=SimpleNamespace(states=SimpleNamespace(get=lambda e: state)),
        info=lambda s: SimpleNamespace(area_id="buero"), muted_now=lambda key: False)
    profile.keep_latched = lambda a, u: WindowLight.keep_latched(profile, a, u)
    return WindowLight.open_rooms(profile, {}), profile.window_latch


def test_latch_outlives_the_advice():
    assert latched(True, "on") == (({"buero"}, set()), {"binary_sensor.f"})
    assert latched(True, "off") == ((set(), set()), set())  # closed
    assert latched(False, "on") == ((set(), set()), set())  # option switched off
    assert latched(True, "unavailable") == ((set(), {"buero"}), {"binary_sensor.f"})


async def test_window_light(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-26 11:00:00+00:00")
    area = ar.async_get(hass).async_create("Büro").id
    hass.states.async_set("weather.w", "rainy", {"temperature": 5, "temperature_unit": "°C"})
    k.ent("binary_sensor.fenster", "off", "Fenster", "window", area)
    k.ent("binary_sensor.praesenz", "on", "Präsenz", "presence", area)
    lamp = {"brightness": 80, "color_mode": "color_temp", "color_temp_kelvin": 3000, "rgb_color": (255, 180, 107)}
    k.ent("light.buero", "on", "Lampe", None, area)
    hass.states.async_set("light.buero", "on", lamp)
    on, off = [], []

    async def turn_on(call):
        on.append(call)
        if call.data.get("rgb_color") == [255, 0, 0]:  # the lamp takes over the colour
            hass.states.async_set("light.buero", "on", {"rgb_color": (255, 0, 0)})

    async def turn_off(call):
        off.append(call)

    hass.services.async_register("light", "turn_on", turn_on)
    hass.services.async_register("light", "turn_off", turn_off)
    await k.setup(window_lights=["light.buero"])

    k.set("binary_sensor.fenster", "on")
    await k.go(minutes=12)
    assert [c.data["rgb_color"] for c in on] == [[255, 0, 0]], on
    await k.go(minutes=2)
    assert len(on) == 1  # stays red, not set again
    k.set("binary_sensor.fenster", "off")
    await k.go(seconds=62)
    assert on[-1].data == {"entity_id": "light.buero", "brightness": 80, "color_temp_kelvin": 3000} and not off

    # Switched by hand: the lamp is left alone.
    hass.states.async_set("light.buero", "on", lamp)
    k.set("binary_sensor.fenster", "on")
    await k.go(minutes=12)
    assert len(on) == 3
    hass.states.async_set("light.buero", "off", {})
    await k.go(minutes=2)
    k.set("binary_sensor.fenster", "off")
    await k.go(seconds=62)
    assert len(on) == 3 and not off

    # Lamp was off before and the room becomes empty: off again.
    k.set("binary_sensor.fenster", "on")
    await k.go(minutes=12)
    k.set("binary_sensor.praesenz", "off")
    await k.go(minutes=5)
    assert [c.data["entity_id"] for c in off] == ["light.buero"]


async def test_red_until_closed(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-26 11:00:00+00:00")
    area = ar.async_get(hass).async_create("Büro").id
    hass.states.async_set("weather.w", "rainy", {"temperature": 5, "temperature_unit": "°C"})
    k.ent("binary_sensor.fenster", "off", "Fenster", "window", area)
    k.ent("binary_sensor.praesenz", "on", "Präsenz", "presence", area)
    k.ent("light.buero", "off", "Lampe", None, area)
    on, off = [], []

    async def turn_on(call):
        on.append(call)
        hass.states.async_set("light.buero", "on", {"rgb_color": (255, 0, 0)})

    async def turn_off(call):
        off.append(call)
        hass.states.async_set("light.buero", "off", {})

    hass.services.async_register("light", "turn_on", turn_on)
    hass.services.async_register("light", "turn_off", turn_off)
    await k.setup(window_lights=["light.buero"], window_light_until_closed=True)
    k.set("binary_sensor.fenster", "on")
    await k.go(minutes=12)
    assert len(on) == 1
    # Other weather, the window is still open: it stays red.
    hass.states.async_set("weather.w", "sunny", {"temperature": 18, "temperature_unit": "°C"})
    await k.go(minutes=10)
    assert len(on) == 1 and not off
    # Empty room, then back: red again.
    k.set("binary_sensor.praesenz", "off")
    await k.go(minutes=5)
    assert len(off) == 1
    k.set("binary_sensor.praesenz", "on")
    await k.go(seconds=62)
    assert len(on) == 2
    k.set("binary_sensor.fenster", "off")
    await k.go(seconds=62)
    assert len(off) == 2
