"""The API."""

import logging
import traceback

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import __version__, schemas
from app.accounts.profile_router import router as profile_router
from app.accounts.router import router as accounts_router
from app.alerts.router import router as alerts_router
from app.config import get_settings
from app.openings.router import router as openings_router
from app.scanner.router import router as scanner_router
from app.tracking.router import router as tracking_router

log = logging.getLogger("app")

# A little more than the largest resume with its form. Bodies are read before sign-in is checked,
# so without a limit anyone could fill the server's memory.
MAX_BODY_BYTES = 7 * 1024 * 1024

app = FastAPI(
    title="Openings tracker API",
    version=__version__,
    docs_url=None,
    redoc_url=None,
    max_body_size=MAX_BODY_BYTES,
)
api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> schemas.Health:
    settings = get_settings()
    return schemas.Health(
        name=settings.app_name,
        version=__version__,
        allowed_email_domain=settings.allowed_email_domain,
        alerts_available=bool(settings.alert_mailbox),
    )


for router in (
    accounts_router,
    profile_router,
    openings_router,
    scanner_router,
    tracking_router,
    alerts_router,
):
    api.include_router(router)
app.include_router(api)


@app.exception_handler(RequestValidationError)
def invalid_input(_request: Request, error: RequestValidationError) -> JSONResponse:
    # Without the input itself: it can be a password, or text that cannot be sent back.
    problems = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in error.errors()]
    return JSONResponse({"detail": problems}, status_code=422)


class QuietErrors:
    """Answers unexpected errors itself. The default prints them, with whatever text they quote."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = False

        async def watch(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, watch)
        except Exception as error:
            if scope["type"] != "http":
                raise
            # The type and where it came from, never the message.
            place = traceback.extract_tb(error.__traceback__)[-1]
            route = getattr(scope.get("route"), "path", "unknown route")
            log.error(
                "%s in %s %s, from %s:%s",
                type(error).__name__,
                scope["method"],
                route,
                place.filename,
                place.lineno,
            )
            if not started:
                body = {"detail": "Something went wrong on the server."}
                await JSONResponse(body, status_code=500)(scope, receive, send)


app.add_middleware(QuietErrors)
