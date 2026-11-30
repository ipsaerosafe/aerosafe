"""Data ingestion endpoints (supervisor only)."""

from pathlib import Path
from typing import Any, Self

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.config import FRANCE_BBOX, get_settings
from app.database import get_db
from app.deps import require_supervisor
from app.models import User
from app.services import dataset, opensky, simulator
from app.services.ingest import ingest_batch

router = APIRouter(prefix="/ingest", tags=["ingest"])


class OpenSkyIn(BaseModel):
    """Bounding box queried on OpenSky (metropolitan France by default)."""

    lamin: float = Field(FRANCE_BBOX[0], ge=-90, le=90)
    lomin: float = Field(FRANCE_BBOX[1], ge=-180, le=180)
    lamax: float = Field(FRANCE_BBOX[2], ge=-90, le=90)
    lomax: float = Field(FRANCE_BBOX[3], ge=-180, le=180)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        """Check that each minimum is below its maximum.

        Returns:
            The validated model.

        Raises:
            ValueError: if the bounding box is empty or inverted.
        """
        if self.lamin >= self.lamax or self.lomin >= self.lomax:
            raise ValueError("lamin doit être < lamax et lomin < lomax")
        return self


class SimulateIn(BaseModel):
    """Parameters of a simulated traffic run.

    Attributes:
        aircraft: number of simulated aircraft.
        steps: number of observations per aircraft.
        interval: seconds between two observations.
        anomaly_rate: probability of injecting an anomaly at each step.
        seed: random seed, for reproducible runs.
    """

    aircraft: int = Field(12, ge=1, le=200)
    steps: int = Field(30, ge=2, le=500)
    interval: int = Field(30, ge=1, le=600)
    anomaly_rate: float = Field(0.12, ge=0, le=1)
    seed: int | None = None


class DatasetIn(BaseModel):
    """Parameters of an OpenSky dataset import.

    Attributes:
        max_rows: maximum number of rows read from the file.
        path: file name inside the data folder; the configured dataset
            file when omitted.
    """

    max_rows: int = Field(200_000, ge=1, le=5_000_000)
    # File name inside the data folder (data/ by default), never an
    # arbitrary server path.
    path: str | None = None


@router.post("/opensky")
def ingest_opensky(
    payload: OpenSkyIn | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_supervisor),
) -> dict[str, Any]:
    """Fetch live state vectors from OpenSky and ingest them.

    Args:
        payload: bounding box; metropolitan France when omitted.
        db: database session.
        _: authenticated supervisor (only checks the role).

    Returns:
        The source name and the ingestion counters.

    Raises:
        HTTPException: 502 if the OpenSky API call fails.
    """
    p = payload or OpenSkyIn()
    try:
        states = opensky.fetch_states((p.lamin, p.lomin, p.lamax, p.lomax))
    except opensky.OpenSkyError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"source": "opensky", **ingest_batch(db, states).as_dict()}


@router.post("/simulate")
def ingest_simulate(
    payload: SimulateIn | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_supervisor),
) -> dict[str, Any]:
    """Generate simulated traffic and ingest it.

    Args:
        payload: simulation parameters; defaults when omitted.
        db: database session.
        _: authenticated supervisor (only checks the role).

    Returns:
        The source name and the ingestion counters.
    """
    p = payload or SimulateIn()
    observations = simulator.simulate(
        p.aircraft, p.steps, p.interval, p.anomaly_rate, p.seed
    )
    return {"source": "simulation", **ingest_batch(db, observations).as_dict()}


@router.post("/dataset")
def ingest_dataset(
    payload: DatasetIn | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_supervisor),
) -> dict[str, Any]:
    """Import a downloaded OpenSky dataset file.

    Args:
        payload: import parameters; defaults when omitted.
        db: database session.
        _: authenticated supervisor (only checks the role).

    Returns:
        The source name, the file name and the import counters.

    Raises:
        HTTPException: 400 if the path leaves the data folder, 404 if the
            file does not exist.
    """
    p = payload or DatasetIn()
    settings = get_settings()
    data_dir = Path(settings.data_dir).resolve()
    path = (data_dir / (p.path or settings.dataset_file)).resolve()
    if not path.is_relative_to(data_dir):
        raise HTTPException(
            400, "Le fichier doit se trouver dans le dossier de données."
        )
    if not path.is_file():
        raise HTTPException(
            404,
            f"Jeu de données introuvable ({path.name}). Lancez d'abord "
            "`python scripts/download_dataset.py`.",
        )
    result = dataset.load_dataset(db, path, p.max_rows)
    return {"source": "opensky-dataset", "file": path.name, **result.as_dict()}
