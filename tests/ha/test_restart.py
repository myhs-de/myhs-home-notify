"""A restart of Home Assistant must neither repeat nor lose messages."""
from homeassistant.core import CoreState
from homeassistant.helpers import area_registry as ar

from test_integration import H, _e, k  # noqa: F401


async def test_restart_continues(k, hass):
    area = ar.async_get(hass).async_create("Bad").id
    k.ent("binary_sensor.fenster", "off", "Fenster Bad", "window", area)
    k.ent("binary_sensor.garage", "off", "Garagentor", "garage_door", area)
    k.ent("sensor.akku", "90", "Melder Batterie", "battery", area)
    k.ent("binary_sensor.leck", "off", "Wassersensor", "moisture", area)
    hass.states.async_set("light.flur", "off", {"friendly_name": "Flurlicht"})
    await k.setup(morning_summary=False, frost_warning=False, goodnight_check=False, repeat_minutes=0)
    for eid in ("binary_sensor.fenster", "binary_sensor.garage", "binary_sensor.leck"):
        k.set(eid, "on")
    k.set("sensor.akku", "5")
    hass.states.async_set("person.max", "not_home", {"device_trackers": ["device_tracker.x"]})
    await k.go(minutes=20)
    k.new()
    profile = hass.data["home_notify"][k.e.entry_id]
    before = {key for key, record in profile.records.items() if record["channels"]}
    assert "away:home" in before and "water:binary_sensor.leck" in before, before

    # Shutdown: integrations unload one by one and their entities become unavailable.
    hass.set_state(CoreState.stopping)
    entities = ("binary_sensor.fenster", "binary_sensor.garage", "sensor.akku", "binary_sensor.leck")
    saved = {eid: hass.states.get(eid) for eid in entities}
    for eid in entities:
        hass.states.async_set(eid, "unavailable", {})
    await k.go(seconds=62)
    assert k.new() == []

    # Start: nothing is delivered yet, then the entities appear late.
    assert await hass.config_entries.async_unload(k.e.entry_id)
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(k.e.entry_id)
    await k.go(seconds=62)
    assert k.new() == []
    hass.set_state(CoreState.running)
    await k.go(seconds=62)
    assert k.new() == []
    for eid, old in saved.items():
        hass.states.async_set(eid, old.state, old.attributes)
    await k.go(minutes=8)
    assert k.new() == []

    profile = hass.data["home_notify"][k.e.entry_id]
    assert {key for key, record in profile.records.items() if record["channels"]} == before

    # Resolved afterwards: removed as usual.
    for eid in ("binary_sensor.fenster", "binary_sensor.garage", "binary_sensor.leck"):
        k.set(eid, "off")
    k.set("sensor.akku", "90")
    await k.go(seconds=62)
    assert sum(message == "clear_notification" for _, message in k.msgs()) >= len(before)
    assert not [r for r in profile.records.values() if r["channels"]]
