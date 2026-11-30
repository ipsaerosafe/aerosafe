"""Fallback: poll the live OpenSky API to build a local history.

  python scripts/poll_opensky.py --minutes 10 --interval 15

Use this when no bulk dataset can be downloaded. Data comes from the live
OpenSky API.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal  # noqa: E402
from app.main import seed  # noqa: E402
from app.services import opensky  # noqa: E402
from app.services.ingest import ingest_batch  # noqa: E402


def main() -> int:
    """Poll OpenSky until the deadline, ingesting each snapshot.

    Returns:
        Process exit code: 0, or 1 after 5 failed polls in a row.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument(
        "--interval", type=int, default=15, help="secondes entre deux requêtes"
    )
    args = parser.parse_args()
    seed()
    deadline = time.time() + args.minutes * 60
    failures = 0
    while time.time() < deadline:
        try:
            states = opensky.fetch_states()
            with SessionLocal() as db:
                print(
                    time.strftime("%H:%M:%S"),
                    ingest_batch(db, states).as_dict(),
                    flush=True,
                )
            failures = 0
        except opensky.OpenSkyError as exc:
            failures += 1
            print(f"Échec ({failures}) : {exc}", file=sys.stderr, flush=True)
            if failures >= 5:
                return 1
        time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())
