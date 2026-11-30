"""Stream an OpenSky state-vector CSV (.csv / .csv.gz) into the database.

Rows go through the same ingest pipeline as live data (fetched_at =
snapshot time of the row), so the rules engine generates alerts. Uses
DATABASE_URL (PostgreSQL or SQLite).

  python scripts/load_dataset.py --max-rows 200000
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import seed  # noqa: E402
from app.services.dataset import load_dataset  # noqa: E402


def main() -> int:
    """Parse the command line and load the CSV into the database.

    Returns:
        Process exit code (0 on success, 1 if the file is missing).
    """
    settings = get_settings()
    default_path = Path(settings.data_dir) / settings.dataset_file
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("path", nargs="?", default=str(default_path))
    parser.add_argument(
        "--max-rows", type=int, default=200_000, help="défaut : 200000"
    )
    args = parser.parse_args()

    path = Path(args.path)
    if not path.is_file():
        print(
            f"Fichier introuvable : {path}. "
            "Lancez d'abord scripts/download_dataset.py",
            file=sys.stderr,
        )
        return 1
    seed()
    started = time.time()
    with SessionLocal() as db:
        result = load_dataset(db, path, args.max_rows)
    print(f"Chargé en {time.time() - started:.1f} s : {result.as_dict()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
