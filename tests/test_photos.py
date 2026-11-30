"""Public config endpoint and aircraft photo lookup (Planespotters mocked)."""

import httpx
import pytest

from app.config import get_settings
from app.services import photos


@pytest.fixture(autouse=True)
def clear_photo_cache():
    photos._cache.clear()
    yield
    photos._cache.clear()


def _fake_get(response=None, exc=None, calls=None):
    def get(url, **kwargs):
        if calls is not None:
            calls.append((url, kwargs))
        if exc:
            raise exc
        return response

    return get


def _resp(status, payload=None):
    return httpx.Response(
        status, json=payload, request=httpx.Request("GET", "https://x")
    )


PHOTO = {
    "photos": [
        {
            "thumbnail_large": {"src": "https://t.plnspttrs.net/1.jpg"},
            "photographer": "J. Doe",
            "link": "https://www.planespotters.net/photo/1",
        }
    ]
}


def test_public_config(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "cesium_ion_token", None)
    assert client.get("/api/config").json() == {"cesium_ion_token": None}
    monkeypatch.setattr(get_settings(), "cesium_ion_token", "tok")
    assert client.get("/api/config").json() == {"cesium_ion_token": "tok"}


def test_photo_requires_auth(client):
    assert client.get("/api/aircraft/3c6444/photo").status_code == 401


def test_photo_invalid_icao(client, usr):
    assert (
        client.get("/api/aircraft/zzz/photo", headers=usr).status_code == 422
    )


def test_photo_found_and_cached(client, usr, monkeypatch):
    calls = []
    monkeypatch.setattr(
        httpx, "get", _fake_get(_resp(200, PHOTO), calls=calls)
    )
    monkeypatch.setattr(get_settings(), "photo_api_contact", "ops@example.org")
    for _ in range(2):
        r = client.get("/api/aircraft/3C6444/photo", headers=usr)
        assert r.status_code == 200
        assert r.json() == {
            "available": True,
            "src": "https://t.plnspttrs.net/1.jpg",
            "photographer": "J. Doe",
            "link": "https://www.planespotters.net/photo/1",
        }
    assert len(calls) == 1  # second call served from cache
    url, kwargs = calls[0]
    assert url.endswith("/3c6444")
    assert kwargs["headers"]["User-Agent"] == "AeroSafe/1.0 (ops@example.org)"


@pytest.mark.parametrize(
    "fake",
    [
        _fake_get(_resp(200, {"photos": []})),
        _fake_get(
            _resp(
                200,
                {"photos": [{"thumbnail": {"src": "http://insecure/1.jpg"}}]},
            )
        ),
        _fake_get(_resp(500)),
        _fake_get(exc=httpx.ConnectError("down")),
    ],
    ids=["none", "non-https", "http-500", "network"],
)
def test_photo_unavailable_never_fails(client, usr, monkeypatch, fake):
    monkeypatch.setattr(httpx, "get", fake)
    r = client.get("/api/aircraft/3c6444/photo", headers=usr)
    assert r.status_code == 200
    assert r.json()["available"] is False
