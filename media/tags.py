"""Metadata read/write using mutagen.

Covers MP3 (ID3) and FLAC/Ogg (Vorbis comments). Every function is synchronous
and intended for a worker thread. Failures raise ``MediaError`` instead of
printing and returning ``False``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from mutagen import File as MutagenFile
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TCON, TDRC, TIT2, TPE1, TRCK, USLT
from mutagen.mp3 import MP3
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis

from errors import MediaError
from logging_setup import get_logger

logger = get_logger(__name__)

SUPPORTED_SUFFIXES = {".mp3", ".flac", ".ogg", ".opus"}
_ID3_MAP = {
    "title": ("TIT2", TIT2),
    "artist": ("TPE1", TPE1),
    "album": ("TALB", TALB),
    "genre": ("TCON", TCON),
    "year": ("TDRC", TDRC),
    "track": ("TRCK", TRCK),
}


@dataclass
class AudioTags:
    title: str = ""
    artist: str = ""
    album: str = ""
    genre: str = ""
    year: str = ""
    track: str = ""
    lyrics: str = ""
    comment: str = ""
    has_cover: bool = False
    duration: float = 0.0
    size_bytes: int = 0
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def duration_text(self) -> str:
        total = int(self.duration)
        return f"{total // 60}:{total % 60:02d}"

    @property
    def size_text(self) -> str:
        return f"{self.size_bytes / (1024 * 1024):.2f} MB"

    def as_dict(self) -> dict[str, str]:
        return {
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "genre": self.genre,
            "year": self.year,
            "track": self.track,
            "lyrics": self.lyrics,
            "comment": self.comment,
        }


def _check_supported(path: Path) -> None:
    if not path.exists():
        raise MediaError(f"file does not exist: {path}")
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise MediaError(f"unsupported audio format: {path.suffix}")


def _open(path: Path):
    """Open a media file with mutagen, converting its errors to ``MediaError``."""
    _check_supported(path)
    try:
        audio = MutagenFile(path)
    except Exception as exc:  # mutagen raises format-specific errors (e.g. HeaderNotFoundError)
        raise MediaError(f"cannot parse {path.name}", detail=str(exc)) from exc
    if audio is None:
        raise MediaError(f"mutagen cannot read {path.name}")
    return audio


def read_tags(path: str | Path) -> AudioTags:
    path = Path(path)
    audio = _open(path)
    tags = AudioTags(size_bytes=path.stat().st_size)
    if audio.info is not None:
        tags.duration = float(getattr(audio.info, "length", 0) or 0)

    if isinstance(audio, MP3) and audio.tags is not None:
        t = audio.tags
        for name, (key, _) in _ID3_MAP.items():
            frame = t.get(key)
            if frame is not None:
                setattr(tags, name, str(frame).strip())
        for frame in t.values():
            if isinstance(frame, USLT):
                tags.lyrics = str(frame).strip()
            elif isinstance(frame, COMM) and frame.desc == "":
                tags.comment = str(frame).strip()
            elif isinstance(frame, APIC):
                tags.has_cover = True
    elif isinstance(audio, (FLAC, OggOpus, OggVorbis)):
        tags.title = (audio.get("title") or [""])[0]
        tags.artist = (audio.get("artist") or [""])[0]
        tags.album = (audio.get("album") or [""])[0]
        tags.genre = (audio.get("genre") or [""])[0]
        tags.year = (audio.get("date") or [""])[0]
        tags.track = (audio.get("tracknumber") or [""])[0]
        tags.lyrics = (audio.get("lyrics") or [""])[0]
        tags.comment = (audio.get("comment") or audio.get("description") or [""])[0]
        if isinstance(audio, FLAC):
            tags.has_cover = bool(audio.pictures)
        else:
            tags.has_cover = bool(audio.get("metadata_block_picture"))

    tags.title = tags.title or "Unknown Title"
    tags.artist = tags.artist or "Unknown Artist"
    return tags


def write_tag(path: str | Path, name: str, value: str) -> None:
    """Set one tag. An empty value or ``0`` deletes the tag."""
    path = Path(path)
    value = str(value).strip()
    delete = value in ("", "0")

    audio = _open(path)

    try:
        if isinstance(audio, MP3):
            if audio.tags is None:
                audio.add_tags()
            t = audio.tags
            assert t is not None  # add_tags() above guarantees it
            if name in _ID3_MAP:
                key, frame_cls = _ID3_MAP[name]
                t.delall(key)
                if not delete:
                    t.add(frame_cls(encoding=3, text=value))
            elif name == "comment":
                t.delall("COMM")
                if not delete:
                    t.add(COMM(encoding=3, lang="eng", desc="", text=value))
            elif name == "lyrics":
                t.delall("USLT")
                if not delete:
                    t.add(USLT(encoding=3, lang="eng", desc="", text=value))
            else:
                raise MediaError(f"unknown tag: {name}")
            audio.save(v2_version=3)
        elif isinstance(audio, (FLAC, OggOpus, OggVorbis)):
            key = {"year": "date", "track": "tracknumber", "comment": "description"}.get(name, name)
            if delete:
                audio.pop(key, None)
            else:
                audio[key] = value
            audio.save()
        else:
            raise MediaError(f"unsupported audio type for {path.suffix}")
    except MediaError:
        raise
    except Exception as exc:  # mutagen raises many OSError-ish types
        raise MediaError(f"failed to write tag {name}", detail=str(exc)) from exc


def write_cover(path: str | Path, image: bytes, mime: str = "image/jpeg") -> None:
    path = Path(path)
    audio = _open(path)
    try:
        if isinstance(audio, MP3):
            if audio.tags is None:
                audio.add_tags()
            tags = audio.tags
            assert tags is not None  # add_tags() above guarantees it
            tags.delall("APIC")
            tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=image))
            audio.save(v2_version=3)
        elif isinstance(audio, FLAC):
            audio.clear_pictures()
            picture = Picture()
            picture.data, picture.mime, picture.type, picture.desc = image, mime, 3, "Cover"
            audio.add_picture(picture)
            audio.save()
        else:
            raise MediaError("cover embedding is only supported for mp3 and flac")
    except MediaError:
        raise
    except Exception as exc:
        raise MediaError("failed to write cover", detail=str(exc)) from exc


def read_cover(path: str | Path) -> tuple[bytes, str] | None:
    path = Path(path)
    try:
        audio = _open(path)
    except MediaError:
        return None
    if isinstance(audio, MP3) and audio.tags:
        for frame in audio.tags.values():
            if isinstance(frame, APIC):
                return frame.data, frame.mime
    elif isinstance(audio, FLAC) and audio.pictures:
        pic = audio.pictures[0]
        return pic.data, pic.mime
    return None


def delete_all_tags(path: str | Path) -> None:
    path = Path(path)
    _check_supported(path)
    try:
        audio = MP3(path)
        audio.delete()
        audio.save()
        ID3().save(path, v2_version=3)
    except Exception as exc:
        raise MediaError("failed to delete tags", detail=str(exc)) from exc
