"""Download a sample of the OpenSky Network open state-vector dataset.

Source: OpenSky public data samples (S3, no account needed), URL pattern
  https://s3.opensky-network.org/data-samples/states/
  <date>/<hour>/states_<date>-<hour>.csv.tar
Each .tar wraps a single `states_<date>-<hour>.csv.gz` (about 140 MB for
one hour). Browse: https://opensky-network.org/data/datasets

Only the first `--max-mb` megabytes of the archive are downloaded by
default: the CSV is gzip-compressed and chronologically ordered, so a
truncated stream still yields thousands of valid rows.
Output: data/opensky_states_sample.csv.gz
"""

import argparse
import gzip
import sys
import zlib
from pathlib import Path

import httpx

BASE = "https://s3.opensky-network.org/data-samples/states"
TAR_BLOCK = 512


def build_url(date: str, hour: int) -> str:
    """URL of one hour of the OpenSky state-vector samples.

    Args:
        date: day in ISO format, e.g. "2022-06-27".
        hour: hour of the day, 0 to 23 (UTC).

    Returns:
        The .csv.tar URL on the OpenSky S3 bucket.
    """
    return f"{BASE}/{date}/{hour:02d}/states_{date}-{hour:02d}.csv.tar"


def download(url: str, dest: Path, max_mb: float) -> int:
    """Stream the tar and write its gzip CSV member to `dest`.

    The tar header is skipped and the member is decompressed on the fly,
    so only `max_mb` megabytes are ever downloaded.

    Args:
        url: archive URL (see build_url).
        dest: output .csv.gz file.
        max_mb: download limit in megabytes.

    Returns:
        Number of bytes of CSV written.
    """
    limit = int(max_mb * 1024 * 1024)
    written = 0
    with (
        httpx.stream(
            "GET", url, timeout=60, follow_redirects=True
        ) as response,
        gzip.open(dest, "wb") as out,
    ):
        response.raise_for_status()
        inflater = zlib.decompressobj(wbits=31)  # gzip container
        received, header_skipped, buffer = 0, False, b""
        for chunk in response.iter_bytes(1 << 16):
            received += len(chunk)
            buffer += chunk
            if not header_skipped:
                if len(buffer) < TAR_BLOCK:
                    continue
                buffer = buffer[
                    TAR_BLOCK:
                ]  # tar header of the single .csv.gz member
                header_skipped = True
            try:
                data = inflater.decompress(buffer)
            except zlib.error as exc:
                raise SystemExit(f"Archive illisible : {exc}") from exc
            buffer = b""
            out.write(data)
            written += len(data)
            if received // (1 << 22) != (received - len(chunk)) // (1 << 22):
                print(
                    f"  {received / 1e6:5.1f} MB reçus -> "
                    f"{written / 1e6:6.1f} MB de CSV"
                )
            if received >= limit:
                break
        # drop a possibly truncated last line
    return written


def trim_last_partial_line(path: Path) -> None:
    """Drop the partial last line left by a truncated download.

    Args:
        path: gzip CSV file, rewritten in place.
    """
    tmp = path.with_suffix(".tmp")
    with gzip.open(path, "rb") as src, gzip.open(tmp, "wb") as dst:
        previous = None
        try:
            for line in src:
                if previous is not None:
                    dst.write(previous)
                previous = line
        except (EOFError, zlib.error):
            pass
    tmp.replace(path)


def main() -> int:
    """Parse the command line, download and trim the sample.

    Returns:
        Process exit code (0 on success).
    """
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--date",
        default="2022-06-27",
        help="jour disponible (défaut : 2022-06-27)",
    )
    parser.add_argument(
        "--hour", type=int, default=12, help="heure UTC 0-23 (défaut : 12)"
    )
    parser.add_argument(
        "--max-mb",
        type=float,
        default=25,
        help="Mo d'archive à télécharger (défaut : 25)",
    )
    parser.add_argument(
        "--output", default="data/opensky_states_sample.csv.gz"
    )
    args = parser.parse_args()

    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = build_url(args.date, args.hour)
    print(f"Téléchargement : {url}")
    try:
        written = download(url, dest, args.max_mb)
    except (httpx.HTTPError, OSError) as exc:
        print(
            f"ÉCHEC du téléchargement ({type(exc).__name__}: {exc}).",
            file=sys.stderr,
        )
        print(
            "Repli : `python scripts/poll_opensky.py --minutes 10` (API live) "
            "ou le simulateur (POST /api/ingest/simulate).",
            file=sys.stderr,
        )
        dest.unlink(missing_ok=True)
        return 1
    trim_last_partial_line(dest)
    print(
        f"OK : {dest} ({dest.stat().st_size / 1e6:.1f} Mo gzip, "
        f"{written / 1e6:.0f} Mo de CSV)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
