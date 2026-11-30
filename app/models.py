"""ORM models. All datetimes are stored as naive UTC."""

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

ROLE_USER = "utilisateur"
ROLE_SUPERVISOR = "superviseur"
SEVERITIES = ("medium", "high", "critical")
STATUSES = ("open", "acknowledged")


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default=ROLE_USER)


class Aircraft(Base):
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
    __tablename__ = "rules"

    code: Mapped[str] = mapped_column(String(4), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    threshold: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(10))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Alert(Base):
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
    status: Mapped[str] = mapped_column(String(15), default="open", index=True)

    aircraft: Mapped[Aircraft] = relationship()
    rule: Mapped[Rule] = relationship()
