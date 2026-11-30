"""Unsupervised statistical anomaly detector (AI bonus).

Features are computed between consecutive observations of one aircraft:
|d altitude|, |d speed|, heading delta, contact age, position age.
Robust statistics (median / MAD) are fitted on the history; the score is the
largest robust z-score squashed into [0, 1]. An observation is anomalous if
score >= 0.5.

sklearn's IsolationForest is a drop-in replacement: fit it on `feature_matrix`
and use `-score_samples` normalised to [0, 1] instead of `score`.
"""

import statistics
from dataclasses import dataclass

from app.domain.observation import (
    ObservationData,
    ecart_cap,
    sont_comparables,
)

FEATURES = (
    "d_altitude",
    "d_speed",
    "d_heading",
    "contact_age",
    "position_age",
)
ANOMALY_THRESHOLD = 0.5
Z_HALF = 3.5  # robust z-score mapped to a 0.5 score
MAD_SCALE = 1.4826  # makes MAD comparable to a standard deviation
MIN_SCALE = {
    "d_altitude": 50.0,
    "d_speed": 5.0,
    "d_heading": 5.0,
    "contact_age": 5.0,
    "position_age": 5.0,
}


def features(
    current: ObservationData, previous: ObservationData | None
) -> dict[str, float]:
    """Compute the feature vector of an observation.

    Deltas are only computed when `previous` is comparable (in order, less
    than 15 minutes apart, not both on the ground); otherwise they stay
    at 0.

    Args:
        current: observation to describe.
        previous: preceding observation of the same aircraft, if any.

    Returns:
        One value per name in FEATURES; missing values default to 0.
    """
    f = dict.fromkeys(FEATURES, 0.0)
    if current.last_contact is not None:
        f["contact_age"] = (
            current.fetched_at - current.last_contact
        ).total_seconds()
    if current.time_position is not None:
        f["position_age"] = (
            current.fetched_at - current.time_position
        ).total_seconds()
    if sont_comparables(current, previous):
        if (
            current.baro_altitude is not None
            and previous.baro_altitude is not None
        ):
            f["d_altitude"] = abs(
                current.baro_altitude - previous.baro_altitude
            )
        if current.velocity is not None and previous.velocity is not None:
            f["d_speed"] = abs(current.velocity - previous.velocity)
        if current.heading is not None and previous.heading is not None:
            f["d_heading"] = ecart_cap(current.heading, previous.heading)
    return f


def feature_matrix(
    observations: list[ObservationData],
) -> list[dict[str, float]]:
    """Compute the features of one aircraft's observations.

    Args:
        observations: observations of a single aircraft, in chronological
            order.

    Returns:
        One feature vector per observation, in the same order.
    """
    rows, previous = [], None
    for obs in observations:
        rows.append(features(obs, previous))
        previous = obs
    return rows


@dataclass
class FittedModel:
    """Robust statistics fitted on a history of feature vectors.

    Attributes:
        medians: median of each feature.
        scales: scaled MAD of each feature, floored by MIN_SCALE.
        n_samples: number of feature vectors used for the fit.
    """

    medians: dict[str, float]
    scales: dict[str, float]
    n_samples: int


def fit(rows: list[dict[str, float]]) -> FittedModel:
    """Fit the detector: median and MAD of each feature.

    The scale is floored by MIN_SCALE so that a very regular history does
    not turn tiny variations into anomalies.

    Args:
        rows: feature vectors, as returned by `feature_matrix`.

    Returns:
        The fitted model; with no rows, medians are 0 and scales minimal.
    """
    medians, scales = {}, {}
    for name in FEATURES:
        values = [r[name] for r in rows]
        if not values:
            medians[name], scales[name] = 0.0, MIN_SCALE[name]
            continue
        med = statistics.median(values)
        mad = statistics.median(abs(v - med) for v in values) * MAD_SCALE
        medians[name] = med
        scales[name] = max(mad, MIN_SCALE[name])
    return FittedModel(medians, scales, len(rows))


def score(
    model: FittedModel, row: dict[str, float]
) -> tuple[float, str | None]:
    """Score a feature vector against a fitted model.

    Only values above the median count: a feature lower than usual is not
    suspicious.

    Args:
        model: fitted model.
        row: feature vector to score.

    Returns:
        A tuple (score in [0, 1], name of the most anomalous feature, or
        None when no feature is above its median).
    """
    best_z, best_name = 0.0, None
    for name in FEATURES:
        z = max(0.0, (row[name] - model.medians[name]) / model.scales[name])
        if z > best_z:
            best_z, best_name = z, name
    return best_z / (best_z + Z_HALF), best_name


def is_anomaly(value: float) -> bool:
    """Tell whether an anomaly score reaches ANOMALY_THRESHOLD.

    Args:
        value: score returned by `score`.

    Returns:
        True if the observation is considered anomalous.
    """
    return value >= ANOMALY_THRESHOLD
