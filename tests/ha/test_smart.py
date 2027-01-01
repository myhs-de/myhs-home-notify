from datetime import datetime, timedelta, timezone
from homeassistant.core import SupportsResponse
from homeassistant.helpers import area_registry as ar
from test_integration import H, _e, k  # noqa: F401

async def press(hass, note, title):
    action = next(a["action"] for a in note[2]["actions"] if a["title"] == title)
    hass.bus.async_fire("mobile_app_notification_action", {"action": action})
    await hass.async_block_till_done(wait_background_tasks=True)

async def test_smart(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-26 10:00:00+00:00")
    area = ar.async_get(hass).async_create("Bad").id
    k.ent("binary_sensor.fenster", "off", "Fenster Bad", "window", area)
    k.ent("binary_sensor.leck", "off", "Wassersensor", "moisture", area)
    k.ent("climate.bad", "heat", "Heizung Bad", None, area, hvac_action="heating")
    k.ent("sensor.t", "21", "T", "temperature", area, "Klima", unit_of_measurement="°C")
    k.ent("sensor.h", "50", "H", "humidity", area, "Klima")
    hass.states.async_set("weather.w", "cloudy", {"temperature": 10, "humidity": 70, "temperature_unit": "°C"})
    async def events(call):
        return {"calendar.muell": {"events": [{"summary": "Biotonne"}]}}
    hass.services.async_register("calendar", "get_events", events, supports_response=SupportsResponse.ONLY)
    async def forecast(call):
        if call.data["type"] == "hourly":
            return {"weather.w": {"forecast": []}}
        return {"weather.w": {"forecast": [{"datetime": datetime.now(timezone.utc).isoformat(), "templow": 3,
                                            "temperature": 8, "condition": "rainy"}]}}
    hass.services.async_register("weather", "get_forecasts", forecast, supports_response=SupportsResponse.ONLY)
    await k.setup(trash_calendars=["calendar.muell"], trash_start="12:00:00", trash_end="13:00:00", frost_warning=False, goodnight_check=False)
    await k.go(seconds=62); assert k.new() == []

    k.set("binary_sensor.fenster", "on"); await k.go(minutes=6)
    n = k.new()
    assert [x[1] for x in n] == ["Heizung läuft • Fenster schließen empfohlen!"], n
    await press(hass, n[0], "Heute stumm"); k.new()
    k.set("binary_sensor.fenster", "off"); await k.go(seconds=62); k.new()

    k.set("sensor.h", "75"); await k.go(hours=6, minutes=2)
    n = k.msgs()
    assert ("Bad → Luftfeuchte", "Seit 6 Std. über 65 % • Lüften empfohlen!") in n, n
    k.set("sensor.h", "50"); await k.go(seconds=62); k.new()

    k.f.move_to("2026-12-26 18:01:00+00:00"); await k.go(seconds=62)
    n = k.msgs()
    assert ("Erinnerung → Müllabfuhr", "Morgen Biotonne • Tonne heute rausstellen!") in n, n

    k.f.move_to("2026-12-27 06:01:00+00:00"); await k.go(seconds=62)
    n = k.msgs()
    assert ("Zuhause → Guten Morgen", "3 bis 8 °C · Regen · Biotonne • Tonne rausstellen!") in n, n

    for day in ("2026-12-27", "2026-12-28"):
        k.f.move_to(day + " 11:00:00+00:00"); await k.go(seconds=62); k.new()
        k.set("binary_sensor.fenster", "on"); await k.go(minutes=6)
        note = next(x for x in k.new() if x[0] == "Bad → Fenster Bad" or "Fenster" in (x[0] or ""))
        await press(hass, note, "Heute stumm")
        k.set("binary_sensor.fenster", "off"); await k.go(seconds=62)
        rest = k.new()
    suggestion = next(x for x in rest if x[0] == "Adaptive Notification → Vorschlag") if any(
        x[0] == "Adaptive Notification → Vorschlag" for x in rest) else None
    profile = hass.data["home_notify"][k.e.entry_id]
    if suggestion is None:
        rec = profile.records["suggest:windows:binary_sensor.fenster"]
        suggestion = (None, None, next(iter(rec["channels"].values()))["payload"]["data"])
    await press(hass, suggestion, "Nicht mehr melden"); k.new()
    k.f.move_to("2026-12-29 11:00:00+00:00"); await k.go(seconds=62); k.new()
    k.set("binary_sensor.fenster", "on"); await k.go(minutes=10)
    assert not [x for x in k.new() if "Fenster" in (x[0] or "")]
    k.set("binary_sensor.fenster", "off")

    k.f.move_to("2027-01-03 11:00:00+00:00"); await k.go(seconds=62)
    rec = profile.records["sensorcheck:binary_sensor.leck"]
    assert rec["channels"] and rec["event"]["message"] == "Seit 3 Tagen keine Meldung • Sensor prüfen!", rec
    hass.states.async_set("binary_sensor.leck", "on", {"device_class": "moisture"})
    k.f.tick(timedelta(minutes=1)); await k.go(seconds=62)
    assert "sensorcheck:binary_sensor.leck" not in profile.records
    await hass.services.async_call("home_notify", "reset_learned", {"person": "person.max"}, blocking=True)
    assert profile.learned == {}
