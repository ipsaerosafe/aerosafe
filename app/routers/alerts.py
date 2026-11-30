"""Alert listing and acknowledgement."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_supervisor
from app.models import Aircraft, Alert, User

router = APIRouter(prefix="/alerts", tags=["alerts"])


class AlertOut(BaseModel):
    id: int
    icao24: str
    callsign: str | None = None
    rule_code: str
    severity: str
    event_time: datetime
    created_at: datetime
    observed_value: float
    threshold: float
    message: str
    observation_id: int | None
    status: str


class AlertPatch(BaseModel):
    status: Literal["open", "acknowledged"]


def alert_out(alert: Alert, callsign: str | None = None) -> AlertOut:
    data = {
        c: getattr(alert, c) for c in AlertOut.model_fields if c != "callsign"
    }
    return AlertOut(**data, callsign=callsign)


@router.get("", response_model=list[AlertOut])
def list_alerts(
    icao24: str | None = None,
    rule: str | None = None,
    severity: Literal["medium", "high", "critical"] | None = None,
    status: Literal["open", "acknowledged"] | None = None,
    limit: int = Query(200, ge=1, le=2000),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = (
        select(Alert, Aircraft.callsign)
        .join(Aircraft, Aircraft.icao24 == Alert.icao24)
        .order_by(Alert.event_time.desc(), Alert.id.desc())
        .limit(limit)
    )
    if icao24:
        query = query.where(Alert.icao24 == icao24.lower())
    if rule:
        query = query.where(Alert.rule_code == rule.upper())
    if severity:
        query = query.where(Alert.severity == severity)
    if status:
        query = query.where(Alert.status == status)
    return [alert_out(a, cs) for a, cs in db.execute(query)]


@router.patch("/{alert_id}", response_model=AlertOut)
def update_alert(
    alert_id: int,
    payload: AlertPatch,
    db: Session = Depends(get_db),
    _: User = Depends(require_supervisor),
):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "Alerte introuvable")
    alert.status = payload.status
    db.commit()
    return alert_out(alert, alert.aircraft.callsign)
