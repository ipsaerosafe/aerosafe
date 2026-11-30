"""Aircraft search, observations, trajectory and anomaly scores."""

import math
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import Aircraft, Alert, Observation, User
from app.services import anomaly, photos
from app.services.ingest import recent_by_aircraft, to_data

router = APIRouter(prefix="/aircraft", tags=["aircraft"])


class ObservationOut(BaseModel):
    id: int
    icao24: str
    fetched_at: datetime
    time_position: datetime | None
    last_contact: datetime | None
    longitude: float | None
    latitude: float | None
    baro_altitude: float | None
    velocity: float | None
    heading: float | None
    vertical_rate: float | None
    on_ground: bool

    model_config = {"from_attributes": True}


class AircraftOut(BaseModel):
    icao24: str
    callsign: str | None
    origin_country: str | None
    first_seen: datetime
    last_seen: datetime
    alert_count: int = 0
    last_observation: ObservationOut | None = None


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def _alert_counts(db: Session, icaos: list[str]) -> dict[str, int]:
    if not icaos:
        return {}
    rows = db.execute(
        select(Alert.icao24, func.count())
        .where(Alert.icao24.in_(icaos))
        .group_by(Alert.icao24)
    )
    return dict(rows.all())


def _last_observations(
    db: Session, icaos: list[str]
) -> dict[str, Observation]:
    if not icaos:
        return {}
    latest = (
        select(Observation.icao24, func.max(Observation.fetched_at).label("m"))
        .where(Observation.icao24.in_(icaos))
        .group_by(Observation.icao24)
        .subquery()
    )
    rows = db.scalars(
        select(Observation).join(
            latest,
            (Observation.icao24 == latest.c.icao24)
            & (Observation.fetched_at == latest.c.m),
        )
    )
    return {o.icao24: o for o in rows}


def _out(a: Aircraft, counts: dict, last: dict) -> AircraftOut:
    obs = last.get(a.icao24)
    return AircraftOut(
        icao24=a.icao24,
        callsign=a.callsign,
        origin_country=a.origin_country,
        first_seen=a.first_seen,
        last_seen=a.last_seen,
        alert_count=counts.get(a.icao24, 0),
        last_observation=ObservationOut.model_validate(obs) if obs else None,
    )


