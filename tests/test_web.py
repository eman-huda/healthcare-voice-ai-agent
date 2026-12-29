import pytest
from fastapi.testclient import TestClient

from web import server
from web.samples import SAMPLES

client = TestClient(server.app)
KEYS = {"LIVEKIT_URL": "wss://x.livekit.cloud", "LIVEKIT_API_KEY": "key", "LIVEKIT_API_SECRET": "s" * 32}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    server._recent.clear()
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)


def test_page_works_without_keys():
    assert client.get("/").status_code == 200
    assert client.get("/api/start").json()["live"] is False
    assert client.post("/api/call").status_code == 503


def test_call_token_and_limit(monkeypatch):
    for name, value in KEYS.items():
        monkeypatch.setenv(name, value)
    for _ in range(server.CALLS_PER_HOUR):
        answer = client.post("/api/call")
        assert answer.status_code == 200 and answer.json()["token"]
    assert client.post("/api/call").status_code == 429


@pytest.mark.parametrize(
    "sample, expected, never",
    [("new", "requested", "emergency"), ("move", "moved", "emergency"), ("medicine", "note", "requested"), ("emergency", "emergency", "requested")],
)
def test_samples_end_as_promised(sample, expected, never):
    kinds = [e["type"] for e in client.get(f"/api/samples/{sample}").json()]
    assert expected in kinds and never not in kinds


def test_unknown_sample():
    assert len(SAMPLES) == 4
    assert client.get("/api/samples/nope").status_code == 404
