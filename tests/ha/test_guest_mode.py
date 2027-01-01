"""Guest mode must silence local outputs, not the phone."""
from unittest.mock import AsyncMock, patch

from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k, open_section  # noqa: F401


async def test_guest_mode(k, hass):
    guest = ar.async_get(hass).async_create("Gästezimmer").id
    hall = ar.async_get(hass).async_create("Flur").id
    for name, area in (("gast", guest), ("flur", hall)):
        k.ent("light." + name, "off", "Licht " + name, None, area)
        k.ent("media_player." + name, "idle", "Lautsprecher " + name, None, area)
    hass.states.async_set("input_boolean.gastmodus", "on")
    played = async_mock_service(hass, "media_player", "play_media")
    on = async_mock_service(hass, "light", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")
    await k.setup(signal_lights=["light.gast", "light.flur"],
                  speakers=["media_player.gast", "media_player.flur"], tts_entity="tts.stimme")
    form = await open_section(k, hass, "quiet")
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], form["data_schema"]({"guest_mode_entity": "input_boolean.gastmodus", "guest_areas": [guest]}))
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    profile = hass.data["home_notify"][k.e.entry_id]
    assert profile.settings["guest_mode_entity"] == "input_boolean.gastmodus"
    assert profile.settings["guest_areas"] == [guest]

    def targets(calls):
        result = set()
        for call in calls:
            values = call.data["entity_id"]
            result.update([values] if isinstance(values, str) else values)
        return result

    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        for enabled in (True, False):
            hass.states.async_set("input_boolean.gastmodus", "on" if enabled else "off")
            on.clear()
            off.clear()
            played.clear()
            k.new()
            report = await profile.menu_test("water")
            await hass.async_block_till_done(wait_background_tasks=True)
            assert any("Wasser erkannt" in message for _, message in k.msgs())
            # Danger alerts are also heard by guests; only the lamps stay off there.
            assert targets(played) == {"media_player.flur", "media_player.gast"}
            assert targets(on + off) == ({"light.flur"} if enabled else {"light.flur", "light.gast"})
            assert "Lautsprecher gast" in report
            assert ("Licht gast" in report) == (not enabled)
