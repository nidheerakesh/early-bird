"""In-memory rate limits. The API runs as one process, so no shared store is needed."""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from app.config import get_settings

_hits: dict[str, deque[float]] = defaultdict(deque)
_forget_at: dict[str, float] = {}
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
        _forget_at[key] = current + seconds
        if len(_hits) > 10_000:
            for stale in [k for k in _hits if _forget_at.get(k, 0) <= current]:
                del _hits[stale]
                _forget_at.pop(stale, None)


def limit(name: str, limit: int, seconds: int):
    """Dependency that limits one route per caller address."""

    def dependency(request: Request) -> None:
        check(f"{name}:{client_address(request)}", limit, seconds)

    return dependency


def reset() -> None:
    """For tests."""
    with _lock:
        _hits.clear()
        _forget_at.clear()
