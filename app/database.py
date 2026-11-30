"""SQLAlchemy engine and session management."""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Declarative base class shared by every ORM model of the app."""


def _make_engine(url: str) -> Engine:
    """Create the SQLAlchemy engine suited to the database backend.

    SQLite connections are shared between FastAPI worker threads, so the
    same-thread check is disabled; other backends get `pool_pre_ping` to
    recover from connections dropped by the server.

    Args:
        url: SQLAlchemy database URL.

    Returns:
        The configured engine.
    """
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url, pool_pre_ping=True)


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(
    bind=engine, autoflush=True, expire_on_commit=False
)


def get_db() -> Iterator[Session]:
    """Provide a database session for one request (FastAPI dependency).

    The session is always closed once the request is done, even when the
    handler raises.

    Yields:
        An open SQLAlchemy session.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
