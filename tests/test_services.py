"""Unit tests of the services: password hashing, simulator, anomaly AI."""

from datetime import timedelta

from app.domain.observation import ObservationData
from app.models import utcnow
from app.security import hash_password, verify_password
from app.services import anomaly
from app.services.simulator import simulate


def test_password_hashing():
    h = hash_password("secret", iterations=1000)
    assert h.startswith("pbkdf2_sha256$1000$") and "secret" not in h
    assert verify_password("secret", h) and not verify_password("other", h)
    assert not verify_password("secret", "garbage") and not verify_password(
        "x", "md5$1$a$b"
    )


def test_simulator_is_deterministic_and_complete():
    a = simulate(3, 10, 30, 0.3, seed=1)
    b = simulate(3, 10, 30, 0.3, seed=1)
    assert [o.icao24 for o in a] == [o.icao24 for o in b] and len(a) == 30
    assert all(o.latitude and o.longitude for o in a)


def _series(n=40, spike_at=None):
    t = utcnow()
    out = []
    for i in range(n):
        alt = 10000.0 + (4000 if i == spike_at else 0)
        out.append(
            ObservationData(
                icao24="aaaaaa",
                fetched_at=t + timedelta(seconds=30 * i),
                time_position=t + timedelta(seconds=30 * i - 2),
                last_contact=t + timedelta(seconds=30 * i - 2),
                baro_altitude=alt + (i % 3) * 10,
                velocity=220.0 + (i % 2),
                heading=90.0 + (i % 4),
            )
        )
    return out


def test_anomaly_scores_spike_higher_than_normal():
    rows = anomaly.feature_matrix(_series(40, spike_at=20))
    model = anomaly.fit(rows)
    scores = [anomaly.score(model, r)[0] for r in rows]
    assert scores[20] >= anomaly.ANOMALY_THRESHOLD and anomaly.is_anomaly(
        scores[20]
    )
    assert (
        max(s for i, s in enumerate(scores) if i not in (20, 21))
        < anomaly.ANOMALY_THRESHOLD
    )
    assert anomaly.score(model, rows[20])[1] == "d_altitude"
    assert all(0 <= s <= 1 for s in scores)


def test_anomaly_fit_empty():
    model = anomaly.fit([])
    assert model.n_samples == 0
    assert anomaly.score(model, dict.fromkeys(anomaly.FEATURES, 0.0))[0] == 0