@router.get("", response_model=list[AircraftOut])
def search_aircraft(
    q: str | None = Query(
        None, description="ICAO24 or callsign (partial match)"
    ),
    limit: int = Query(100, ge=1, le=2000),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = (
        select(Aircraft)
        .order_by(Aircraft.last_seen.desc(), Aircraft.icao24)
        .limit(limit)
    )
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        query = query.where(
            or_(
                func.lower(Aircraft.icao24).like(term),
                func.lower(func.coalesce(Aircraft.callsign, "")).like(term),
            )
        )
    aircraft = db.scalars(query).all()
    icaos = [a.icao24 for a in aircraft]
    counts, last = _alert_counts(db, icaos), _last_observations(db, icaos)
    return [_out(a, counts, last) for a in aircraft]


def _get_or_404(db: Session, icao24: str) -> Aircraft:
    aircraft = db.get(Aircraft, icao24.lower())
    if aircraft is None:
        raise HTTPException(404, "Aéronef introuvable")
    return aircraft


@router.get("/{icao24}", response_model=AircraftOut)
def get_aircraft(
    icao24: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    a = _get_or_404(db, icao24)
    return _out(
        a, _alert_counts(db, [a.icao24]), _last_observations(db, [a.icao24])
    )


class PhotoOut(BaseModel):
    available: bool
    src: str | None = None
    photographer: str | None = None
    link: str | None = None


@router.get("/{icao24}/photo", response_model=PhotoOut)
def get_photo(icao24: str, _: User = Depends(get_current_user)):
    """Airframe photo from Planespotters.

    Never fails: `available` is false when there is no photo.
    """
    if not photos.is_icao24(icao24):
        raise HTTPException(422, "ICAO24 invalide")
    return PhotoOut(**(photos.lookup(icao24) or {"available": False}))


def _observations(db: Session, icao24: str, limit: int) -> list[Observation]:
    rows = db.scalars(
        select(Observation)
        .where(Observation.icao24 == icao24)
        .order_by(Observation.fetched_at.desc(), Observation.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))


@router.get("/{icao24}/observations", response_model=list[ObservationOut])
def get_observations(
    icao24: str,
    limit: int = Query(500, ge=1, le=5000),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    a = _get_or_404(db, icao24)
    return _observations(db, a.icao24, limit)


@router.get("/{icao24}/trajectory")
def get_trajectory(
    icao24: str,
    limit: int = Query(2000, ge=1, le=10000),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    a = _get_or_404(db, icao24)
    observations = _observations(db, a.icao24, limit)
    alert_obs_ids = set(
        db.scalars(
            select(Alert.observation_id).where(
                Alert.icao24 == a.icao24, Alert.observation_id.is_not(None)
            )
        )
    )
    points = [
        {
            "id": o.id,
            "t": o.fetched_at,
            "lat": o.latitude,
            "lon": o.longitude,
            "altitude": o.baro_altitude,
            "speed": o.velocity,
            "heading": o.heading,
            "vertical_rate": o.vertical_rate,
            "on_ground": o.on_ground,
            "alert": o.id in alert_obs_ids,
        }
        for o in observations
        if o.latitude is not None and o.longitude is not None
    ]

    distance = sum(
        haversine_m(p["lat"], p["lon"], q["lat"], q["lon"])
        for p, q in zip(points, points[1:], strict=False)
    )
    altitudes = [p["altitude"] for p in points if p["altitude"] is not None]
    speeds = [p["speed"] for p in points if p["speed"] is not None]
    duration = (
        (points[-1]["t"] - points[0]["t"]).total_seconds()
        if len(points) > 1
        else 0.0
    )
    stats = {
        "points": len(points),
        "duration_s": duration,
        "distance_km": round(distance / 1000, 2),
        "altitude_min": min(altitudes) if altitudes else None,
        "altitude_avg": (
            round(sum(altitudes) / len(altitudes), 1) if altitudes else None
        ),
        "altitude_max": max(altitudes) if altitudes else None,
        "speed_avg": round(sum(speeds) / len(speeds), 1) if speeds else None,
        "speed_max": max(speeds) if speeds else None,
        "alert_observation_ids": sorted(p["id"] for p in points if p["alert"]),
    }
    return {
        "icao24": a.icao24,
        "callsign": a.callsign,
        "points": points,
        "stats": stats,
    }


def anomaly_scores(db: Session, icao24: str, limit: int = 2000) -> list[dict]:
    """Score each observation of one aircraft against the fleet model."""
    stored = _observations(db, icao24, limit)
    observations = [to_data(o) for o in stored]
    ids = [o.id for o in stored]
    rows = anomaly.feature_matrix(observations)
    model = _fleet_model(db)
    scored = []
    for obs_id, obs, row in zip(ids, observations, rows, strict=True):
        value, feature = anomaly.score(model, row)
        scored.append(
            {
                "observation_id": obs_id,
                "t": obs.fetched_at,
                "score": round(value, 3),
                "anomaly": anomaly.is_anomaly(value),
                "main_feature": feature,
            }
        )
    return scored


def _fleet_model(db: Session) -> anomaly.FittedModel:
    """Fit median/MAD statistics on the most recent history of all aircraft."""
    rows = []
    for observations in recent_by_aircraft(db).values():
        rows += anomaly.feature_matrix([to_data(o) for o in observations])
    return anomaly.fit(rows)


@router.get("/{icao24}/anomaly")
def get_anomaly(
    icao24: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    a = _get_or_404(db, icao24)
    scores = anomaly_scores(db, a.icao24)
    return {
        "icao24": a.icao24,
        "threshold": anomaly.ANOMALY_THRESHOLD,
        "max_score": max((s["score"] for s in scores), default=0.0),
        "anomalies": sum(1 for s in scores if s["anomaly"]),
        "scores": scores,
    }
