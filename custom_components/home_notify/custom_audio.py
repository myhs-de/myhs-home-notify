"""Import a user's notification audio into Home Assistant's local media storage."""
from pathlib import Path
from shutil import copyfile
from urllib.parse import quote
from uuid import uuid4
import wave

MAX_BYTES = 20 * 1024 * 1024
AUDIO_CATEGORIES = ("doorbell", "alarm", "firealarm", "wake_alarm")

def sound_kind(event):
    """Keep fire/smoke in the critical alarm category; choose its own audio output."""
    return "firealarm" if event.category == "alarm" and event.image == "smoke" else event.category


def audio_reference(settings, category):
    if category in AUDIO_CATEGORIES and settings.get(category + "_audio_enabled"):
        return settings.get(category + "_audio_file", "")
    return ""


def stored_audio(hass, entry_id, uploads):
    """Run in the executor. Consume upload tokens, never persist them in options."""
    from homeassistant.components.file_upload import process_uploaded_file

    media = hass.config.media_dirs
    if not media:
        raise ValueError("No media directory")
    key = "local" if "local" in media else next(iter(media))
    relative = Path("home_notify") / entry_id
    target = Path(media[key]) / relative
    result, created = {}, []
    try:
        for category, token in uploads.items():
            with process_uploaded_file(hass, token) as source:
                source = Path(source)
                ext = source.suffix.lower()
                if not 0 < source.stat().st_size <= MAX_BYTES:
                    raise ValueError("Audio must be between 1 byte and 20 MB")
                with source.open("rb") as f:
                    header = f.read(12)
                if ext == ".wav" and header.startswith(b"RIFF") and header[8:12] == b"WAVE":
                    with wave.open(str(source), "rb") as wav:
                        seconds = wav.getnframes() / wav.getframerate()
                elif ext == ".mp3" and (header.startswith(b"ID3") or
                                        len(header) >= 2 and header[0] == 255 and header[1] & 224 == 224):
                    seconds = 5
                    try:
                        from mutagen.mp3 import MP3
                        seconds = MP3(source).info.length
                    except ImportError:
                        pass
                else:
                    raise ValueError("Use a WAV or MP3 file")
                if not 0 < seconds <= 300:
                    raise ValueError("Audio must last no more than 5 minutes")
                target.mkdir(parents=True, exist_ok=True)
                name = category + "_" + uuid4().hex + ext
                dest = target / name
                created.append(dest)
                copyfile(source, dest)
                result.update({
                    category + "_audio_file": "media-source://media_source/" + quote(key, safe="") +
                                             "/" + quote((relative / name).as_posix(), safe="/"),
                    category + "_audio_seconds": seconds,
                    category + "_audio_name": source.name,
                    category + "_audio_enabled": True,
                })
    except Exception:
        for file in created:
            file.unlink(missing_ok=True)
        raise
    return result

