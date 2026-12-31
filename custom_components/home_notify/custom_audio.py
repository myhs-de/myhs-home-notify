"""Select existing local HA media or import a user's audio without a duration cap."""
from pathlib import Path
from shutil import copyfile
from uuid import uuid4
import math
import wave

AUDIO_CATEGORIES = ("doorbell", "alarm", "firealarm", "wake_alarm")
LOCAL_MEDIA = "media-source://media_source/"


def sound_kind(event):
    """Keep fire/smoke in the critical alarm category; choose its own audio output."""
    return "firealarm" if event.category == "alarm" and event.image == "smoke" else event.category


def audio_reference(settings, category):
    if category in AUDIO_CATEGORIES and settings.get(category + "_audio_enabled"):
        return settings.get(category + "_audio_file", "")
    return ""


def _mp3_frame_length(path):
    """Dependency-free duration for ordinary MPEG Layer III files, including VBR.

    Only real, complete frames are counted. The optional HA-bundled Mutagen parser
    handles additional formats when available; this fallback needs no pip install.
    """
    bitrate_v1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
    bitrate_v2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)
    rate_table = (44100, 48000, 32000)
    size = path.stat().st_size
    seconds, frames = 0.0, 0
    with path.open("rb") as stream:
        first = stream.read(10)
        offset = 0
        if first.startswith(b"ID3"):
            if len(first) != 10 or any(b & 0x80 for b in first[6:10]):
                raise ValueError("Invalid ID3 header")
            tag_size = sum(b << (7 * (3 - i)) for i, b in enumerate(first[6:10]))
            offset = 10 + tag_size + (10 if first[3] == 4 and first[5] & 0x10 else 0)
        while offset + 4 <= size:
            stream.seek(offset)
            header = stream.read(4)
            if frames and (header.startswith(b"TAG") or header == b"APET" or header == b"\0" * 4):
                break
            bits = int.from_bytes(header, "big")
            version = (bits >> 19) & 3
            layer = (bits >> 17) & 3
            rate_index = (bits >> 10) & 3
            if (bits & 0xFFE00000) != 0xFFE00000 or version == 1 or layer != 1 or rate_index == 3:
                raise ValueError("Invalid or unsupported MP3 frame")
            bitrate = (bitrate_v1 if version == 3 else bitrate_v2)[(bits >> 12) & 15]
            hz = rate_table[rate_index] // {3: 1, 2: 2, 0: 4}[version]
            if not bitrate:
                raise ValueError("Unsupported MP3 bitrate")
            samples = 1152 if version == 3 else 576
            frame_size = (samples // 8) * bitrate * 1000 // hz + ((bits >> 9) & 1)
            if frame_size < 4 or offset + frame_size > size:
                raise ValueError("Truncated MP3 frame")
            seconds += samples / hz
            frames += 1
            offset += frame_size
    if not frames:
        raise ValueError("No complete MP3 frames")
    return seconds


def mp3_duration(path):
    try:
        # New HA versions already bundle it; do not pin/install a second copy.
        from mutagen.mp3 import MP3
    except ImportError:
        return _mp3_frame_length(path)
    return float(MP3(path).info.length)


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
        seconds = mp3_duration(path)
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
    """Canonical native HA media-selector value (no ephemeral file-upload token)."""
    return {"media_content_id": identifier, "media_content_type": mime_type,
            "metadata": {"title": name, "media_class": "music", "navigateIds": []}}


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
