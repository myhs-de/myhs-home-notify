"""Select existing local HA media or import a user's audio without a duration cap."""
from pathlib import Path
from shutil import copyfile
from uuid import uuid4
import math
import wave

AUDIO_CATEGORIES = ("alarm", "firealarm", "gas", "co", "water", "doorbell", "wake_alarm")
DANGER_KINDS = frozenset({"alarm", "firealarm", "gas", "co", "water"})
LOCAL_MEDIA = "media-source://media_source/"


def sound_kind(event):
    """Keep fire/smoke in the critical alarm category; choose its own audio output."""
    return "firealarm" if event.category == "alarm" and event.image == "smoke" else event.category


def audio_kind(event):
    """Like sound_kind, but gas and carbon monoxide have their own sound, speakers and volume."""
    kind = sound_kind(event)
    if kind == "firealarm":
        if "Kohlenmonoxid" in event.message:
            return "co"
        if "Gas erkannt" in event.message:
            return "gas"
    return kind


def with_gas_defaults(stored):
    """Up to 0.27 gas and carbon monoxide used the fire settings; keep them until changed."""
    result = dict(stored)
    for kind in ("gas", "co"):
        if kind + "_audio_volume" in stored:
            continue
        for key, value in stored.items():
            if key == "firealarm_speakers" or key.startswith("firealarm_audio_"):
                result.setdefault(kind + key.removeprefix("firealarm"), value)
    return result


def audio_reference(settings, category):
    if category in AUDIO_CATEGORIES and settings.get(category + "_audio_enabled"):
        return settings.get(category + "_audio_file", "")
    return ""


def audio_details(path):
    """Read only finite MP3/WAV files; measure full duration, never silently assume 5s."""
    if not path.is_file() or path.stat().st_size <= 0:
        raise ValueError("Missing or empty audio file")
    with path.open("rb") as audio:
        header = audio.read(12)
    if header.startswith(b"RIFF") and header[8:12] == b"WAVE":
        with wave.open(str(path), "rb") as wav:
            seconds = wav.getnframes() / wav.getframerate()
        ext = ".wav"
    elif header.startswith(b"ID3") or len(header) >= 2 and header[0] == 255 and header[1] & 224 == 224:
        from mutagen.mp3 import MP3
        seconds = float(MP3(path).info.length)
        ext = ".mp3"
    else:
        raise ValueError("Use a WAV or MP3 file")
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Audio duration could not be determined")
    return ext, seconds


def local_audio_path(media_dirs, identifier):
    """Only existing files within a configured HA media directory, no URL or traversal."""
    if not isinstance(identifier, str) or not identifier.startswith(LOCAL_MEDIA):
        raise ValueError("Select an existing file in HA local media")
    key, sep, location = identifier[len(LOCAL_MEDIA):].partition("/")
    if not sep or key not in media_dirs or not location or "\\" in location:
        raise ValueError("Unknown media directory")
    if any(part in {"", ".", ".."} or part.startswith(".") for part in location.split("/")):
        raise ValueError("Invalid media path")
    base = Path(media_dirs[key]).resolve(strict=True)
    file = (base / location).resolve(strict=True)
    if not file.is_relative_to(base) or not file.is_file():
        raise ValueError("Invalid media file")
    return file


def media_selection(identifier, name, mime_type):
    """Canonical native HA media-selector value (no ephemeral file-upload token).

    No navigateIds: HA's media browser stays blank when it is given an empty list."""
    return {"media_content_id": identifier, "media_content_type": mime_type,
            "metadata": {"title": name, "media_class": "music"}}


def browsable_selection(selection):
    """Drop the empty navigateIds which versions up to 0.26.3 stored (blank media browser)."""
    if not isinstance(selection, dict) or not isinstance(selection.get("metadata"), dict):
        return selection
    if selection["metadata"].get("navigateIds"):
        return selection
    return {**selection, "metadata": {k: v for k, v in selection["metadata"].items() if k != "navigateIds"}}


def audio_settings(category, identifier, name, seconds, ext):
    return {category + "_audio_file": identifier, category + "_audio_seconds": seconds,
            category + "_audio_name": name, category + "_audio_enabled": True,
            category + "_audio_media": media_selection(identifier, name, "audio/mpeg" if ext == ".mp3" else "audio/wav")}


def library_audio(media_dirs, category, selection):
    """Validate the media-browser choice and measure the local file in the executor."""
    if not isinstance(selection, dict):
        raise ValueError("Invalid media selection")
    identifier = selection.get("media_content_id")
    path = local_audio_path(media_dirs, identifier)
    ext, seconds = audio_details(path)
    if path.suffix.lower() != ext:
        raise ValueError("File extension and contents do not match")
    return audio_settings(category, identifier, path.name, seconds, ext)


def stored_audio(hass, entry_id, uploads):
    """Consume upload tokens in executor. The native HA upload size limit still applies."""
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
                # The temporary upload name need not preserve the extension.
                ext, seconds = audio_details(source)
                target.mkdir(parents=True, exist_ok=True)
                name = category + "_" + uuid4().hex + ext
                dest = target / name
                created.append(dest)
                copyfile(source, dest)
                identifier = LOCAL_MEDIA + key + "/" + (relative / name).as_posix()
                result.update(audio_settings(category, identifier, source.name, seconds, ext))
    except Exception:
        for file in created:
            file.unlink(missing_ok=True)
        raise
    return result
