"""Stands in for the API in tests/stack, to see what Caddy lets through to it."""

import os

import uvicorn
from app.ratelimit import client_address
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse

app = FastAPI()


@app.get("/api/address")
def address(request: Request) -> PlainTextResponse:
    """The address the app would count tries for."""
    return PlainTextResponse(client_address(request))


@app.post("/api/size")
async def size(request: Request) -> PlainTextResponse:
    """How much of a request arrived. The real API has limits of its own, which would hide Caddy's."""
    return PlainTextResponse(str(len(await request.body())))


uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("API_PORT", "8000")), proxy_headers=False)
