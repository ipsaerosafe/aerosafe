"""Supervision dashboard (supervisor only)."""

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.database import get_db
from app.deps import require_supervisor
from app.models import Aircraft, Alert, Observation, User
from app.routers.alerts import alert_out
from app.services import anomaly
from app.services.ingest import recent_by_aircraft, to_data

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

BUCKET_SECONDS = 300


def _group_count(
    db: Session, column: InstrumentedAttribute[str]
) -> dict[str, int]:
    """Count alerts grouped by the values of one column.

    Args:
        db: database session.
        column: the column to group by (e.g. `Alert.status`).

    Returns:
        Number of rows for each value of the column.
    """
    return {
        k: v
        for k, v in db.execute(select(column, func.count()).group_by(column))
    }


def _bucket(t: datetime) -> datetime:
    """Round a time down to the start of its `BUCKET_SECONDS` interval.

    Args:
        t: the time, naive (taken as UTC) or aware.

    Returns:
        The naive UTC start of the bucket containing `t`.
    """
    epoch = (
        int(t.timestamp())
        if t.tzinfo
        else int((t - datetime(1970, 1, 1)).total_seconds())
    )
    return datetime(1970, 1, 1) + timedelta(
        seconds=epoch - epoch % BUCKET_SECONDS
    )


@router.get("/summary")
def summary(
    db: Session = Depends(get_db), _: User = Depends(require_supervisor)
) -> dict[str, Any]:
    """Aggregate the figures shown on the supervision dashboard.

    Args:
        db: database session.
        _: authenticated supervisor (only checks the role).

    Returns:
        Totals, alert counts by rule, severity and status, a 5-minute
        timeline, the most alerted aircraft and the latest alerts.
    """
    by_status = _group_count(db, Alert.status)
    buckets: dict[datetime, int] = {}
    for (event_time,) in db.execute(select(Alert.event_time)):
        key = _bucket(event_time)
        buckets[key] = buckets.get(key, 0) + 1

    top = db.execute(
        select(Alert.icao24, Aircraft.callsign, func.count().label("n"))
        .join(Aircraft, Aircraft.icao24 == Alert.icao24)
        .group_by(Alert.icao24, Aircraft.callsign)
        .order_by(func.count().desc(), Alert.icao24)
        .limit(5)
    ).all()
    latest = db.execute(
        select(Alert, Aircraft.callsign)
        .join(Aircraft, Aircraft.icao24 == Alert.icao24)
        .order_by(Alert.event_time.desc(), Alert.id.desc())
        .limit(10)
    ).all()

    return {
        "totals": {
            "aircraft": db.scalar(select(func.count()).select_from(Aircraft))
            or 0,
            "observations": db.scalar(
                select(func.count()).select_from(Observation)
            )
            or 0,
            "alerts": sum(by_status.values()),
            "open_alerts": by_status.get("open", 0),
        },
        "by_rule": _group_count(db, Alert.rule_code),
        "by_severity": _group_count(db, Alert.severity),
        "by_status": by_status,
        "timeline": [
            {"bucket": k.isoformat(), "count": v}
            for k, v in sorted(buckets.items())
        ],
        "top_aircraft": [
            {"icao24": i, "callsign": c, "alerts": n} for i, c, n in top
        ],
        "latest_alerts": [
            alert_out(a, cs).model_dump(mode="json") for a, cs in latest
        ],
    }


@router.get("/ai-comparison")
def ai_comparison(
    db: Session = Depends(get_db), _: User = Depends(require_supervisor)
) -> dict[str, Any]:
    """Compare rule-based alerts with the statistical anomaly detector.

    Both are evaluated on the same recent observations: an observation is
    "rules" if it raised at least one alert, "AI" if its score is >= 0.5.

    Args:
        db: database session.
        _: authenticated supervisor (only checks the role).

    Returns:
        The number of observations, the threshold, the agreement counts
        (`both`, `rules_only`, `ai_only`, `neither`) and the model
        statistics.
    """
    rows_by_id: dict[int, dict] = {}
    for observations in recent_by_aircraft(db).values():
        rows = anomaly.feature_matrix([to_data(o) for o in observations])
        for o, row in zip(observations, rows, strict=True):
            rows_by_id[o.id] = row
    model = anomaly.fit(list(rows_by_id.values()))

    flagged_by_rules = set(
        db.scalars(
            select(Alert.observation_id).where(
                Alert.observation_id.in_(list(rows_by_id))
                if rows_by_id
                else False
            )
        )
    )
    counts = {"both": 0, "rules_only": 0, "ai_only": 0, "neither": 0}
    for obs_id, row in rows_by_id.items():
        ai = anomaly.is_anomaly(anomaly.score(model, row)[0])
        rules = obs_id in flagged_by_rules
        key = (
            "both"
            if ai and rules
            else "rules_only" if rules else "ai_only" if ai else "neither"
        )
        counts[key] += 1
    return {
        "observations": len(rows_by_id),
        "threshold": anomaly.ANOMALY_THRESHOLD,
        "counts": counts,
        "model": {
            "samples": model.n_samples,
            "medians": model.medians,
            "scales": model.scales,
        },
    }
