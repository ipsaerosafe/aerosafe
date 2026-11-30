"""AeroSafe FastAPI application.

Builds the app, mounts the API routers and the static front end, seeds the
database at startup and optionally runs the OpenSky auto-ingest loop.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.domain.regles import regles_par_defaut
from app.models import ROLE_SUPERVISOR, ROLE_USER, Rule, User
from app.routers import aircraft, alerts, auth, dashboard, ingest, rules
from app.security import hash_password
from app.services import opensky
from app.services.ingest import ingest_batch

logger = logging.getLogger("aerosafe")
STATIC_DIR = Path(__file__).parent / "static"


def seed() -> None:
    """Create tables, default rules and default accounts.

    Idempotent: existing rules and accounts are left untouched, so a
    supervisor's threshold changes survive a restart.
    """
    settings = get_settings()
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        existing = {r.code for r in db.scalars(select(Rule))}
        for regle in regles_par_defaut():
            if regle.code not in existing:
                db.add(
                    Rule(
                        code=regle.code,
                        name=regle.nom,
                        description=regle.description,
                        threshold=regle.seuil,
                        unit=regle.unite,
                        enabled=True,
                    )
                )
        accounts = [
            (
                settings.seed_supervisor_username,
                settings.seed_supervisor_password,
                ROLE_SUPERVISOR,
            ),
            (
                settings.seed_user_username,
                settings.seed_user_password,
                ROLE_USER,
            ),
        ]
        for username, password, role in accounts:
            if (
                db.scalar(select(User).where(User.username == username))
                is None
            ):
                db.add(
                    User(
                        username=username,
                        password_hash=hash_password(password),
                        role=role,
                    )
                )
        db.commit()


async def _auto_ingest_loop(interval: int) -> None:
    """Poll OpenSky and ingest the states forever, every `interval` seconds.

    Blocking network and database work runs in a thread so the event loop
    keeps serving requests. Errors are logged, never raised: one failed
    poll must not stop the loop.

    Args:
        interval: delay between two polls, in seconds.
    """
    while True:
        try:
            states = await asyncio.to_thread(opensky.fetch_states)
            with SessionLocal() as db:
                result = await asyncio.to_thread(ingest_batch, db, states)
            logger.info("auto-ingest: %s", result.as_dict())
        except opensky.OpenSkyError as exc:
            logger.warning("auto-ingest skipped: %s", exc)
        except Exception:
            logger.exception("auto-ingest failed")
        await asyncio.sleep(interval)


def warn_if_insecure() -> list[str]:
    """Log a warning for demo secrets left in a production deployment.

    Returns:
        The problems found (in French, as shown to the operator); empty
        outside production or when the secrets were changed.
    """
    settings = get_settings()
    if settings.environment != "production":
        return []
    problems = []
    if (
        settings.secret_key.startswith("change-me")
        or len(settings.secret_key) < 32
    ):
        problems.append("SECRET_KEY est la valeur par défaut ou trop courte")
    if settings.seed_supervisor_password == "supervisor123":
        problems.append(
            "le mot de passe du superviseur de démonstration "
            "n'a pas été changé"
        )
    for problem in problems:
        logger.warning(
            "Production : %s. À changer dans .env avant tout déploiement.",
            problem,
        )
    return problems


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Run startup and shutdown tasks around the application's life.

    Startup checks the secrets, seeds the database and starts the
    auto-ingest task if enabled; shutdown cancels that task.

    Args:
        _: the FastAPI application (unused).

    Yields:
        Control to FastAPI while the application is serving requests.
    """
    warn_if_insecure()
    seed()
    settings = get_settings()
    task = None
    if settings.auto_ingest:
        task = asyncio.create_task(
            _auto_ingest_loop(settings.auto_ingest_interval)
        )
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="AeroSafe",
    description=(
        "Surveillance et analyse intelligente des données aéronautiques "
        "(OpenSky Network)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

api = APIRouter(prefix="/api")
for module in (auth, aircraft, alerts, rules, dashboard, ingest):
    api.include_router(module.router)


@api.get("/config", tags=["config"])
def public_config() -> dict[str, str | None]:
    """Return the client-side settings.

    The Cesium ion token is a public browser token by design.

    Returns:
        A mapping with the Cesium ion token, or None when not configured.
    """
    return {"cesium_ion_token": get_settings().cesium_ion_token or None}


@api.get("/health", tags=["health"])
def health() -> dict[str, str]:
    """Check that the application and its database answer.

    Returns:
        The status, application name and version.
    """
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok", "app": "AeroSafe", "version": app.version}


app.include_router(api)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    """Serve the single-page front end.

    Returns:
        The `index.html` file of the static directory.
    """
    return FileResponse(STATIC_DIR / "index.html")
