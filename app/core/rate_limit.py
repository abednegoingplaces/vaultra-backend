"""
Simple in-memory rate limiting.

Each limit counts requests per client IP in a sliding time window. It lives in
the app's memory, which is fine for a single server (one Render instance). If
Vaultra ever runs on several servers, move the counts to Redis instead.

Usage in a router:

    @router.post("/login", dependencies=[Depends(RateLimit("login", 10, 60))])
"""

import logging
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request, status

from app.core.config import settings

logger = logging.getLogger("vaultra.rate_limit")

_MAX_KEYS = 10_000  # stop memory growing without limit

_hits: dict[str, deque] = defaultdict(deque)
_lock = Lock()


def reset_rate_limits() -> None:
    """Clear every counter (used by the tests)."""
    with _lock:
        _hits.clear()


def client_ip(request: Request) -> str:
    """
    The caller's IP address.

    Clients can send their own X-Forwarded-For header, so the LEFT side of it
    can't be trusted. Proxies append to the right, so we count
    TRUSTED_PROXY_HOPS entries from the right end.
    """
    peer = request.client.host if request.client else "unknown"
    hops = settings.TRUSTED_PROXY_HOPS
    if hops <= 0:
        return peer
    parts = [
        p.strip()
        for p in request.headers.get("x-forwarded-for", "").split(",")
        if p.strip()
    ]
    return parts[-hops] if len(parts) >= hops else peer


def _prune(now: float, window: int) -> None:
    """Drop counters that have no recent hits."""
    for key in [k for k, hits in _hits.items() if not hits or now - hits[-1] > window]:
        del _hits[key]


class RateLimit:
    """FastAPI dependency: allow `max_requests` per `window_seconds` per IP."""

    def __init__(self, name: str, max_requests: int, window_seconds: int):
        self.name = name
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    def __call__(self, request: Request) -> None:
        key = f"{self.name}:{client_ip(request)}"
        now = time.monotonic()

        with _lock:
            if len(_hits) > _MAX_KEYS:
                _prune(now, 3600)
            hits = _hits[key]
            while hits and now - hits[0] > self.window_seconds:
                hits.popleft()
            if len(hits) >= self.max_requests:
                retry_after = int(self.window_seconds - (now - hits[0])) + 1
                xff = request.headers.get("x-forwarded-for", "")
                logger.warning(
                    "rate limited: %s ip=%s xff_entries=%d",
                    self.name, client_ip(request), len([p for p in xff.split(",") if p.strip()]),
                )
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many requests. Try again in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)},
                )
            hits.append(now)
