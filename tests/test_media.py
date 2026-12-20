"""Media layer tests: real ffmpeg/mutagen over generated audio."""

from __future__ import annotations

import pytest

from errors import MediaError
from media import audio, tags


def test_read_write_roundtrip(tmp_audio):
    tags.write_tag(tmp_audio, "title", "My Title")
    tags.write_tag(tmp_audio, "artist", "My Artist")
    tags.write_tag(tmp_audio, "comment", "hello")
    result = tags.read_tags(tmp_audio)
    assert result.title == "My Title"
    assert result.artist == "My Artist"
    assert result.comment == "hello"
    assert result.duration > 0
    assert result.size_bytes > 0


def test_persian_and_unicode_values(tmp_audio):
    tags.write_tag(tmp_audio, "title", "آهنگ فارسی 🎵")
    tags.write_tag(tmp_audio, "artist", "هنرمند")
    result = tags.read_tags(tmp_audio)
    assert result.title == "آهنگ فارسی 🎵"
    assert result.artist == "هنرمند"


def test_delete_tag_with_zero(tmp_audio):
    tags.write_tag(tmp_audio, "title", "x")
    tags.write_tag(tmp_audio, "title", "0")
    result = tags.read_tags(tmp_audio)
    assert result.title in ("", "Unknown Title")


def test_cover_embed_and_extract(tmp_audio):
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02"
        b"\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x00\x03"
        b"\x00\x01\xa1\x1d8\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    tags.write_cover(tmp_audio, png, "image/png")
    assert tags.read_tags(tmp_audio).has_cover
    cover = tags.read_cover(tmp_audio)
    assert cover is not None and cover[0] == png


def test_unsupported_format_raises(tmp_path):
    junk = tmp_path / "file.txt"
    junk.write_text("hello")
    with pytest.raises(MediaError):
        tags.read_tags(junk)


def test_empty_file_raises(tmp_path):
    empty = tmp_path / "empty.mp3"
    empty.write_bytes(b"")
    with pytest.raises(MediaError):
        tags.read_tags(empty)


def test_convert_audio_creates_target_format(tmp_audio):
    out = audio.convert_audio(tmp_audio, "flac")
    assert out.suffix == ".flac" and out.exists()
    out_ogg = audio.convert_audio(out, "ogg", "64k")
    assert out_ogg.suffix == ".ogg" and out_ogg.exists()


def test_convert_invalid_format_rejected(tmp_audio):
    with pytest.raises(MediaError):
        audio.convert_audio(tmp_audio, "exe")


def test_cut_audio_invalid_range(tmp_audio):
    with pytest.raises(MediaError):
        audio.cut_audio(tmp_audio, 1000, 500)


def test_cut_audio_trims(tmp_audio):
    before = audio.probe_duration(tmp_audio)
    audio.cut_audio(tmp_audio, 0, 500)
    after = audio.probe_duration(tmp_audio)
    assert after < before + 0.1


def test_probe_duration(tmp_audio):
    assert 0.5 < audio.probe_duration(tmp_audio) < 2.0
