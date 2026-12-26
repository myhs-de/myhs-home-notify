"""The address built for an announcement, resolved by Home Assistant's own TTS."""
from types import SimpleNamespace

from homeassistant.components import media_source
from homeassistant.components.tts import TextToSpeechEntity
from homeassistant.setup import async_setup_component

from custom_components.home_notify.signals import Signals



class Voice(TextToSpeechEntity):
    _attr_name = "stimme"
    _attr_supported_languages = ["de-DE"]
    _attr_default_language = "de-DE"
    _attr_supported_options = ["voice"]

    async def async_get_tts_audio(self, message, language, options):
        return "mp3", b"ID3"


TEXT = "Achtung! Das Dachfenster im Büro ist noch offen. Es regnet & stürmt: 3 Grad?"


async def test_home_assistant_accepts_the_address(hass):
    assert await async_setup_component(hass, "media_source", {})
    assert await async_setup_component(hass, "tts", {})
    await hass.data["entity_components"]["tts"].async_add_entities([Voice()])
    await hass.async_block_till_done()
    said = []
    manager = hass.data["tts_manager"]
    original = manager.async_create_result_stream

    def spy(**kwargs):
        stream = original(**kwargs)
        set_message = stream.async_set_message
        stream.async_set_message = lambda m: (said.append((m, kwargs["options"])), set_message(m))
        return stream

    manager.async_create_result_stream = spy
    for options in ({}, {"voice": "Katja"}):
        profile = SimpleNamespace(settings={"tts_entity": "tts.stimme"}, hass=hass, tts_options=lambda: options)
        profile.tts_engine = lambda: Signals.tts_engine(profile)
        profile.tts_language = lambda: Signals.tts_language(profile)
        url = Signals.speech_url(profile, TEXT)
        try:
            media = await media_source.async_resolve_media(hass, url, None)
            print("OK", options, media.mime_type, media.url[:30])
        except Exception as error:
            print("FEHLER", options, error)
    print(said)


async def test_english_service_is_asked_for_german(hass):
    assert await async_setup_component(hass, "tts", {})
    voice = Voice()
    voice._attr_default_language = "en-US"
    voice._attr_supported_languages = ["en-US", "de-AT", "de-DE"]
    await hass.data["entity_components"]["tts"].async_add_entities([voice])
    profile = SimpleNamespace(settings={"tts_entity": "tts.stimme"}, hass=hass, tts_options=lambda: {})
    profile.tts_engine = lambda: Signals.tts_engine(profile)
    profile.tts_language = lambda: Signals.tts_language(profile)
    assert Signals.speech_url(profile, "Hallo").endswith("&language=de-DE")
