"""OpenSky Network live REST client (states/all)."""

import time
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import FRANCE_BBOX, get_settings
from app.domain.observation import ObservationData


class OpenSkyError(Exception):
    """Raised with a readable message when OpenSky cannot be reached."""


def _ts(value: Any) -> datetime | None:
    """Convert an OpenSky Unix timestamp into a naive UTC datetime.

    Args:
        value: seconds since the epoch (int or float), or None.

    Returns:
        The datetime, or None when the value is missing.
    """
    if value is None:
        return None
    return datetime.fromtimestamp(int(value), UTC).replace(tzinfo=None)


def parse_states(payload: dict[str, Any]) -> list[ObservationData]:
    """Convert an OpenSky /states/all payload into observations.

    State vectors without a position are dropped.

    Args:
        payload: decoded JSON response, with `time` and `states` keys.

    Returns:
        One observation per positioned state vector, all stamped with the
        payload time (or now if it is missing).
    """
    fetched_at = _ts(payload.get("time")) or datetime.now(UTC).replace(
        tzinfo=None
    )
    result = []
    for s in payload.get("states") or []:
        if len(s) < 12 or s[5] is None or s[6] is None:
            continue  # no position: nothing to track
        result.append(
            ObservationData(
                icao24=str(s[0]).lower(),
                callsign=(s[1] or "").strip() or None,
                origin_country=s[2],
                fetched_at=fetched_at,
                time_position=_ts(s[3]),
                last_contact=_ts(s[4]),
                longitude=s[5],
                latitude=s[6],
                baro_altitude=s[7],
                on_ground=bool(s[8]),
                velocity=s[9],
                heading=s[10],
                vertical_rate=s[11],
            )
        )
    return result


# OAuth2 tokens last about 30 minutes: reuse them instead of requesting
# one per poll.
_token_cache: dict[str, Any] = {"token": None, "expires": 0.0}


def _auth_headers(
    client: httpx.Client,
) -> tuple[dict[str, str], tuple[str, str] | None]:
    """Pick the OpenSky authentication method.

    OAuth2 client credentials if configured, else legacy basic auth, else
    anonymous access.

    Args:
        client: HTTP client used to request an OAuth2 token if needed.

    Returns:
        A tuple (headers, basic-auth credentials or None) for the request.

    Raises:
        httpx.HTTPStatusError: if the token endpoint rejects the request.
    """
    s = get_settings()
    if s.opensky_client_id and s.opensky_client_secret:
        if (
            _token_cache["token"] is None
            or time.time() > _token_cache["expires"]
        ):
            resp = client.post(
                s.opensky_token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": s.opensky_client_id,
                    "client_secret": s.opensky_client_secret,
                },
            )
            resp.raise_for_status()
            body = resp.json()
            _token_cache["token"] = body["access_token"]
            _token_cache["expires"] = (
                time.time() + body.get("expires_in", 300) - 30
            )
        return {"Authorization": f"Bearer {_token_cache['token']}"}, None
    if s.opensky_user and s.opensky_password:
        return {}, (s.opensky_user, s.opensky_password)
    return {}, None


def fetch_states(
    bbox: tuple[float, float, float, float] = FRANCE_BBOX,
) -> list[ObservationData]:
    """Fetch the live state vectors inside a bounding box.

    Args:
        bbox: area as (lamin, lomin, lamax, lomax) in degrees;
            metropolitan France by default.

    Returns:
        The observations parsed from the response.

    Raises:
        OpenSkyError: on any failure (quota exceeded, HTTP error, network
            error, unreadable response), with a message for the user.
    """
    settings = get_settings()
    lamin, lomin, lamax, lomax = bbox
    params = {"lamin": lamin, "lomin": lomin, "lamax": lamax, "lomax": lomax}
    try:
        with httpx.Client(timeout=settings.opensky_timeout) as client:
            headers, auth = _auth_headers(client)
            resp = client.get(
                settings.opensky_url, params=params, headers=headers, auth=auth
            )
        if resp.status_code == 429:
            raise OpenSkyError(
                "OpenSky : quota de requêtes dépassé (HTTP 429). "
                "Réessayez dans quelques minutes."
            )
        if resp.status_code >= 400:
            raise OpenSkyError(
                f"OpenSky a répondu avec une erreur HTTP {resp.status_code}."
            )
        return parse_states(resp.json())
    except OpenSkyError:
        raise
    except httpx.HTTPError as exc:
        raise OpenSkyError(
            "OpenSky Network est injoignable (réseau indisponible ou délai "
            f"dépassé) : {type(exc).__name__}. Utilisez la simulation ou un "
            "jeu de données local."
        ) from exc
    except (ValueError, KeyError) as exc:
        raise OpenSkyError("Réponse OpenSky illisible ou invalide.") from exc
