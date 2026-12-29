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
    assert len(res["menu_options"]) == 5
    async def open_path(*steps):
        r = await hass.config_entries.options.async_init(k.e.entry_id)
        for step in steps:
            r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": step})
        return r

    forms = 0
    for menu in ("menu_devices", "menu_topics", "menu_test", "menu_advanced"):
        for step in (await open_path(menu))["menu_options"]:
            r = await open_path(menu, step)
            assert r["type"] == "form", r
            forms += 1
    assert (await open_path("quiet"))["type"] == "form"
    from custom_components.home_notify.config_flow import SUBMENUS
    assert forms == sum(len(SUBMENUS[m]) for m in ("menu_devices", "menu_topics", "menu_test", "menu_advanced"))
