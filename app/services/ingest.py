"""Ingestion pipeline: persist observations and run the rules on each."""

from dataclasses import dataclass, field, replace
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.aeronef import Aeronef
from app.domain.moteur import MoteurRegles
from app.domain.observation import ObservationData
from app.domain.regles import Regle, regles_par_defaut
from app.models import Aircraft, Alert, Observation, Rule


@dataclass
class IngestResult:
    observations: int = 0
    aircraft: int = 0
    alerts: int = 0
    rejected: int = 0
    alerts_by_rule: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "observations": self.observations,
            "aircraft": self.aircraft,
            "alerts": self.alerts,
            "rejected": self.rejected,
            "alerts_by_rule": self.alerts_by_rule,
        }


ANTI_SPAM_SECONDS = 60  # at most one alert per aircraft and rule per 60 s


def load_rules(db: Session) -> list[Regle]:
    """Build the rule objects with the thresholds stored in the database.

    Only rules present in the `rules` table are returned, so a supervisor
    keeps control of what runs.

    Args:
        db: open database session.

    Returns:
        One configured Regle per row of the `rules` table.
    """
    rows = {row.code: row for row in db.scalars(select(Rule))}
    rules = []
    for rule in regles_par_defaut():
        row = rows.get(rule.code)
        if row is None:
            continue
        rule.seuil = row.threshold
        rule.active = row.enabled
        rules.append(rule)
    return rules


def to_data(obs: Observation) -> ObservationData:
    return ObservationData(
        icao24=obs.icao24,
        fetched_at=obs.fetched_at,
        time_position=obs.time_position,
        last_contact=obs.last_contact,
        longitude=obs.longitude,
        latitude=obs.latitude,
        baro_altitude=obs.baro_altitude,
        velocity=obs.velocity,
        heading=obs.heading,
        vertical_rate=obs.vertical_rate,
        on_ground=obs.on_ground,
    )


class Ingestor:
    """Stateful ingestor caching the previous observation per aircraft.

    Call `add()` for each observation (in chronological order per
    aircraft), then `db.commit()`. Rules are read once, so create a new
    Ingestor per batch.
    """

    def __init__(self, db: Session):
        self.db = db
        self.engine = MoteurRegles(load_rules(db))
        self.result = IngestResult()
        self._previous: dict[str, ObservationData | None] = {}
        self._last_alert: dict[tuple[str, str], datetime | None] = {}
        self._aircraft: dict[str, Aircraft] = {}

    def _get_previous(self, icao24: str) -> ObservationData | None:
        if icao24 not in self._previous:
            last = self.db.scalar(
                select(Observation)
                .where(Observation.icao24 == icao24)
                .order_by(Observation.fetched_at.desc(), Observation.id.desc())
                .limit(1)
            )
            self._previous[icao24] = to_data(last) if last else None
        return self._previous[icao24]

    def _get_last_alert(self, icao24: str, code: str) -> datetime | None:
        key = (icao24, code)
        if key not in self._last_alert:
            self._last_alert[key] = self.db.scalar(
                select(func.max(Alert.event_time)).where(
                    Alert.icao24 == icao24, Alert.rule_code == code
                )
            )
        return self._last_alert[key]

    def _upsert_aircraft(self, data: ObservationData) -> Aircraft:
        aircraft = self._aircraft.get(data.icao24) or self.db.get(
            Aircraft, data.icao24
        )
        if aircraft is None:
            aircraft = Aircraft(
                icao24=data.icao24,
                callsign=data.callsign,
                origin_country=data.origin_country,
                first_seen=data.fetched_at,
                last_seen=data.fetched_at,
            )
            self.db.add(aircraft)
            self.result.aircraft += 1
        else:
            if data.callsign:
                aircraft.callsign = data.callsign
            if data.origin_country:
                aircraft.origin_country = data.origin_country
            if data.fetched_at > aircraft.last_seen:
                aircraft.last_seen = data.fetched_at
            if data.fetched_at < aircraft.first_seen:
                aircraft.first_seen = data.fetched_at
        self._aircraft[data.icao24] = aircraft
        return aircraft

    def add(self, data: ObservationData) -> list[Alert]:
        try:
            aeronef = Aeronef(data.icao24, data.callsign, data.origin_country)
        except ValueError:
            # One unreadable transponder message must not stop a whole batch
            # of thousands of rows: it is counted and skipped.
            self.result.rejected += 1
            return []
        data = replace(data, icao24=aeronef.icao24, callsign=aeronef.indicatif)
        self._upsert_aircraft(data)
        previous = self._get_previous(data.icao24)
        observation = Observation(
            icao24=data.icao24,
            fetched_at=data.fetched_at,
            time_position=data.time_position,
            last_contact=data.last_contact,
            longitude=data.longitude,
            latitude=data.latitude,
            baro_altitude=data.baro_altitude,
            velocity=data.velocity,
            heading=data.heading,
            vertical_rate=data.vertical_rate,
            on_ground=data.on_ground,
        )
        self.db.add(observation)
        self.result.observations += 1

        alerts: list[Alert] = []
        alertes = self.engine.evaluer(data, previous)
        if alertes:
            self.db.flush()  # need observation.id
        for alerte in alertes:
            last = self._get_last_alert(data.icao24, alerte.code_regle)
            if last is not None and abs(
                (data.fetched_at - last).total_seconds()
            ) < (ANTI_SPAM_SECONDS):
                continue
            alert = Alert(
                icao24=alerte.icao24,
                rule_code=alerte.code_regle,
                severity=alerte.criticite.value,
                event_time=alerte.horodatage,
                observed_value=alerte.valeur_observee,
                threshold=alerte.seuil,
                message=alerte.message,
                observation_id=observation.id,
                status="open",
            )
            self.db.add(alert)
            alerts.append(alert)
            self._last_alert[(data.icao24, alerte.code_regle)] = (
                data.fetched_at
            )
            self.result.alerts += 1
            code = alerte.code_regle
            self.result.alerts_by_rule[code] = (
                self.result.alerts_by_rule.get(code, 0) + 1
            )

        self._previous[data.icao24] = data
        return alerts


def ingest_batch(
    db: Session, observations: list[ObservationData]
) -> IngestResult:
    ingestor = Ingestor(db)
    for data in sorted(observations, key=lambda o: o.fetched_at):
        ingestor.add(data)
    db.commit()
    return ingestor.result


def recent_by_aircraft(
    db: Session, limit: int = 20000
) -> dict[str, list[Observation]]:
    """Most recent observations, grouped by aircraft in chronological order.

    Used to fit and compare the anomaly detector on the recent history of
    the fleet.
    """
    recent = db.scalars(
        select(Observation)
        .order_by(Observation.fetched_at.desc())
        .limit(limit)
    ).all()
    by_aircraft: dict[str, list[Observation]] = {}
    for obs in sorted(recent, key=lambda o: (o.fetched_at, o.id)):
        by_aircraft.setdefault(obs.icao24, []).append(obs)
    return by_aircraft
