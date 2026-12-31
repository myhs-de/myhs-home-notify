from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import async_mock_service
from test_integration import H, _e, k  # noqa: F401


async def test_alarm_repeats_until_seen(k, hass):
    played = async_mock_service(hass, "media_player", "play_media")
    hass.states.async_set("media_player.leise", "playing", {"volume_level": 0.2})
    hass.states.async_set("media_player.laut", "playing", {"volume_level": 0.6})
    hass.states.async_set("media_player.weg", "unavailable", {})
    k.ent("binary_sensor.rauch", "off", "Rauchmelder", "smoke")
    with patch("custom_components.home_notify.signals.pause", AsyncMock()):
        await k.setup(speakers=["media_player.leise", "media_player.laut", "media_player.weg"],
                      tts_entity="tts.stimme", repeat_minutes=5)
        await k.go(seconds=62); k.new(); played.clear()

        def spoken():
            return [c for c in played if c.data["media_content_id"].startswith("media-source://")]

        k.set("binary_sensor.rauch", "on"); await k.go(seconds=31)
        first = spoken()
        # The set volume is the minimum; the unavailable speaker is left out.
        assert sorted((c.data["entity_id"], c.data["extra"]["volume"]) for c in first) == \
            [("media_player.laut", 60), ("media_player.leise", 35)], first
        message = k.new()[0]
        await k.go(minutes=6)
        assert len(spoken()) == 4, spoken()
        seen = next(a for a in message[2]["actions"] if a["title"] == "Quittieren")
        hass.bus.async_fire("mobile_app_notification_action", {"action": seen["action"]})
        await hass.async_block_till_done(wait_background_tasks=True)
        await k.go(minutes=11)
        assert len(spoken()) == 4, spoken()
