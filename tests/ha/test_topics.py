from custom_components.home_notify.const import CATEGORIES, DEFAULTS
from custom_components.home_notify.topics import shown
from unittest.mock import AsyncMock, patch

from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k  # noqa: F401


async def save(k, hass, topic, phone, speak, light):
    r = await hass.config_entries.options.async_init(k.e.entry_id)
    for step in ("menu_topics", "topic_" + topic):
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": step})
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"topic_phone": phone, "topic_speak": speak, "topic_light": light})
    await hass.async_block_till_done(wait_background_tasks=True)
    return r


async def test_switches_per_topic(k, hass):
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await check(k, hass)


async def check(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-26 12:00:00+00:00")
    played = async_mock_service(hass, "media_player", "play_media")
    hass.states.async_set("media_player.kueche", "idle", {"friendly_name": "Küche"})
    k.ent("binary_sensor.leck", "off", "Wassersensor", "moisture")
    k.ent("binary_sensor.akku", "off", "Melder Akku", "battery")
    await k.setup(speakers=["media_player.kueche"], tts_entity="tts.stimme")
    await k.go(seconds=62); k.new()

    # Speaker only: nothing on the phone, but the announcement and its repeat.
    assert (await save(k, hass, "water", False, True, False))["type"] == "create_entry"
    await k.go(seconds=93); k.new(); played.clear()
    k.set("binary_sensor.leck", "on"); await k.go(seconds=93)
    assert k.msgs() == [] and played
    played.clear(); await k.go(minutes=6)
    assert played and k.msgs() == []
    k.set("binary_sensor.leck", "off"); await k.go(seconds=93); k.new(); played.clear()

    # Phone only.
    await save(k, hass, "water", True, False, False)
    await k.go(seconds=93); k.new(); played.clear()
    k.set("binary_sensor.leck", "on"); await k.go(seconds=93)
    assert any("Wasser erkannt" in m for _, m in k.msgs()) and not played

    # Switching a topic on also starts watching it.
    await save(k, hass, "offline", False, False, False)
    k.new()
    await save(k, hass, "offline", True, False, False)
    options = k.e.options
    assert "offline" in options["categories"] and "offline" not in options["phone_off"]

    # A category which is not watched shows as switched off.
    assert shown("offline", {**DEFAULTS, "categories": []}, CATEGORIES)["topic_phone"] is False

    # Without lamps the page says where to choose them.
    r = await save(k, hass, "energy", True, False, True)
    assert r["errors"] == {"topic_light": "no_lamps"}


async def test_red_window_uses_the_signal_lamps(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-26 11:00:00+00:00")
    area = ar.async_get(hass).async_create("Büro").id
    hass.states.async_set("weather.w", "rainy", {"temperature": 5, "temperature_unit": "°C"})
    k.ent("binary_sensor.fenster", "off", "Fenster", "window", area)
    k.ent("binary_sensor.praesenz", "on", "Präsenz", "presence", area)
    k.ent("light.buero", "on", "Lampe", None, area)
    on = async_mock_service(hass, "light", "turn_on")
    await k.setup(signal_lights=["light.buero"])

    k.set("binary_sensor.fenster", "on")
    await k.go(minutes=12)
    assert [c.data["rgb_color"] for c in on] == [[255, 0, 0]], on

    await save(k, hass, "windows", True, False, False)
    assert hass.data["home_notify"][k.e.entry_id].window_lamps() == []


async def test_daily_output_switches_do_not_change_each_other(k, hass):
    hass.states.async_set("media_player.kueche", "idle")
    hass.states.async_set("media_player.schlafzimmer", "idle")
    hass.states.async_set("light.flur", "off")
    await k.setup(tts_entity="tts.stimme", morning_speakers=["media_player.kueche"],
                  goodnight_speakers=["media_player.schlafzimmer"], signal_lights=["light.flur"],
                  phone_off=["reminder"])
    assert (await save(k, hass, "morning", True, True, True))["type"] == "create_entry"
    from custom_components.home_notify.topics import phone_disabled
    opts = {**DEFAULTS, **k.e.options}
    assert not phone_disabled("morning", opts)
    assert phone_disabled("goodnight", opts)
    assert "morning" in opts["speak_categories"] and "morning" in opts["light_categories"]
    assert "goodnight" not in opts["speak_categories"] and "goodnight" not in opts["light_categories"]
    assert (await save(k, hass, "goodnight", False, True, True))["type"] == "create_entry"
    opts = {**DEFAULTS, **k.e.options}
    assert phone_disabled("goodnight", opts)
    assert {"morning", "goodnight"} <= set(opts["speak_categories"])
    assert {"morning", "goodnight"} <= set(opts["light_categories"])
