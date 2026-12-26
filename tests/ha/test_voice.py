import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from custom_components.home_notify.signals import Signals


def url(supported, voice="Katja", speed=120):
    profile = SimpleNamespace(settings={"tts_entity": "tts.x", "tts_voice": voice, "tts_speed": speed},
                              tts_supports=lambda: set(supported), tts_language=lambda: None)
    profile.tts_options = lambda: Signals.tts_options(profile)
    return Signals.speech_url(profile, "Hallo")


def test_only_supported_options_are_sent():
    query = parse_qs(urlsplit(url({"voice", "speed"})).query)
    assert json.loads(query["tts_options"][0]) == {"voice": "Katja", "speed": 1.2}
    assert json.loads(parse_qs(urlsplit(url({"voice"})).query)["tts_options"][0]) == {"voice": "Katja"}
    assert url(set()) == url({"voice", "speed"}, "", 100) == "media-source://tts/tts.x?message=Hallo"
