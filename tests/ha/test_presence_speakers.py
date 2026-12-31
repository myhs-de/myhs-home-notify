from types import SimpleNamespace

from custom_components.home_notify.signals import Signals


def house(selected, empty, setting=True):
    """Speakers named after their room; empty = minutes per room, None without a sensor."""
    profile = SimpleNamespace(
        settings={"speakers": selected, "announce_presence": setting},
        hass=SimpleNamespace(states=SimpleNamespace(get=lambda e: SimpleNamespace(entity_id=e, state="idle"))),
        info=lambda e: SimpleNamespace(area_id=e.entity_id.split(".")[1]),
        empty_minutes=lambda area, now: empty.get(area))
    profile.guest_targets = lambda targets: list(targets)
    profile.greeting_speakers = lambda category: []
    profile.configured_speakers = lambda category: selected
    return lambda category: Signals.speakers_for(profile, category)


def test_only_where_somebody_is():
    both = ["media_player.bad", "media_player.buero"]
    speakers = house(both, {"bad": 0, "buero": 20, "kueche": 0})
    assert speakers("windows") == ["media_player.bad"]  # the kitchen speaker is not selected
    assert speakers("water") == both and speakers("alarm") == both
    assert house(both, {"bad": 20, "buero": None})("windows") == both
    assert house(both, {"bad": 0}, setting=False)("finished") == both
