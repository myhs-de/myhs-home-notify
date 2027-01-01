"""A test message sounds like the real one; only dangers are marked as a test."""
import pytest
from custom_components.home_notify.manager import SAMPLES
from custom_components.home_notify.rules import CRITICAL
from custom_components.home_notify.speech import event_speech
from test_integration import _e, k


async def test_same_words_as_real(k, hass):
    await k.setup()
    p = hass.data["home_notify"][k.e.entry_id]
    for name, event in SAMPLES.items():
        for settings in (p.settings, {**p.settings, "voice_category_other": "{raum}: {grund}"}):
            real, test = event_speech(event, settings), event_speech(p.sample(name), settings)
            assert test == ("Testmeldung. " if event.category in CRITICAL else "") + real, name
            assert "[TEST]" not in test


async def test_phone(k, hass):
    await k.setup(); await k.go(seconds=62); k.new()
    await hass.services.async_call("home_notify", "test", {"person": "person.max", "kind": "windows"}, blocking=True)
    await hass.async_block_till_done()
    assert [(a, b) for a, b in k.msgs()] == [("[TEST] Badezimmer → Dachfenster", "Wetter ungünstig • Fenster schließen empfohlen!")]
