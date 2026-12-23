"""Serves the demo page, creates call tokens, and plays the sample calls."""

import os
import time
import uuid
from collections import defaultdict, deque
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from livekit import api

from clinic import config
from clinic.book import Book
from clinic.call import Call

from .samples import SAMPLES

STATIC = Path(__file__).parent / "static"
CALLS_PER_HOUR = int(os.getenv("CALLS_PER_HOUR", "6"))

app = FastAPI(title=f"{config.CLINIC_NAME} receptionist", docs_url=None, redoc_url=None)
_recent: dict[str, deque] = defaultdict(deque)


def live_ready() -> bool:
    return all(os.getenv(k) for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"))


def check_rate(address: str) -> None:
    """Keeps one visitor from using up the free minutes. In memory, so it suits a single server."""
    calls, now = _recent[address], time.monotonic()
    while calls and now - calls[0] > 3600:
        calls.popleft()
    if len(calls) >= CALLS_PER_HOUR:
        raise HTTPException(429, "You have reached the call limit for this hour. The sample calls still work.")
    calls.append(now)


@app.get("/")
def page() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/start")
def start() -> dict:
    """What the page needs before any call."""
    book = Book(":memory:")
    try:
        return {
            "live": live_ready(),
            "samples": [{"id": key, "title": title} for key, (title, _) in SAMPLES.items()],
            "snapshot": Call(book).snapshot(),
        }
    finally:
        book.close()


@app.get("/api/samples/{sample_id}")
def sample(sample_id: str) -> list[dict]:
    if sample_id not in SAMPLES:
        raise HTTPException(404, "There is no sample call with that name.")
    return SAMPLES[sample_id][1]()


@app.post("/api/call")
def new_call(request: Request) -> dict:
    if not live_ready():
        raise HTTPException(503, "Live calls are not set up on this server. Play a sample call instead.")
    check_rate(request.client.host if request.client else "unknown")
    room = f"call-{uuid.uuid4().hex[:12]}"
    token = (
        api.AccessToken()
        .with_identity(f"caller-{uuid.uuid4().hex[:8]}")
        .with_ttl(timedelta(minutes=10))
        .with_grants(api.VideoGrants(room_join=True, room=room, can_publish_data=False))
        .to_jwt()
    )
    return {"url": os.environ["LIVEKIT_URL"], "token": token}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
