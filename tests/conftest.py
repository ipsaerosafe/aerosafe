"""Test fixtures.

The temporary SQLite database is configured BEFORE the app is imported.
"""

import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="aerosafe-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SECRET_KEY"] = "test-secret-key-test-secret-key-0123"
os.environ["PASSWORD_HASH_ITERATIONS"] = "1000"
os.environ["AUTO_INGEST"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app, seed  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    seed()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _login(client, username, password):
    r = client.post(
        "/api/auth/login", data={"username": username, "password": password}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def sup(client):
    return _login(client, "supervisor", "supervisor123")


@pytest.fixture
def usr(client):
    return _login(client, "user", "user123")
