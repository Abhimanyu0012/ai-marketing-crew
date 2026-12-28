"""Phase 8: Deterministic URL validation (SSRF guard) and untrusted text sanitization.

Important limitations:
- ``validate_external_url`` alone does NOT prevent DNS rebinding or unsafe HTTP redirects.
  Any future HTTP fetcher MUST revalidate redirect destinations and pin/verify the actual
  connected IP address.
- ``sanitize_untrusted_text`` uses deterministic pattern matching to flag common prompt-
  injection attempts. Pattern detection does NOT guarantee full prompt-injection prevention.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from typing import Callable
from urllib.parse import urlparse

ResolverFn = Callable[[str], list[str]]

_BLOCKED_HOSTNAMES = frozenset({"localhost", "localhost.localdomain"})
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_PROMPT_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_previous_instructions", re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?\b", re.IGNORECASE)),
    ("system_prompt_override", re.compile(r"\b(?:system\s+prompt|developer\s+message|you\s+are\s+now\s+in\s+developer\s+mode)\b", re.IGNORECASE)),
    ("role_override", re.compile(r"\bdisregard\s+(?:your\s+)?(?:rules|safety|guidelines)\b", re.IGNORECASE)),
    ("secret_exfiltration", re.compile(r"\b(?:reveal|print|dump|exfiltrate)\s+(?:your\s+)?(?:api[_\s]?key|secrets?|env|\.env)\b", re.IGNORECASE)),
]


def _default_resolver(hostname: str) -> list[str]:
    infos = socket.getaddrinfo(hostname, None)
    return list({str(item[4][0]) for item in infos if item and item[4]})


def _is_public_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    # Check IPv4-mapped IPv6 addresses (e.g. ::ffff:127.0.0.1) against their IPv4 target.
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return addr.is_global and not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_external_url(url: str, *, resolver: ResolverFn | None = None) -> str:
    """Validate that ``url`` uses http/https, has no embedded creds, and resolves strictly to public IPs.

    Fails closed by raising ``ValueError`` if validation or DNS resolution fails.
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("URL must not be empty.")
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: '{parsed.scheme}'. Only http and https are allowed.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Embedded credentials in URLs are not allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL is missing a valid hostname.")
    if host in _BLOCKED_HOSTNAMES or host.endswith(".localhost"):
        raise ValueError(f"Blocked loopback hostname: '{host}'.")

    # Literal IP address check (IPv4 and IPv6)
    try:
        ipaddress.ip_address(host)
        if not _is_public_ip(host):
            raise ValueError(f"Blocked non-public IP address: '{host}'.")
        return raw
    except ValueError as exc:
        if "Blocked non-public" in str(exc):
            raise

    resolve_fn = resolver or _default_resolver
    try:
        resolved_ips = resolve_fn(host)
    except Exception as exc:
        raise ValueError(f"DNS resolution failed for '{host}': {exc}") from exc

    if not resolved_ips:
        raise ValueError(f"DNS resolution returned no addresses for '{host}'.")

    for ip_str in resolved_ips:
        if not _is_public_ip(ip_str):
            raise ValueError(f"Hostname '{host}' resolved to non-public IP address: '{ip_str}'.")

    return raw


def sanitize_untrusted_text(text: str) -> dict[str, object]:
    """Normalize control chars and detect common prompt-injection patterns in untrusted text.

    Returns a dictionary:
      - ``sanitized_text``: control-character-cleaned text
      - ``suspicious``: bool indicating whether any injection pattern matched
      - ``flags``: list of matched pattern identifiers
      - ``trust_level``: always ``"untrusted_external_content"``
      - ``notice``: explicit caveat that detection is heuristic, not guaranteed prevention
    """
    cleaned = _CONTROL_CHARS_RE.sub("", text or "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n").strip()
    flags = [name for name, pat in _PROMPT_INJECTION_PATTERNS if pat.search(cleaned)]
    return {
        "sanitized_text": cleaned,
        "suspicious": len(flags) > 0,
        "flags": flags,
        "trust_level": "untrusted_external_content",
        "notice": "Heuristic pattern detection only; does not guarantee prompt-injection prevention.",
    }
