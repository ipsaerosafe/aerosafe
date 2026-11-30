"""Ingestion pipeline: persist observations and run the rules on each."""

from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.aeronef import Aeronef
from app.domain.alerte import Alerte
from app.domain.depot import DepotAlertes
from app.domain.moteur import MoteurRegles
from app.domain.observation import ObservationData
from app.domain.regles import Regle, regles_par_defaut
from app.domain.service_alertes import ServiceAlertes
from app.models import Aircraft, Observation, Rule
from app.repositories.alertes import DepotAlertesSql


@dataclass
class IngestResult:
    """Counters describing what an ingestion run did.

    Attributes:
        observations: observations stored.
        aircraft: new aircraft created.
        alerts: alerts stored (duplicates excluded).
        rejected: observations skipped because their identity was invalid.
        alerts_by_rule: number of stored alerts per rule code.
    """

    observations: int = 0
    aircraft: int = 0
    alerts: int = 0
    rejected: int = 0
    alerts_by_rule: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """Convert the counters into a JSON-serialisable mapping.

        Returns:
            The counters keyed by field name.
        """
        return {
            "observations": self.observations,
            "aircraft": self.aircraft,
            "alerts": self.alerts,
            "rejected": self.rejected,
            "alerts_by_rule": self.alerts_by_rule,
        }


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
    """Convert a stored observation back into the domain dataclass.

    Args:
        obs: ORM observation.

    Returns:
        The equivalent ObservationData, as the rules engine expects.
    """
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

    def __init__(self, db: Session, depot: DepotAlertes | None = None) -> None:
        """Load the rules and prepare the caches.

        Args:
            db: open database session, used for every write.
            depot: alert repository; defaults to the SQL implementation
                bound to `db`.
        """
        self.db = db
        self.engine = MoteurRegles(load_rules(db))
        # The alert service only knows the DepotAlertes interface: the SQL
        # implementation is the default, tests may pass another one.
        if depot is None:
            depot = DepotAlertesSql(db)
        self.alerts = ServiceAlertes(depot)
        self.result = IngestResult()
        self._previous: dict[str, ObservationData | None] = {}
        self._aircraft: dict[str, Aircraft] = {}

    def _get_previous(self, icao24: str) -> ObservationData | None:
        """Return the latest known observation of an aircraft.

        The database is queried only on the first call per aircraft; the
        cache is then kept up to date by `add`.

        Args:
            icao24: aircraft address.

        Returns:
            The previous observation, or None for an unknown aircraft.
        """
        if icao24 not in self._previous:
            last = self.db.scalar(
                select(Observation)
                .where(Observation.icao24 == icao24)
                .order_by(Observation.fetched_at.desc(), Observation.id.desc())
                .limit(1)
            )
            self._previous[icao24] = to_data(last) if last else None
        return self._previous[icao24]

    def _upsert_aircraft(self, data: ObservationData) -> Aircraft:
        """Create the aircraft or refresh its identity and seen times.

        Observations may arrive out of order (datasets), so both
        `first_seen` and `last_seen` are widened rather than overwritten.

        Args:
            data: observation of the aircraft.

        Returns:
            The created or updated Aircraft (added to the session).
        """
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

    def add(self, data: ObservationData) -> list[Alerte]:
        """Store one observation and the alerts its rules raise.

        Args:
            data: observation to ingest.

        Returns:
            The alerts actually stored (duplicates excluded); empty if the
            observation was rejected.
        """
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

        alertes = self.engine.evaluer(data, previous)
        if alertes:
            self.db.flush()  # need observation.id
        saved = self.alerts.traiter(alertes, observation.id)
        for alerte in saved:
            code = alerte.code_regle
            self.result.alerts += 1
            self.result.alerts_by_rule[code] = (
                self.result.alerts_by_rule.get(code, 0) + 1
            )

        self._previous[data.icao24] = data
        return saved


def ingest_batch(
    db: Session, observations: list[ObservationData]
) -> IngestResult:
    """Ingest a batch of observations and commit it.

    Observations are sorted by time first, as the rules compare each one
    with the previous observation of the same aircraft.

    Args:
        db: open database session.
        observations: observations to ingest, in any order.

    Returns:
        Counters of what was ingested.
    """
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

    Args:
        db: open database session.
        limit: maximum number of observations read, newest first.

    Returns:
        The observations keyed by ICAO24 address, oldest first.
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
