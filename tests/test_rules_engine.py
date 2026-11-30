from datetime import datetime, timedelta

import pytest

from app.services.rules_engine import (
    ObservationData,
    RuleConfig,
    default_rule_configs,
    evaluate,
    heading_delta,
    severity_for,
)

T0 = datetime(2026, 1, 1, 12, 0, 0)


def obs(offset=0, **kw):
    t = T0 + timedelta(seconds=offset)
    base = dict(
        icao24="abc123",
        fetched_at=t,
        time_position=t - timedelta(seconds=2),
        last_contact=t - timedelta(seconds=2),
        baro_altitude=10000.0,
        velocity=220.0,
        heading=90.0,
    )
    base.update(kw)
    return ObservationData(**base)


def codes(current, previous=None, rules=None):
    return {v.rule_code for v in evaluate(current, previous, rules)}


def test_no_anomaly():
    assert codes(obs(30), obs(0)) == set()


def test_r1_crossing_and_boundary():
    late = obs(0, last_contact=T0 - timedelta(seconds=61))
    assert codes(late) == {"R1"}
    exact = obs(0, last_contact=T0 - timedelta(seconds=60))
    assert "R1" not in codes(exact)


def test_r2_position_too_old():
    assert codes(obs(0, time_position=T0 - timedelta(seconds=90))) == {"R2"}


def test_r3_altitude_jump():
    v = evaluate(obs(30, baro_altitude=11500.0), obs(0))
    assert [x.rule_code for x in v] == ["R3"]
    assert v[0].observed_value == 1500
    assert "10000" in v[0].message and "11500" in v[0].message


def test_r3_no_alert_below_threshold():
    assert codes(obs(30, baro_altitude=10900.0), obs(0)) == set()


def test_r4_speed_change():
    assert codes(obs(30, velocity=290.0), obs(0)) == {"R4"}


def test_r5_heading_change():
    assert codes(obs(30, heading=150.0), obs(0)) == {"R5"}


def test_heading_wrap_around():
    assert heading_delta(350, 20) == 30
    assert heading_delta(20, 350) == 30
    assert heading_delta(0, 180) == 180
    assert codes(obs(30, heading=20.0), obs(0, heading=350.0)) == set()
    assert codes(obs(30, heading=60.0), obs(0, heading=350.0)) == {
        "R5"
    }  # 70 deg


def test_disabled_rule_is_ignored():
    rules = default_rule_configs()
    rules["R3"] = RuleConfig("R3", 1000.0, enabled=False)
    assert codes(obs(30, baro_altitude=15000.0), obs(0), rules) == set()


def test_custom_threshold():
    rules = default_rule_configs()
    rules["R3"] = RuleConfig("R3", 100.0)
    assert codes(obs(30, baro_altitude=10200.0), obs(0), rules) == {"R3"}


@pytest.mark.parametrize("gap", [15 * 60, 20 * 60])
def test_variation_rules_skip_non_consecutive(gap):
    current = obs(gap, baro_altitude=15000.0, velocity=300.0, heading=200.0)
    assert codes(current, obs(0)) == set()


def test_variation_rules_need_previous():
    assert codes(obs(0, baro_altitude=15000.0)) == set()


def test_variation_rules_skip_out_of_order():
    assert codes(obs(0, baro_altitude=15000.0), obs(30)) == set()


def test_missing_values_do_not_crash():
    assert (
        codes(obs(30, baro_altitude=None, velocity=None, heading=None), obs(0))
        == set()
    )
    assert codes(obs(0, last_contact=None, time_position=None)) == set()


def test_variation_rules_skip_on_ground_taxiing():
    cur = obs(30, heading=200.0, on_ground=True)
    assert codes(cur, obs(0, on_ground=True)) == set()


@pytest.mark.parametrize(
    "value,expected",
    [
        (1000, "medium"),
        (1999, "medium"),
        (2000, "high"),
        (2999, "high"),
        (3000, "critical"),
    ],
)
def test_severity(value, expected):
    assert severity_for(value, 1000) == expected
