from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k  # noqa: F401


async def test_menu_sends_and_reports(k, hass):
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await check(k, hass)


async def check(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    k.f.move_to("2026-12-26 15:30:00+00:00")
    played = async_mock_service(hass, "media_player", "play_media")
    hass.states.async_set("media_player.kueche", "idle", {"friendly_name": "Küche"})
    await k.setup(speakers=["media_player.kueche"], tts_entity="tts.stimme")
    k.new()

    async def run(kind):
        r = await hass.config_entries.options.async_init(k.e.entry_id)
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "menu_test"})
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "test"})
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"kind": kind})
        await hass.async_block_till_done(wait_background_tasks=True)
        assert r["step_id"] == "test_result"
        return r

    for _ in range(2):  # a second test sends again
        played.clear()
        r = await run("water")
        assert "Ansage: Küche" in r["description_placeholders"]["report"]
        assert "Licht: nicht eingerichtet" in r["description_placeholders"]["report"]
        assert len(played) == 2, played
        assert any("Wasser erkannt" in m for _, m in k.msgs())
    r = await run("battery")
    assert "Ansage: für diese Art nicht ausgewählt" in r["description_placeholders"]["report"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {})
    assert r["type"] == "menu"
