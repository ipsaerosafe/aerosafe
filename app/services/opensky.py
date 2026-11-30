"""OpenSky Network live REST client (states/all)."""

import time
from datetime import UTC, datetime

import httpx

from app.config import FRANCE_BBOX, get_settings
from app.services.rules_engine import ObservationData


class OpenSkyError(Exception):
    """Raised with a readable message when OpenSky cannot be reached."""


def _ts(value) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(int(value), UTC).replace(tzinfo=None)


def parse_states(payload: dict) -> list[ObservationData]:
    """Convert an OpenSky /states/all payload into observations."""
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


_token_cache: dict = {"token": None, "expires": 0.0}


def _auth_headers(client: httpx.Client) -> tuple[dict, tuple | None]:
    """Pick the OpenSky authentication method.

    OAuth2 client credentials if configured, else legacy basic auth, else
    anonymous access.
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
    """Fetch state vectors in bbox = (lamin, lomin, lamax, lomax).

    Raises OpenSkyError on any failure.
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
