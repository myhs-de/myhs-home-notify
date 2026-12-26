from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k  # noqa: F401


async def test_energy(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-26 09:00:00+00:00")
    area = ar.async_get(hass).async_create("Flur").id
    k.ent("binary_sensor.bewegung", "on", "Bewegung Flur", "motion", area)
    k.ent("light.decke", "on", "Deckenlicht", None, area)
    k.ent("light.wand", "on", "Wandlicht", None, area)
    hass.states.async_set("light.lampe", "on", {"friendly_name": "Stehlampe"})
    hass.states.async_set("light.status", "on", {"friendly_name": "Status LED"})
    off = async_mock_service(hass, "homeassistant", "turn_off")
    await k.setup()
    await k.go(minutes=121)
    n = k.new()
    assert [(x[0], x[1]) for x in n] == [("Stehlampe → Licht", "Seit über 2 Std. an • Ausschalten empfohlen!")], n
    button = n[0][2]["actions"][0]
    assert button["title"] == "Ausschalten"

    k.set("binary_sensor.bewegung", "off")
    await k.go(minutes=31)
    n = k.msgs()
    assert n == [("Flur → Licht", "Raum seit über 30 Min. leer • Ausschalten empfohlen!")], n

    hass.bus.async_fire("mobile_app_notification_action", {"action": button["action"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [c.data["entity_id"] for c in off] in (["light.lampe"], [["light.lampe"]])

    k.new()
    k.set("light.lampe", "off")
    await k.go(seconds=62)
    assert k.msgs() == [(None, "clear_notification")]
