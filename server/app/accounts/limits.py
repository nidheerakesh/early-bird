"""How often something may be tried, and how much may be sent."""

from collections.abc import Callable
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute

from app import ratelimit

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR


def _per_address(name: str, request: Request, email: str, limits: tuple[int, int, int]) -> None:
    """Limit a caller, a caller with one address, and one address whoever calls.

    One caller always runs out before the address does. Otherwise anyone could stop another
    person from signing in or getting a code just by using up that person's tries.
    The caller's own limit is high because a whole campus can share one network address.
    """
    caller = ratelimit.client_address(request)
    by_caller, by_pair, by_address = limits
    ratelimit.check(f"{name}:caller:{caller}", by_caller, HOUR)
    ratelimit.check(f"{name}:pair:{caller}:{email}", by_pair, HOUR)
    ratelimit.check(f"{name}:address:{email}", by_address, HOUR)


def signing_in(request: Request, email: str) -> None:
    _per_address("signin", request, email, (300, 30, 120))


def sending_code(request: Request, email: str) -> None:
    _per_address("send", request, email, (100, 5, 12))
    # Fewer codes a day also means fewer guesses a day at a six-digit code.
    ratelimit.check(f"send:day:{email}", 30, DAY)


def trying_code(request: Request, email: str) -> None:
    _per_address("code", request, email, (200, 10, 30))


def own_account(name: str, user_id: UUID, limit: int = 10) -> None:
    ratelimit.check(f"{name}:user:{user_id}", limit, HOUR)


def body_limit(max_bytes: Callable[[], int], message: str) -> type[APIRoute]:
    """A route class that stops reading a request once it is larger than ``max_bytes()``.

    The framework reads the whole request, to disk if need be, before a route or its sign-in
    check runs. Its own size limit answers without a sentence the app can show.
    """

    class LimitedRoute(APIRoute):
        def get_route_handler(self):
            handle = super().get_route_handler()

            async def limited(request: Request):
                allowed = max_bytes()
                declared = request.headers.get("content-length", "")
                if declared.isdecimal() and int(declared) > allowed:
                    raise HTTPException(413, message)
                receive, received = request.receive, 0

                async def counted():
                    nonlocal received
                    part = await receive()
                    received += len(part.get("body", b""))
                    if received > allowed:
                        raise HTTPException(413, message)
                    return part

                return await handle(Request(request.scope, counted))

            return limited

    return LimitedRoute
