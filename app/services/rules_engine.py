"""AeroSafe business rules R1-R5.

Pure functions: no database access. Each rule compares the current observation
with the previous observation of the same aircraft and returns a violation
or None.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

MAX_GAP_SECONDS = (
    15 * 60
)  # R3-R5 only compare observations less than 15 min apart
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
        "description": "Écart d'altitude barométrique trop important entre "
        "deux observations consécutives (< 15 min).",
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
        "description": "Changement de cap trop important entre deux "
        "observations consécutives (< 15 min), calcul circulaire.",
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


def comparable(
    current: ObservationData, previous: ObservationData | None
) -> bool:
    """True if the variation rules R3-R5 can compare both observations."""
    if previous is None:
        return False
    gap = (current.fetched_at - previous.fetched_at).total_seconds()
    if not 0 < gap < MAX_GAP_SECONDS:
        return False
    # Taxiing aircraft legitimately turn and accelerate: no in-flight
    # variation rules.
    return not (current.on_ground and previous.on_ground)


def _fmt(value: float | None) -> str:
    return "n/d" if value is None else f"{value:.0f}"


# Message templates, filled with str.format() when a rule is triggered.
R1_MESSAGE = (
    "Dernier contact il y a {value:.0f} s "
    "(observation précédente : {prev} s), seuil {threshold:.0f} s dépassé."
)
R2_MESSAGE = (
    "Position vieille de {value:.0f} s "
    "(observation précédente : {prev} s), seuil {threshold:.0f} s dépassé."
)
R3_MESSAGE = (
    "Altitude passée de {before:.0f} m à {after:.0f} m en {gap:.0f} s "
    "(écart {value:.0f} m, seuil {threshold:.0f} m)."
)
R4_MESSAGE = (
    "Vitesse passée de {before:.0f} m/s à {after:.0f} m/s en {gap:.0f} s "
    "(écart {value:.0f} m/s, seuil {threshold:.0f} m/s)."
)
R5_MESSAGE = (
    "Cap passé de {before:.0f}° à {after:.0f}° en {gap:.0f} s "
    "(changement {value:.0f}°, seuil {threshold:.0f}°)."
)


def _age_rule(
    code, field, message, current, previous, rule
) -> RuleViolation | None:
    """R1/R2: the timestamp `field` is too old at observation time."""
    age = _age_seconds(current.fetched_at, getattr(current, field))
    if age is None or age <= rule.threshold:
        return None
    prev_age = (
        _age_seconds(previous.fetched_at, getattr(previous, field))
        if previous
        else None
    )
    text = message.format(
        value=age, prev=_fmt(prev_age), threshold=rule.threshold
    )
    return RuleViolation(
        code,
        age,
        rule.threshold,
        severity_for(age, rule.threshold),
        text,
        prev_age,
    )


def _variation_rule(
    code, field, message, current, previous, rule
) -> RuleViolation | None:
    """R3/R4/R5: `field` changed too much between two observations."""
    if not comparable(current, previous):
        return None
    before, after = getattr(previous, field), getattr(current, field)
    if before is None or after is None:
        return None
    # Headings are circular: 350° -> 10° is a 20° turn, not 340°.
    delta = (
        heading_delta(after, before)
        if field == "heading"
        else abs(after - before)
    )
    if delta <= rule.threshold:
        return None
    gap = (current.fetched_at - previous.fetched_at).total_seconds()
    text = message.format(
        before=before,
        after=after,
        gap=gap,
        value=delta,
        threshold=rule.threshold,
    )
    return RuleViolation(
        code,
        delta,
        rule.threshold,
        severity_for(delta, rule.threshold),
        text,
        before,
    )


def check_r1(current, previous, rule: RuleConfig) -> RuleViolation | None:
    return _age_rule("R1", "last_contact", R1_MESSAGE, current, previous, rule)


def check_r2(current, previous, rule: RuleConfig) -> RuleViolation | None:
    return _age_rule(
        "R2", "time_position", R2_MESSAGE, current, previous, rule
    )


def check_r3(current, previous, rule: RuleConfig) -> RuleViolation | None:
    return _variation_rule(
        "R3", "baro_altitude", R3_MESSAGE, current, previous, rule
    )


def check_r4(current, previous, rule: RuleConfig) -> RuleViolation | None:
    return _variation_rule(
        "R4", "velocity", R4_MESSAGE, current, previous, rule
    )


def check_r5(current, previous, rule: RuleConfig) -> RuleViolation | None:
    return _variation_rule(
        "R5", "heading", R5_MESSAGE, current, previous, rule
    )


CHECKS = {
    "R1": check_r1,
    "R2": check_r2,
    "R3": check_r3,
    "R4": check_r4,
    "R5": check_r5,
}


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
