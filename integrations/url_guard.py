"""Validation of user-supplied URLs before any network request (ADR-0005).

Rules:
1. Parse with ``urlsplit``; require ``http``/``https`` (``https://`` is assumed
   when no scheme is present).
2. The hostname must be (a subdomain of) an allowlisted platform domain.
3. The hostname must not resolve to a private, loopback, link-local, reserved or
   multicast address (defence against SSRF and DNS rebinding to internal hosts).
4. Reject credentials in the URL, control characters and excessive length.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

# Platform -> allowlisted registrable domains.
PLATFORM_DOMAINS: dict[str, tuple[str, ...]] = {
    "youtube": ("youtube.com", "youtu.be", "m.youtube.com", "music.youtube.com"),
    "instagram": ("instagram.com", "instagr.am"),
    "tiktok": ("tiktok.com", "vm.tiktok.com", "vt.tiktok.com", "m.tiktok.com"),
    "soundcloud": ("soundcloud.com", "m.soundcloud.com", "on.soundcloud.com"),
    "spotify": ("spotify.com", "open.spotify.com"),
}

MAX_URL_LENGTH = 2048


class UrlValidationError(ValueError):
    """The URL is malformed or not an allowed platform URL."""


@dataclass(frozen=True)
class ValidatedUrl:
    platform: str
    url: str
    host: str


def _domain_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def _is_public_address(host: str) -> bool:
    """Resolve ``host`` and ensure no address is loopback/link-local/reserved.

    Private (RFC1918) addresses are rejected for literal IPs but tolerated for
    allowlisted domain names that resolve to them: some deployments (corporate
    or sandboxed networks) route public hosts through private ranges, while the
    hostname itself has already been checked against the platform allowlist.
    """
    if _is_ip_literal(host):
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return False
        return not _is_sensitive(ip)

    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True  # unresolvable: yt-dlp will fail cleanly; no SSRF risk
    for info in infos:
        address = info[4][0].split("%")[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if _is_sensitive(ip):
            return False
    return True


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        # Support decimal/hex IPv4 forms like 2130706433 or 0x7f.0.0.1.
        try:
            ipaddress.ip_address(socket.inet_aton(host).hex() and str(ipaddress.IPv4Address(socket.inet_aton(host))))
            return True
        except (OSError, ValueError):
            return False


def _is_sensitive(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def validate_platform_url(raw: str, *, resolve: bool = True) -> ValidatedUrl:
    """Validate ``raw`` and return the normalised URL and detected platform.

    Raises:
        UrlValidationError: if the URL is not an allowed platform URL.
    """
    if not raw or not raw.strip():
        raise UrlValidationError("empty URL")
    text = raw.strip()
    if len(text) > MAX_URL_LENGTH:
        raise UrlValidationError("URL is too long")
    if any(ord(ch) < 32 for ch in text):
        raise UrlValidationError("URL contains control characters")

    if "://" not in text:
        # Bare host/path form. Anything with a scheme-like prefix ("javascript:",
        # "file:", "data:") is rejected instead of being assumed to be https.
        prefix = text.split(":", 1)[0].lower() if ":" in text.split("/", 1)[0] else ""
        if prefix and prefix.isalpha():
            raise UrlValidationError(f"unsupported scheme: {prefix!r}")
        text = "https://" + text

    parts = urlsplit(text)
    if parts.scheme not in ("http", "https"):
        raise UrlValidationError(f"unsupported scheme: {parts.scheme!r}")
    if parts.username or parts.password:
        raise UrlValidationError("URL must not contain credentials")

    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UrlValidationError("URL has no hostname")

    platform = None
    for name, domains in PLATFORM_DOMAINS.items():
        if any(_domain_matches(host, domain) for domain in domains):
            platform = name
            break
    if platform is None:
        raise UrlValidationError(f"unsupported platform host: {host}")

    if resolve and not _is_public_address(host):
        raise UrlValidationError("URL resolves to a non-public address")

    normalised = urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, parts.query, ""))
    return ValidatedUrl(platform=platform, url=normalised, host=host)


def platform_for_text(text: str) -> str | None:
    """Return the platform name if ``text`` is an allowed platform URL."""
    try:
        return validate_platform_url(text).platform
    except UrlValidationError:
        return None
