"""The API."""

import logging

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from app import __version__, schemas
from app.accounts.profile_router import router as profile_router
from app.accounts.router import router as accounts_router
from app.alerts.router import router as alerts_router
from app.config import get_settings
from app.openings.router import router as openings_router
from app.scanner.router import router as scanner_router
from app.tracking.router import router as tracking_router

log = logging.getLogger("app")

app = FastAPI(title="Openings tracker API", version=__version__, docs_url=None, redoc_url=None)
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


@app.exception_handler(Exception)
def unexpected(request: Request, error: Exception) -> JSONResponse:
    # The type and route only: messages can hold what someone typed.
    log.error("%s in %s %s", type(error).__name__, request.method, request.scope.get("path"))
    return JSONResponse({"detail": "Something went wrong on the server."}, status_code=500)
