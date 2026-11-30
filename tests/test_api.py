"""Integration tests of the HTTP API (FastAPI TestClient, SQLite)."""

import csv
import gzip
from datetime import timedelta

import httpx
import pytest

from app.config import get_settings
from app.domain.observation import ObservationData
from app.models import Alert, utcnow
from app.services import opensky
from app.services.ingest import ingest_batch

SIM = {
    "aircraft": 10,
    "steps": 30,
    "interval": 30,
    "anomaly_rate": 0.2,
    "seed": 42,
}


def test_health_is_public(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


@pytest.mark.parametrize(
    "path",
    [
        "/api/aircraft",
        "/api/alerts",
        "/api/rules",
        "/api/dashboard/summary",
        "/api/auth/me",
    ],
)
def test_authentication_required(client, path):
    assert client.get(path).status_code == 401


def test_invalid_token_rejected(client):
    r = client.get(
        "/api/aircraft", headers={"Authorization": "Bearer garbage"}
    )
    assert r.status_code == 401


def test_login_and_me(client, sup):
    r = client.get("/api/auth/me", headers=sup)
    assert r.json()["role"] == "superviseur"


def test_login_wrong_password(client):
    r = client.post(
        "/api/auth/login", data={"username": "user", "password": "nope"}
    )
    assert r.status_code == 401


def test_register_always_creates_utilisateur(client):
    r = client.post(
        "/api/auth/register",
        json={
            "username": "newbie",
            "password": "secret1",
            "role": "superviseur",
        },
    )
    assert r.status_code == 201 and r.json()["role"] == "utilisateur"
    tok = client.post(
        "/api/auth/login", data={"username": "newbie", "password": "secret1"}
    )
    assert tok.json()["role"] == "utilisateur"


def test_register_duplicate_and_validation(client):
    assert (
        client.post(
            "/api/auth/register",
            json={"username": "user", "password": "abcdef"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/auth/register", json={"username": "x", "password": "abcdef"}
        ).status_code
        == 422
    )


def test_role_separation_403(client, usr, sup):
    client.post("/api/ingest/simulate", json=SIM, headers=sup)
    alert_id = client.get("/api/alerts", headers=sup).json()[0]["id"]
    assert client.get("/api/dashboard/summary", headers=usr).status_code == 403
    assert (
        client.get("/api/dashboard/ai-comparison", headers=usr).status_code
        == 403
    )
    assert (
        client.put(
            "/api/rules/R1", json={"threshold": 10}, headers=usr
        ).status_code
        == 403
    )
    assert client.post("/api/ingest/simulate", headers=usr).status_code == 403
    assert client.post("/api/ingest/opensky", headers=usr).status_code == 403
    assert client.post("/api/ingest/dataset", headers=usr).status_code == 403
    r = client.patch(
        f"/api/alerts/{alert_id}", json={"status": "acknowledged"}, headers=usr
    )
    assert r.status_code == 403
    # ...but read access works
    assert client.get("/api/alerts", headers=usr).status_code == 200
    assert client.get("/api/rules", headers=usr).status_code == 200


def test_full_flow(client, sup, usr):
    r = client.post("/api/ingest/simulate", json=SIM, headers=sup)
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "simulation"
    assert (
        body["observations"] == 300
        and body["aircraft"] == 10
        and body["alerts"] > 0
    )

    aircraft = client.get("/api/aircraft", headers=usr).json()
    assert len(aircraft) == 10
    assert aircraft[0]["last_observation"] is not None
    target = max(aircraft, key=lambda a: a["alert_count"])
    assert target["alert_count"] > 0

    by_callsign = client.get(
        "/api/aircraft", params={"q": target["callsign"][:4]}, headers=usr
    )
    assert target["icao24"] in [a["icao24"] for a in by_callsign.json()]
    by_icao = client.get(
        "/api/aircraft", params={"q": target["icao24"]}, headers=usr
    ).json()
    assert [a["icao24"] for a in by_icao] == [target["icao24"]]
    assert (
        client.get("/api/aircraft", params={"q": "zzzzzz"}, headers=usr).json()
        == []
    )

    detail = client.get(
        f"/api/aircraft/{target['icao24']}", headers=usr
    ).json()
    assert detail["callsign"] == target["callsign"]
    assert client.get("/api/aircraft/ffffff", headers=usr).status_code == 404

    obs = client.get(
        f"/api/aircraft/{target['icao24']}/observations", headers=usr
    ).json()
    assert len(obs) == 30

    traj = client.get(
        f"/api/aircraft/{target['icao24']}/trajectory", headers=usr
    ).json()
    stats = traj["stats"]
    assert len(traj["points"]) == 30
    assert stats["duration_s"] == 29 * 30
    assert stats["distance_km"] > 0
    assert (
        stats["altitude_min"] <= stats["altitude_avg"] <= stats["altitude_max"]
    )
    assert stats["speed_avg"] <= stats["speed_max"]
    assert stats["alert_observation_ids"]
    assert all(
        p["alert"]
        for p in traj["points"]
        if p["id"] in stats["alert_observation_ids"]
    )

    alerts = client.get("/api/alerts", headers=usr).json()
    assert len({a["rule_code"] for a in alerts}) >= 3
    mine = client.get(
        "/api/alerts", params={"icao24": target["icao24"]}, headers=usr
    ).json()
    assert len(mine) == target["alert_count"]
    first = alerts[0]
    assert first["message"] and first["status"] == "open"
    filtered = client.get(
        "/api/alerts", params={"rule": first["rule_code"]}, headers=usr
    ).json()
    assert filtered and all(
        a["rule_code"] == first["rule_code"] for a in filtered
    )
    sev = client.get(
        "/api/alerts", params={"severity": first["severity"]}, headers=usr
    ).json()
    assert all(a["severity"] == first["severity"] for a in sev)

    r = client.patch(
        f"/api/alerts/{first['id']}",
        json={"status": "acknowledged"},
        headers=sup,
    )
    assert r.status_code == 200 and r.json()["status"] == "acknowledged"
    acked = client.get(
        "/api/alerts", params={"status": "acknowledged"}, headers=usr
    ).json()
    assert [a["id"] for a in acked] == [first["id"]]
    assert (
        client.patch(
            "/api/alerts/999999", json={"status": "open"}, headers=sup
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/alerts/{first['id']}", json={"status": "bogus"}, headers=sup
        ).status_code
        == 422
    )
    reopened = client.patch(
        f"/api/alerts/{first['id']}", json={"status": "open"}, headers=sup
    )
    assert reopened.json()["status"] == "open"

    summary = client.get("/api/dashboard/summary", headers=sup).json()
    assert summary["totals"]["aircraft"] == 10
    assert summary["totals"]["observations"] == 300
    assert summary["totals"]["alerts"] == len(
        client.get("/api/alerts?limit=2000", headers=sup).json()
    )
    assert sum(summary["by_rule"].values()) == summary["totals"]["alerts"]
    assert sum(summary["by_severity"].values()) == summary["totals"]["alerts"]
    assert sum(summary["by_status"].values()) == summary["totals"]["alerts"]
    assert (
        sum(b["count"] for b in summary["timeline"])
        == summary["totals"]["alerts"]
    )
    assert 1 <= len(summary["top_aircraft"]) <= 5
    counts = [t["alerts"] for t in summary["top_aircraft"]]
    assert counts == sorted(counts, reverse=True)
    assert len(summary["latest_alerts"]) == 10


def _crafted(db_session, altitude_jump):
    t = utcnow().replace(microsecond=0)

    def make(offset: int, altitude: float) -> ObservationData:
        instant = t + timedelta(seconds=offset)
        return ObservationData(
            icao24="c0ffee",
            callsign="TEST1",
            fetched_at=instant,
            time_position=instant - timedelta(seconds=1),
            last_contact=instant - timedelta(seconds=1),
            longitude=2.0,
            latitude=48.0,
            baro_altitude=altitude,
            velocity=200.0,
            heading=90.0,
        )

    return ingest_batch(
        db_session, [make(0, 10000.0), make(30, 10000.0 + altitude_jump)]
    )


def test_changing_threshold_changes_detection(client, sup, db):
    assert _crafted(db, 500.0).alerts == 0
    r = client.put("/api/rules/R3", json={"threshold": 300}, headers=sup)
    assert r.status_code == 200 and r.json()["threshold"] == 300
    db.query(Alert).delete()
    from app.models import Observation

    db.query(Observation).delete()
    db.commit()
    result = _crafted(db, 500.0)
    assert result.alerts_by_rule == {"R3": 1}
    alert = client.get(
        "/api/alerts", params={"rule": "R3"}, headers=sup
    ).json()[0]
    assert alert["severity"] == "medium" and alert["threshold"] == 300


def test_disabled_rule_via_api_stops_alerts(client, sup, db):
    client.put("/api/rules/R3", json={"enabled": False}, headers=sup)
    assert _crafted(db, 5000.0).alerts == 0
    rules = {
        r["code"]: r for r in client.get("/api/rules", headers=sup).json()
    }
    assert rules["R3"]["enabled"] is False and len(rules) == 5


def test_rule_update_validation(client, sup):
    assert (
        client.put(
            "/api/rules/R9", json={"threshold": 1}, headers=sup
        ).status_code
        == 404
    )
    assert (
        client.put(
            "/api/rules/R1", json={"threshold": -5}, headers=sup
        ).status_code
        == 422
    )


def test_anti_spam_one_alert_per_aircraft_and_rule_per_minute(db):
    t = utcnow().replace(microsecond=0)
    obs = [
        ObservationData(
            icao24="aaa111", fetched_at=t + timedelta(seconds=10 * i),
            last_contact=t + timedelta(seconds=10 * i - 300),
            time_position=t + timedelta(seconds=10 * i - 1),
            longitude=1.0, latitude=1.0,
        )
        for i in range(5)
    ]  # fmt: skip
    result = ingest_batch(db, obs)
    assert result.alerts_by_rule == {"R1": 1}


def test_anomaly_and_ai_comparison(client, sup, usr):
    client.post("/api/ingest/simulate", json=SIM, headers=sup)
    icao = client.get("/api/aircraft", headers=usr).json()[0]["icao24"]
    r = client.get(f"/api/aircraft/{icao}/anomaly", headers=usr)
    assert r.status_code == 200
    body = r.json()
    assert len(body["scores"]) == 30
    assert all(0 <= s["score"] <= 1 for s in body["scores"])
    assert (
        client.get("/api/aircraft/ffffff/anomaly", headers=usr).status_code
        == 404
    )

    cmp = client.get("/api/dashboard/ai-comparison", headers=sup).json()
    assert set(cmp["counts"]) == {"both", "rules_only", "ai_only", "neither"}
    assert sum(cmp["counts"].values()) == cmp["observations"] == 300
    assert cmp["counts"]["both"] > 0


def test_dashboard_empty_db(client, sup):
    s = client.get("/api/dashboard/summary", headers=sup).json()
    assert s["totals"]["alerts"] == 0 and s["timeline"] == []
    assert (
        client.get("/api/dashboard/ai-comparison", headers=sup).json()[
            "observations"
        ]
        == 0
    )


def test_opensky_unreachable_returns_clean_error(client, sup, monkeypatch):
    monkeypatch.setattr(
        get_settings(), "opensky_url", "http://127.0.0.1:1/states"
    )
    r = client.post("/api/ingest/opensky", headers=sup)
    assert r.status_code == 502
    assert "injoignable" in r.json()["detail"]


def _mock_client(handler):
    real = httpx.Client
    return lambda **kw: real(transport=httpx.MockTransport(handler), **kw)


STATE = [
    "4b1805", "SWR123 ", "Switzerland", 1700000000, 1700000001,
    6.1, 46.2, 9000.0, False, 220.0, 90.0, 0.0,
] + [None] * 5  # fmt: skip


def test_opensky_success_with_mock(client, sup, monkeypatch):
    payload = {
        "time": 1700000002,
        "states": [
            STATE,
            ["x", None, "c", None, None, None, None] + [None] * 10,
        ],
    }
    monkeypatch.setattr(
        httpx,
        "Client",
        _mock_client(lambda req: httpx.Response(200, json=payload)),
    )
    r = client.post(
        "/api/ingest/opensky",
        json={"lamin": 45, "lomin": 5, "lamax": 47, "lomax": 7},
        headers=sup,
    )
    assert r.status_code == 200 and r.json()["observations"] == 1
    a = client.get("/api/aircraft/4b1805", headers=sup).json()
    assert a["callsign"] == "SWR123" and a["origin_country"] == "Switzerland"


@pytest.mark.parametrize(
    "status,fragment", [(429, "quota"), (500, "HTTP 500")]
)
def test_opensky_http_errors(client, sup, monkeypatch, status, fragment):
    monkeypatch.setattr(
        httpx, "Client", _mock_client(lambda req: httpx.Response(status))
    )
    r = client.post("/api/ingest/opensky", headers=sup)
    assert r.status_code == 502 and fragment in r.json()["detail"]


def test_opensky_invalid_json(client, sup, monkeypatch):
    monkeypatch.setattr(
        httpx,
        "Client",
        _mock_client(lambda req: httpx.Response(200, text="<html>")),
    )
    assert client.post("/api/ingest/opensky", headers=sup).status_code == 502


def test_opensky_oauth_and_basic_auth(monkeypatch):
    s = get_settings()
    seen = {}

    def handler(req):
        if "token" in str(req.url):
            return httpx.Response(
                200, json={"access_token": "tok", "expires_in": 300}
            )
        seen["auth"] = req.headers.get("authorization")
        return httpx.Response(200, json={"time": 1, "states": []})

    monkeypatch.setattr(httpx, "Client", _mock_client(handler))
    monkeypatch.setattr(s, "opensky_client_id", "id")
    monkeypatch.setattr(s, "opensky_client_secret", "secret")
    opensky._token_cache.update(token=None, expires=0.0)
    assert opensky.fetch_states() == []
    assert seen["auth"] == "Bearer tok"
    monkeypatch.setattr(s, "opensky_client_id", None)
    monkeypatch.setattr(s, "opensky_user", "u")
    monkeypatch.setattr(s, "opensky_password", "p")
    assert opensky.fetch_states() == []
    assert seen["auth"].startswith("Basic ")


HEADER = [
    "time", "icao24", "lat", "lon", "velocity", "heading", "vertrate",
    "callsign", "onground", "alert", "spi", "squawk", "baroaltitude",
    "geoaltitude", "lastposupdate", "lastcontact",
]  # fmt: skip


def test_dataset_ingest_endpoint(client, sup, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path))
    base = 1_700_000_000
    flags = ["false", "false", "false", ""]  # onground, alert, spi, squawk
    rows = [
        [base, "abcdef", 48.0, 2.0, 200, 90, 0, "TST1 ", *flags,
         9000, 9100, base - 1, base - 1],
        [base + 30, "abcdef", 48.1, 2.1, 200, 90, 0, "TST1", *flags,
         9000, 9100, base + 29, base + 29],
        [base + 60, "abcdef", 48.2, 2.2, 200, 90, 0, "TST1", *flags,
         12000, 12100, base + 59, base + 59],
        # invalid ICAO24, then a row without any position
        [base, "bad", 48.0, 2.0, 200, 90, 0, "X", "false", "", "", "",
         9000, 9000, base, base],
        [base, "123456"] + [""] * 14,
    ]  # fmt: skip
    path = tmp_path / "sample.csv.gz"
    with gzip.open(path, "wt", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        w.writerows(rows)
    r = client.post(
        "/api/ingest/dataset",
        json={"max_rows": 100, "path": path.name},
        headers=sup,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["observations"] == 3 and body["alerts_by_rule"] == {"R3": 1}
    capped = client.post(
        "/api/ingest/dataset",
        json={"max_rows": 1, "path": path.name},
        headers=sup,
    )
    assert capped.json()["observations"] == 1
    plain = tmp_path / "plain.csv"
    plain.write_text(gzip.decompress(path.read_bytes()).decode())
    assert (
        client.post(
            "/api/ingest/dataset", json={"path": plain.name}, headers=sup
        ).status_code
        == 200
    )


def test_dataset_missing_file(client, sup):
    r = client.post(
        "/api/ingest/dataset", json={"path": "nonexistent.csv.gz"}, headers=sup
    )
    assert r.status_code == 404 and "download_dataset" in r.json()["detail"]


@pytest.mark.parametrize(
    "path", ["/etc/passwd", "../README.md", "../../etc/hosts"]
)
def test_dataset_path_outside_data_folder_rejected(client, sup, path):
    r = client.post("/api/ingest/dataset", json={"path": path}, headers=sup)
    assert r.status_code == 400


def test_opensky_bbox_must_be_ordered(client, sup):
    bbox = {"lamin": 50, "lomin": -5, "lamax": 41, "lomax": 10}
    assert (
        client.post("/api/ingest/opensky", json=bbox, headers=sup).status_code
        == 422
    )


def test_production_warns_about_demo_secrets(monkeypatch):
    from app.main import warn_if_insecure

    settings = get_settings()
    assert warn_if_insecure() == []  # development: nothing to report
    monkeypatch.setattr(settings, "environment", "production")
    assert (
        len(warn_if_insecure()) == 1
    )  # test SECRET_KEY is long: only the demo password
    monkeypatch.setattr(settings, "secret_key", "change-me-in-production")
    assert len(warn_if_insecure()) == 2
