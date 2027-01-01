from urllib.parse import unquote
from unittest.mock import AsyncMock, patch

from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k  # noqa: F401


async def test_outdoor_and_signals(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-07-10 10:00:00+00:00")
    area = ar.async_get(hass).async_create("Terrasse").id
    hass.states.async_set("weather.w", "rainy", {"temperature": 18, "temperature_unit": "°C"})
    hass.states.async_set("cover.markise", "open", {"friendly_name": "Markise", "device_class": "awning"})
    hass.states.async_set("switch.sprenger", "on", {"friendly_name": "Sprenger"})
    hass.states.async_set("sensor.ph", "8.1", {})
    hass.states.async_set("sensor.filter", "5", {"friendly_name": "Lüftung Filter"})
    hass.states.async_set("sensor.netz", "-2500", {"unit_of_measurement": "W", "device_class": "power"})
    k.ent("binary_sensor.leck", "off", "Wassermelder Keller", "moisture", area)
    hass.states.async_set("light.signal", "off", {"friendly_name": "Signal LED"})
    hass.states.async_set("media_player.kueche", "idle", {})
    close = async_mock_service(hass, "cover", "close_cover")
    lights_on = async_mock_service(hass, "light", "turn_on")
    lights_off = async_mock_service(hass, "light", "turn_off")
    speak = async_mock_service(hass, "media_player", "play_media")
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await k.setup(awning_entities=["cover.markise"], irrigation_entities=["switch.sprenger"],
                      pool_ph="sensor.ph", filter_entities=["sensor.filter"], surplus_entity="sensor.netz",
                      surplus_negative=True, signal_lights=["light.signal"], speakers=["media_player.kueche"],
                      tts_entity="tts.stimme")
        await k.go(minutes=11)
        sent = k.new()
        titles = {x[0]: x for x in sent}
        assert titles["Markise → Markise" if "Markise → Markise" in titles else next(t for t in titles if "Markise" in t)]
        messages = [x[1] for x in sent]
        for wanted in ("Regen • Markise einfahren!", "Läuft trotz Regen • Bewässerung ausschalten!",
                       "Außerhalb 7,0 bis 7,6 • Wasser prüfen!", "Wechsel fällig • Filter tauschen!",
                       "Über 1,5 kW frei • Jetzt Geräte starten!"):
            assert wanted in messages, messages
        assert not speak and not lights_on  # none of these is selected for signals

        button = next(x for x in sent if x[1].startswith("Regen"))[2]["actions"][0]
        assert button["title"] == "Einfahren"
        hass.bus.async_fire("mobile_app_notification_action", {"action": button["action"]})
        await hass.async_block_till_done(wait_background_tasks=True)
        assert [c.data["entity_id"] for c in close] == ["cover.markise"]

        k.set("binary_sensor.leck", "on")
        await k.go(seconds=62)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert [c.data["announce"] for c in speak] == [True, True], speak
        assert [c.data["extra"] for c in speak] == [{"volume": 60}] * 2  # water has its own volume
        assert speak[0].data["media_content_id"].endswith("hinweis.wav")
        said = unquote(speak[1].data["media_content_id"])
        assert said.startswith("media-source://tts/tts.stimme?message=Achtung! Wasseralarm"), said
        assert lights_on[0].data["rgb_color"] == [0, 60, 255]
        # Three flashes dim to 1 %; the lamp is switched off only once, when its old state returns.
        assert [c.data.get("brightness_pct") for c in lights_on] == [100, 1] * 3 + [100] and len(lights_off) == 1


async def test_sauna_vehicle_shading_garage(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-07-10 18:30:00+00:00")  # 20:30 local
    area = ar.async_get(hass).async_create("Büro").id
    hass.states.async_set("weather.w", "sunny", {"temperature": 28, "temperature_unit": "°C"})
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 30})
    k.ent("cover.rollo", "open", "Rollo", "blind", area)
    k.ent("sensor.raum", "27", "Temperatur", "temperature", area, unit_of_measurement="°C")
    k.ent("cover.tor", "open", "Garagentor", "garage", area)
    hass.states.async_set("switch.sauna", "on", {})
    hass.states.async_set("sensor.sauna", "85", {})
    hass.states.async_set("binary_sensor.kabel", "off", {})
    hass.states.async_set("binary_sensor.laedt", "off", {})
    hass.states.async_set("sensor.akku", "20", {})
    await k.setup(shade_entities=["cover.rollo"], sauna_switch="switch.sauna", sauna_temperature="sensor.sauna",
                  car_plug_entity="binary_sensor.kabel", car_charging_entity="binary_sensor.laedt",
                  car_battery_entity="sensor.akku")
    await k.go(minutes=6)
    sent = {x[1]: x for x in k.new()}
    assert "Temperatur erreicht • Viel Spaß!" in sent, sent
    assert "Akku unter 40 % • Bitte einstecken!" in sent, sent
    shade = sent["Sonne und über 25 °C • Beschattung schließen empfohlen!"]
    assert shade[2]["actions"][0]["title"] == "Schließen"
    garage = [x for x in sent.values() if "tor" in x[0].lower()]
    assert garage and garage[0][2]["actions"][0] == {**garage[0][2]["actions"][0], "title": "Schließen",
                                                     "authenticationRequired": True}, sent

    await k.go(minutes=180)
    assert "Seit über 3 Std. an • Ausschalten empfohlen!" in [x[1] for x in k.new()]
    k.set("binary_sensor.kabel", "on")
    k.set("binary_sensor.laedt", "on")
    await k.go(seconds=62)
    k.set("binary_sensor.laedt", "off")
    await k.go(seconds=62)
    assert "Fertig • Kabel kann ab!" in [x[1] for x in k.new()]
