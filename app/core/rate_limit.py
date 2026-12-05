"""
Simple in-memory rate limiting.

Each limit counts requests per client IP in a sliding time window. It lives in
the app's memory, which is fine for a single server (one Render instance). If
Vaultra ever runs on several servers, move the counts to Redis instead.

Usage in a router:

    @router.post("/login", dependencies=[Depends(RateLimit("login", 10, 60))])
"""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request, status

_hits: dict[str, deque] = defaultdict(deque)
_lock = Lock()


def reset_rate_limits() -> None:
    """Clear every counter (used by the tests)."""
    with _lock:
        _hits.clear()


class RateLimit:
    """FastAPI dependency: allow `max_requests` per `window_seconds` per IP."""

    def __init__(self, name: str, max_requests: int, window_seconds: int):
        self.name = name
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    def __call__(self, request: Request) -> None:
        # Render sits behind a proxy, so the real client IP is the first
        # address in X-Forwarded-For.
        forwarded = request.headers.get("x-forwarded-for", "")
        ip = forwarded.split(",")[0].strip() or (
            request.client.host if request.client else "unknown"
        )
        key = f"{self.name}:{ip}"
        now = time.monotonic()

        with _lock:
            hits = _hits[key]
            while hits and now - hits[0] > self.window_seconds:
                hits.popleft()
            if len(hits) >= self.max_requests:
                retry_after = int(self.window_seconds - (now - hits[0])) + 1
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many requests. Try again in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)},
                )
            hits.append(now)
