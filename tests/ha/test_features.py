from datetime import timedelta
import pytest
from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k  # noqa: F401

async def test_features(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-26 15:30:00+00:00")   # 16:30 local
    area = ar.async_get(hass).async_create("Flur").id
    k.ent("binary_sensor.fenster", "off", "Fenster Flur", "window", area)
    k.ent("sensor.wasch", "0", "Waschmaschine Leistung", "power", area, unit_of_measurement="W")
    hass.states.async_set("weather.w", "cloudy", {"temperature": 1, "humidity": 80, "temperature_unit": "°C"})
    hass.states.async_set("binary_sensor.klingel", "off", {})
    hass.states.async_set("light.flur", "off", {"friendly_name": "Flurlicht"})
    hass.states.async_set("lock.auto", "locked", {"friendly_name": "Auto"})
    locks = async_mock_service(hass, "lock", "lock")
    await k.setup(doorbell_entity="binary_sensor.klingel", doorbell_camera="camera.tuer",
                  power_entities=["sensor.wasch"], goodnight_entities=["light.flur"],
                  vehicle_entities=["lock.auto"], vehicle_minutes=1)
    await k.go(seconds=62)
    n = k.msgs()
    assert n == [("Außenbereich → Frost", "Frost erwartet • Pflanzen und Außenwasser schützen!")], n

    k.set("binary_sensor.klingel", "on"); await hass.async_block_till_done(wait_background_tasks=True)
    n = k.new()
    assert len(n) == 1 and n[0][0] == "Eingang → Klingel", n
    assert n[0][2]["image"] == "/api/camera_proxy/camera.tuer" and n[0][2]["entity_id"] == "camera.tuer"
    await k.go(minutes=11); k.new()

    k.set("lock.auto", "unlocked"); await k.go(minutes=3)
    n = k.new(); assert len(n) == 1, n
    actions = n[0][2]["actions"]
    assert actions[0]["title"] == "Jetzt verriegeln" and actions[0]["authenticationRequired"]
    hass.bus.async_fire("mobile_app_notification_action", {"action": actions[0]["action"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [c.data["entity_id"] for c in locks] == ["lock.auto"]
    later = next(a for a in actions if a["title"] == "Später erinnern")
    hass.bus.async_fire("mobile_app_notification_action", {"action": later["action"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert k.msgs() == [(None, "clear_notification")]
    await k.go(minutes=30); assert k.msgs() == []
    await k.go(minutes=31); assert len(k.msgs()) == 1
    k.set("lock.auto", "locked"); await k.go(seconds=62); k.new()

    k.set("sensor.wasch", "800"); await k.go(minutes=10); k.new()
    k.set("sensor.wasch", "1"); await k.go(minutes=6)
    n = k.msgs(); assert ("Flur → Waschmaschine", "Fertig • Wäsche ausräumen!") in n, n

    k.f.move_to("2026-12-26 21:31:00+00:00"); k.set("light.flur", "on"); await k.go(seconds=62)
    n = k.msgs()
    assert ("Zuhause → Gute-Nacht-Check", "Noch offen oder an: Flurlicht • Bitte prüfen!") in n, n

    res = await hass.config_entries.options.async_init(k.e.entry_id)
    assert len(res["menu_options"]) == 12
    for step in res["menu_options"]:
        if step in ("preview", "test"):
            continue
        r = await hass.config_entries.options.async_init(k.e.entry_id)
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": step})
        assert r["type"] == "form", (step, r)
        data = {str(key): {} for key, value in r["data_schema"].schema.items() if type(value).__name__ == "section"}
        if step == "general":
            data["actions"] = ["notify.mobile_app_test"]
        r = await hass.config_entries.options.async_configure(r["flow_id"], r["data_schema"](data))
        assert r["type"] == "create_entry", (step, r)
        await hass.async_block_till_done()
    await hass.services.async_call("home_notify", "test", {"person": "person.max", "kind": "all"}, blocking=True)


async def test_every_setting_has_one_place_and_one_label(hass):
    import json
    from pathlib import Path

    from custom_components.home_notify.config_flow import LAYOUT, SECTIONS
    from custom_components.home_notify.const import DEFAULTS

    names = [n for fields in SECTIONS.values() for n in fields]
    assert len(names) == len(set(names)) and set(names) == {*DEFAULTS, "actions"}
    folder = Path(__file__).parents[2] / "custom_components" / "home_notify" / "translations"
    for language in ("de", "en"):
        steps = json.loads((folder / f"{language}.json").read_text())["options"]["step"]
        for step, (main, groups) in LAYOUT.items():
            assert set(steps[step]["data"]) == set(main), step
            for group, fields in groups.items():
                assert set(steps[step]["sections"][group]["data"]) == set(fields), (step, group)
