"""URL guard (SSRF) tests."""

from __future__ import annotations

import pytest

from integrations.url_guard import (
    UrlValidationError,
    platform_for_text,
    validate_platform_url,
)


@pytest.mark.parametrize(
    "url,platform",
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube"),
        ("https://youtu.be/abc", "youtube"),
        ("youtube.com/watch?v=abc", "youtube"),  # scheme assumed
        ("https://m.youtube.com/watch?v=x", "youtube"),
        ("https://www.instagram.com/p/abc", "instagram"),
        ("https://vm.tiktok.com/xyz", "tiktok"),
        ("https://on.soundcloud.com/x", "soundcloud"),
        ("https://open.spotify.com/track/1", "spotify"),
    ],
)
def test_allowed_platform_urls(url, platform):
    assert validate_platform_url(url, resolve=False).platform == platform


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/x",
        "http://localhost/youtube.com",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/x",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "ftp://youtube.com/x",
        "data:text/html,hi",
        "https://youtube.com@evil.example/x",
        "https://evil.example/youtube.com/x",
        "https://youtube.com.evil.example/x",
        "",
        "https://" + "a" * 3000 + ".com",
    ],
)
def test_rejected_urls(url):
    with pytest.raises(UrlValidationError):
        validate_platform_url(url, resolve=False)


def test_control_characters_rejected():
    with pytest.raises(UrlValidationError):
        validate_platform_url("https://youtube.com/watch\n?v=1", resolve=False)


def test_private_resolution_rejected(monkeypatch):
    import integrations.url_guard as guard

    monkeypatch.setattr(guard, "_is_public_address", lambda host: False)
    with pytest.raises(UrlValidationError):
        validate_platform_url("https://youtube.com/watch?v=1", resolve=True)


def test_platform_for_text():
    assert platform_for_text("https://youtu.be/x") == "youtube"
    assert platform_for_text("hello world") is None
    assert platform_for_text("http://127.0.0.1/youtube.com") is None
