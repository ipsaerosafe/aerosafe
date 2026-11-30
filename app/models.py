"""ORM models for the tables users, aircraft, observations, rules, alerts.

All datetimes are stored as naive UTC.
"""

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.domain.alerte import StatutAlerte

ROLE_USER = "utilisateur"
ROLE_SUPERVISOR = "superviseur"


def utcnow() -> datetime:
    """Return the current UTC time as a naive datetime.

    Returns:
        The current time in UTC, without tzinfo, as stored in the database.
    """
    return datetime.now(UTC).replace(tzinfo=None)


class User(Base):
    """Application account (table `users`).

    Attributes:
        id: primary key.
        username: unique login.
        password_hash: PBKDF2 hash produced by `hash_password`.
        role: ROLE_USER or ROLE_SUPERVISOR.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default=ROLE_USER)


class Aircraft(Base):
    """Aircraft seen at least once (table `aircraft`).

    Attributes:
        icao24: ICAO 24-bit transponder address in hex, primary key.
        callsign: last known callsign.
        origin_country: country of registration reported by OpenSky.
        first_seen: time of the earliest observation.
        last_seen: time of the latest observation.
        observations: observations recorded for this aircraft.
    """

    __tablename__ = "aircraft"

    icao24: Mapped[str] = mapped_column(String(6), primary_key=True)
    callsign: Mapped[str | None] = mapped_column(String(16), index=True)
    origin_country: Mapped[str | None] = mapped_column(String(80))
    first_seen: Mapped[datetime] = mapped_column(DateTime)
    last_seen: Mapped[datetime] = mapped_column(DateTime, index=True)

    observations: Mapped[list["Observation"]] = relationship(
        back_populates="aircraft"
    )


class Observation(Base):
    """One state vector of an aircraft (table `observations`).

    Attributes:
        id: primary key.
        icao24: observed aircraft.
        fetched_at: time the state vector was collected.
        time_position: time of the last position update.
        last_contact: time of the last message from the transponder.
        longitude: WGS-84 longitude in degrees.
        latitude: WGS-84 latitude in degrees.
        baro_altitude: barometric altitude in metres.
        velocity: ground speed in m/s.
        heading: true track in degrees clockwise from north.
        vertical_rate: vertical speed in m/s.
        on_ground: whether the aircraft reported being on the ground.
        aircraft: the related Aircraft.
    """

    __tablename__ = "observations"
    __table_args__ = (
        Index("ix_observations_icao24_fetched_at", "icao24", "fetched_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    icao24: Mapped[str] = mapped_column(ForeignKey("aircraft.icao24"))
    fetched_at: Mapped[datetime] = mapped_column(DateTime)
    time_position: Mapped[datetime | None] = mapped_column(DateTime)
    last_contact: Mapped[datetime | None] = mapped_column(DateTime)
    longitude: Mapped[float | None] = mapped_column(Float)
    latitude: Mapped[float | None] = mapped_column(Float)
    baro_altitude: Mapped[float | None] = mapped_column(Float)
    velocity: Mapped[float | None] = mapped_column(Float)
    heading: Mapped[float | None] = mapped_column(Float)
    vertical_rate: Mapped[float | None] = mapped_column(Float)
    on_ground: Mapped[bool] = mapped_column(Boolean, default=False)

    aircraft: Mapped[Aircraft] = relationship(back_populates="observations")


class Rule(Base):
    """Configurable monitoring rule (table `rules`).

    Attributes:
        code: short rule code, primary key.
        name: human-readable name.
        description: what the rule checks.
        threshold: trigger threshold, in `unit`.
        unit: unit of the threshold.
        enabled: whether the rule runs during ingestion.
    """

    __tablename__ = "rules"

    code: Mapped[str] = mapped_column(String(4), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    threshold: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(10))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Alert(Base):
    """Alert raised by a rule on an observation (table `alerts`).

    Attributes:
        id: primary key.
        icao24: aircraft concerned.
        rule_code: rule that triggered.
        severity: a Criticite value (medium, high, critical).
        event_time: time of the triggering observation.
        created_at: time the alert was stored.
        observed_value: value that crossed the threshold.
        threshold: threshold in force when the alert was raised.
        message: human-readable description.
        observation_id: triggering observation, if any.
        status: a StatutAlerte value (open, acknowledged), changed only
            through change_status().
        aircraft: the related Aircraft.
        rule: the related Rule.
    """

    __tablename__ = "alerts"
    __table_args__ = (
        Index(
            "ix_alerts_icao24_rule_event", "icao24", "rule_code", "event_time"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    icao24: Mapped[str] = mapped_column(ForeignKey("aircraft.icao24"))
    rule_code: Mapped[str] = mapped_column(ForeignKey("rules.code"))
    severity: Mapped[str] = mapped_column(String(10))
    event_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    observed_value: Mapped[float] = mapped_column(Float)
    threshold: Mapped[float] = mapped_column(Float)
    message: Mapped[str] = mapped_column(Text)
    observation_id: Mapped[int | None] = mapped_column(
        ForeignKey("observations.id"), index=True
    )
    status: Mapped[str] = mapped_column(
        String(15), default=StatutAlerte.OUVERTE.value, index=True
    )

    aircraft: Mapped[Aircraft] = relationship()
    rule: Mapped[Rule] = relationship()

    def change_status(self, status: str) -> None:
        """Acknowledge or reopen the alert, after checking the value.

        Args:
            status: "open" or "acknowledged" (see StatutAlerte).

        Raises:
            ValueError: if the status is not a StatutAlerte value.
        """
        self.status = StatutAlerte(status).value
