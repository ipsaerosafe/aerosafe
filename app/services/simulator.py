"""Synthetic traffic generator with injected anomalies. Works fully offline.

Data produced here is SIMULATED and is never presented as coming from OpenSky.
"""

import math
import random
from datetime import timedelta

from app.domain.observation import ObservationData
from app.models import utcnow

COUNTRIES = [
    "France",
    "Germany",
    "Spain",
    "Italy",
    "United Kingdom",
    "Switzerland",
]
PREFIXES = ["AFR", "DLH", "IBE", "EZY", "RYR", "BAW", "SWR", "VLG"]
# Rough bounding box around metropolitan France (lat, lon)
LAT_RANGE = (43.0, 50.0)
LON_RANGE = (-3.0, 7.0)
EARTH_M_PER_DEG = 111_000.0


def simulate(
    n_aircraft: int = 12,
    steps: int = 30,
    interval: int = 30,
    anomaly_rate: float = 0.12,
    seed: int | None = None,
) -> list[ObservationData]:
    """Generate `steps` observations per aircraft, ending now.

    Each step may inject one anomaly (altitude jump, speed jump, heading
    change, stale contact, stale position) with probability `anomaly_rate`.

    Args:
        n_aircraft: number of simulated aircraft.
        steps: observations per aircraft.
        interval: seconds between two observations of an aircraft.
        anomaly_rate: probability of injecting an anomaly at each step.
        seed: random seed, for reproducible traffic.

    Returns:
        The observations, grouped by aircraft in chronological order.
    """
    rng = random.Random(seed)
    end = utcnow().replace(microsecond=0)
    start = end - timedelta(seconds=interval * (steps - 1))
    result: list[ObservationData] = []

    for _ in range(n_aircraft):
        icao24 = f"{rng.randrange(0x100000, 0xFFFFFF):06x}"
        callsign = f"{rng.choice(PREFIXES)}{rng.randint(100, 9999)}"
        country = rng.choice(COUNTRIES)
        lat = rng.uniform(*LAT_RANGE)
        lon = rng.uniform(*LON_RANGE)
        heading = rng.uniform(0, 360)
        speed = rng.uniform(180, 250)
        altitude = rng.uniform(7000, 11500)

        for step in range(steps):
            fetched_at = start + timedelta(seconds=interval * step)
            contact_age, position_age = rng.uniform(0, 4), rng.uniform(0, 6)

            # Smooth natural evolution
            heading = (heading + rng.uniform(-2, 2)) % 360
            speed = max(120.0, speed + rng.uniform(-3, 3))
            altitude = max(500.0, altitude + rng.uniform(-60, 60))

            if step > 0 and rng.random() < anomaly_rate:
                kind = rng.choice(
                    ["altitude", "speed", "heading", "contact", "position"]
                )
                if kind == "altitude":
                    altitude += rng.choice([-1, 1]) * rng.uniform(1200, 3600)
                elif kind == "speed":
                    speed = max(
                        100.0,
                        speed + rng.choice([-1, 1]) * rng.uniform(60, 170),
                    )
                elif kind == "heading":
                    heading = (
                        heading + rng.choice([-1, 1]) * rng.uniform(60, 150)
                    ) % 360
                elif kind == "contact":
                    contact_age = rng.uniform(70, 200)
                else:
                    position_age = rng.uniform(70, 200)

            # Move along the heading (equirectangular approximation)
            distance = speed * interval
            lat += distance * math.cos(math.radians(heading)) / EARTH_M_PER_DEG
            lon += (
                distance
                * math.sin(math.radians(heading))
                / (EARTH_M_PER_DEG * max(0.2, math.cos(math.radians(lat))))
            )

            result.append(
                ObservationData(
                    icao24=icao24,
                    callsign=callsign,
                    origin_country=country,
                    fetched_at=fetched_at,
                    time_position=fetched_at - timedelta(seconds=position_age),
                    last_contact=fetched_at - timedelta(seconds=contact_age),
                    longitude=round(lon, 5),
                    latitude=round(lat, 5),
                    baro_altitude=round(altitude, 1),
                    velocity=round(speed, 1),
                    heading=round(heading, 1),
                    vertical_rate=round(rng.uniform(-2, 2), 1),
                    on_ground=False,
                )
            )
    return result
