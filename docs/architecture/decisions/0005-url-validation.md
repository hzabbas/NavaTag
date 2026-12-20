# ADR-0005: Validate and allowlist user URLs before any network request

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

User text matching a platform regex is passed directly to yt-dlp. yt-dlp can open generic
URLs, local paths and special schemes; platform regexes are loose. This is an SSRF and
local-file-access risk.

## Decision

`integrations/url_guard.py` is mandatory for every URL:

1. Parse with `urllib.parse.urlsplit`.
2. Require scheme `http`/`https` (optionally add `https://` when missing).
3. Require a hostname that exactly matches (or is a subdomain of) an allowlisted platform
   domain.
4. Resolve the hostname and reject private, loopback, link-local, reserved and multicast IPs.
5. Cap length and reject control characters.

## Rationale

Allowlisting is stronger than blocklisting and matches the product: NavaTag only supports
known platforms. DNS resolution checks block rebinding to internal addresses.

## Consequences

- New platforms must be added to the allowlist deliberately.
- Tests cover `file:`, `javascript:`, `http://127.0.0.1`, `http://169.254.169.254`,
  decimal-IP forms, userinfo tricks like `https://youtube.com@evil.example`, and
  lookalike hosts such as `https://evil.example/youtube.com`.
