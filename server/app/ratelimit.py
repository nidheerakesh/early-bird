"""In-memory rate limits. The API runs as one process, so no shared store is needed."""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from app.config import get_settings

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def client_address(request: Request) -> str:
    if get_settings().trusted_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            # The proxy appends the address it saw, so only the last entry can be trusted.
            return forwarded.rsplit(",", 1)[-1].strip()
    return request.client.host if request.client else "unknown"


def check(key: str, limit: int, seconds: int) -> None:
    """Count one hit for ``key`` and raise 429 once there are more than ``limit``."""
    current = time.monotonic()
    with _lock:
        hits = _hits[key]
        while hits and hits[0] <= current - seconds:
            hits.popleft()
        if len(hits) >= limit:
            wait = int(hits[0] + seconds - current) + 1
            raise HTTPException(
                429, "Too many tries. Wait a little and try again.", {"Retry-After": str(wait)}
            )
        hits.append(current)
        if len(_hits) > 10_000:
            for stale in [k for k, v in _hits.items() if not v or v[-1] <= current - 3600]:
                del _hits[stale]


def limit(name: str, limit: int, seconds: int):
    """Dependency that limits one route per caller address."""

    def dependency(request: Request) -> None:
        check(f"{name}:{client_address(request)}", limit, seconds)

    return dependency


def reset() -> None:
    """For tests."""
    with _lock:
        _hits.clear()
