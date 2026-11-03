"""AeroSafe business rules R1-R5.

Pure functions: no database access. Each rule compares the current observation
with the previous observation of the same aircraft and returns a violation or None.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

MAX_GAP_SECONDS = 15 * 60  # R3-R5 only compare observations less than 15 min apart
ANTI_SPAM_SECONDS = 60  # at most one alert per aircraft and rule per 60 s


@dataclass(frozen=True)
class ObservationData:
    icao24: str
    fetched_at: datetime
    callsign: str | None = None
    origin_country: str | None = None
    time_position: datetime | None = None
    last_contact: datetime | None = None
    longitude: float | None = None
    latitude: float | None = None
    baro_altitude: float | None = None
    velocity: float | None = None
    heading: float | None = None
    vertical_rate: float | None = None
    on_ground: bool = False


@dataclass(frozen=True)
class RuleConfig:
    code: str
    threshold: float
    enabled: bool = True
    unit: str = ""


@dataclass(frozen=True)
class RuleViolation:
    rule_code: str
    observed_value: float
    threshold: float
    severity: str
    message: str
    previous_value: float | None = None


DEFAULT_RULES: dict[str, dict] = {
    "R1": {
        "name": "Délai depuis le dernier contact",
        "description": "Le dernier message reçu de l'aéronef est trop ancien "
        "par rapport à l'instant d'observation.",
        "threshold": 60.0,
        "unit": "s",
    },
    "R2": {
        "name": "Position trop ancienne",
        "description": "La dernière mise à jour de position est trop ancienne "
        "par rapport à l'instant d'observation.",
        "threshold": 60.0,
        "unit": "s",
    },
    "R3": {
        "name": "Variation importante d'altitude",
        "description": "Écart d'altitude barométrique trop important entre deux "
        "observations consécutives (< 15 min).",
        "threshold": 1000.0,
        "unit": "m",
    },
    "R4": {
        "name": "Variation importante de vitesse",
        "description": "Écart de vitesse sol trop important entre deux "
        "observations consécutives (< 15 min).",
        "threshold": 50.0,
        "unit": "m/s",
    },
    "R5": {
        "name": "Changement important de direction",
        "description": "Changement de cap trop important entre deux observations "
        "consécutives (< 15 min), calcul circulaire.",
        "threshold": 45.0,
        "unit": "°",
    },
}


def severity_for(observed: float, threshold: float) -> str:
    """medium if >= threshold, high if >= 2x, critical if >= 3x."""
    if threshold <= 0:
        return "medium"
    ratio = observed / threshold
    if ratio >= 3:
        return "critical"
    if ratio >= 2:
        return "high"
    return "medium"


def heading_delta(a: float, b: float) -> float:
    """Smallest angle between two headings, in [0, 180]. 350 -> 20 gives 30."""
    diff = abs(a - b) % 360
    return min(diff, 360 - diff)


def _age_seconds(reference: datetime, past: datetime | None) -> float | None:
    if past is None:
        return None
    return (reference - past).total_seconds()


def comparable(current: ObservationData, previous: ObservationData | None) -> bool:
    """True if both observations can be compared by the variation rules R3-R5."""
    if previous is None:
        return False
    gap = (current.fetched_at - previous.fetched_at).total_seconds()
    if not 0 < gap < MAX_GAP_SECONDS:
        return False
    # Taxiing aircraft legitimately turn and accelerate: no in-flight variation rules.
    return not (current.on_ground and previous.on_ground)


def _fmt(value: float | None) -> str:
    return "n/d" if value is None else f"{value:.0f}"


def check_r1(current, previous, rule: RuleConfig) -> RuleViolation | None:
    age = _age_seconds(current.fetched_at, current.last_contact)
    if age is None or age <= rule.threshold:
        return None
    prev_age = _age_seconds(previous.fetched_at, previous.last_contact) if previous else None
    return RuleViolation(
        "R1",
        age,
        rule.threshold,
        severity_for(age, rule.threshold),
        f"Dernier contact il y a {age:.0f} s (observation précédente : {_fmt(prev_age)} s), "
        f"seuil {rule.threshold:.0f} s dépassé.",
        prev_age,
    )


def check_r2(current, previous, rule: RuleConfig) -> RuleViolation | None:
    age = _age_seconds(current.fetched_at, current.time_position)
    if age is None or age <= rule.threshold:
        return None
    prev_age = _age_seconds(previous.fetched_at, previous.time_position) if previous else None
    return RuleViolation(
        "R2",
        age,
        rule.threshold,
        severity_for(age, rule.threshold),
        f"Position vieille de {age:.0f} s (observation précédente : {_fmt(prev_age)} s), "
        f"seuil {rule.threshold:.0f} s dépassé.",
        prev_age,
    )


def check_r3(current, previous, rule: RuleConfig) -> RuleViolation | None:
    if not comparable(current, previous):
        return None
    if current.baro_altitude is None or previous.baro_altitude is None:
        return None
    delta = abs(current.baro_altitude - previous.baro_altitude)
    if delta <= rule.threshold:
        return None
    gap = (current.fetched_at - previous.fetched_at).total_seconds()
    return RuleViolation(
        "R3",
        delta,
        rule.threshold,
        severity_for(delta, rule.threshold),
        f"Altitude passée de {previous.baro_altitude:.0f} m à {current.baro_altitude:.0f} m "
        f"en {gap:.0f} s (écart {delta:.0f} m, seuil {rule.threshold:.0f} m).",
        previous.baro_altitude,
    )


def check_r4(current, previous, rule: RuleConfig) -> RuleViolation | None:
    if not comparable(current, previous):
        return None
    if current.velocity is None or previous.velocity is None:
        return None
    delta = abs(current.velocity - previous.velocity)
    if delta <= rule.threshold:
        return None
    gap = (current.fetched_at - previous.fetched_at).total_seconds()
    return RuleViolation(
        "R4",
        delta,
        rule.threshold,
        severity_for(delta, rule.threshold),
        f"Vitesse passée de {previous.velocity:.0f} m/s à {current.velocity:.0f} m/s "
        f"en {gap:.0f} s (écart {delta:.0f} m/s, seuil {rule.threshold:.0f} m/s).",
        previous.velocity,
    )


def check_r5(current, previous, rule: RuleConfig) -> RuleViolation | None:
    if not comparable(current, previous):
        return None
    if current.heading is None or previous.heading is None:
        return None
    delta = heading_delta(current.heading, previous.heading)
    if delta <= rule.threshold:
        return None
    gap = (current.fetched_at - previous.fetched_at).total_seconds()
    return RuleViolation(
        "R5",
        delta,
        rule.threshold,
        severity_for(delta, rule.threshold),
        f"Cap passé de {previous.heading:.0f}° à {current.heading:.0f}° en {gap:.0f} s "
        f"(changement {delta:.0f}°, seuil {rule.threshold:.0f}°).",
        previous.heading,
    )


CHECKS = {"R1": check_r1, "R2": check_r2, "R3": check_r3, "R4": check_r4, "R5": check_r5}


def default_rule_configs() -> dict[str, RuleConfig]:
    return {
        code: RuleConfig(code, spec["threshold"], True, spec["unit"])
        for code, spec in DEFAULT_RULES.items()
    }


def evaluate(
    current: ObservationData,
    previous: ObservationData | None,
    rules: Mapping[str, RuleConfig] | None = None,
) -> list[RuleViolation]:
    """Evaluate every enabled rule on the current observation."""
    rules = rules if rules is not None else default_rule_configs()
    violations = []
    for code, check in CHECKS.items():
        rule = rules.get(code)
        if rule is None or not rule.enabled:
            continue
        violation = check(current, previous, rule)
        if violation is not None:
            violations.append(violation)
    return violations
