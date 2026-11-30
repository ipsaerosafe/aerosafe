"""Aircraft photo lookup through the public Planespotters API (no key)."""

import re
import time
from typing import Any

import httpx

from app.config import get_settings

_HEX6 = re.compile(r"^[0-9a-fA-F]{6}$")
_TTL_FOUND = 24 * 3600
_TTL_MISSING = 3600
# icao24 -> (expiry timestamp, result); misses are cached too so that
# aircraft without a photo do not hit the API on every click.
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def is_icao24(value: str) -> bool:
    """Tell whether a string is a valid ICAO24 address (6 hex digits).

    Args:
        value: string to check.

    Returns:
        True if `value` is exactly six hexadecimal characters.
    """
    return bool(_HEX6.match(value))


def _user_agent() -> str:
    """Return the User-Agent, with the contact when one is configured."""
    contact = get_settings().photo_api_contact
    return f"AeroSafe/1.0 ({contact})" if contact else "AeroSafe/1.0"


def lookup(icao24: str) -> dict[str, Any]:
    """Find a photo of an aircraft, with its credits.

    Results are cached: a day for a photo, an hour for no photo, a minute
    after a provider failure. Only https links are returned, as they are
    shown in the browser.

    Args:
        icao24: aircraft address.

    Returns:
        {available, src, photographer, link} for an aircraft;
        {'available': False} when there is no photo or the lookup fails.
    """
    key = icao24.lower()
    hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]

    settings = get_settings()
    result: dict[str, Any] = {"available": False}
    ttl = _TTL_MISSING
    try:
        resp = httpx.get(
            f"{settings.photo_api_url}/{key}",
            headers={
                "User-Agent": _user_agent(),
                "Accept": "application/json",
            },
            timeout=settings.photo_timeout,
        )
        resp.raise_for_status()
        photos = resp.json().get("photos") or []
        if photos:
            p = photos[0]
            src = (p.get("thumbnail_large") or p.get("thumbnail") or {}).get(
                "src"
            )
            link = p.get("link")
            if isinstance(src, str) and src.startswith("https://"):
                result = {
                    "available": True,
                    "src": src,
                    "photographer": p.get("photographer"),
                    "link": (
                        link
                        if isinstance(link, str)
                        and link.startswith("https://")
                        else None
                    ),
                }
                ttl = _TTL_FOUND
    except (httpx.HTTPError, ValueError):
        ttl = 60  # network/provider failure: retry soon
    _cache[key] = (time.time() + ttl, result)
    return result
