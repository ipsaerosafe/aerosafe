"""Aircraft photo lookup through the public Planespotters API (no key)."""

import re
import time

import httpx

from app.config import get_settings

_HEX6 = re.compile(r"^[0-9a-fA-F]{6}$")
_TTL_FOUND = 24 * 3600
_TTL_MISSING = 3600
_cache: dict[str, tuple[float, dict]] = {}


def is_icao24(value: str) -> bool:
    return bool(_HEX6.match(value))


def _user_agent() -> str:
    contact = get_settings().photo_api_contact
    return f"AeroSafe/1.0 ({contact})" if contact else "AeroSafe/1.0"


def lookup(icao24: str) -> dict | None:
    """Return {available, src, photographer, link} for an aircraft.

    {'available': False} when there is no photo or the lookup fails.
    """
    key = icao24.lower()
    hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]

    settings = get_settings()
    result: dict = {"available": False}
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
