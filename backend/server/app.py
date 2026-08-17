from __future__ import annotations

import hmac
import json
import logging
import os
import re
from hashlib import sha256
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket
from pydantic import BaseModel, Field

from backend.config import HOST, PORT, WEBSOCKET_MAX_MESSAGE_BYTES
from backend.server.service_container import ServiceContainer
from backend.server.ws_handlers import dispatch_command

logger = logging.getLogger(__name__)

# --- Local authentication for the loopback-only backend ---

TOKEN_ENV = "AUTOLABEL_BACKEND_TOKEN"
TOKEN_HEADER = "X-Autolabel-Token"


def configured_token() -> str:
    token = os.getenv(TOKEN_ENV, "").strip()
    if not token:
        raise RuntimeError(
            f"{TOKEN_ENV} must be set before starting the AUTOLABEL backend"
        )
    return token


def require_http_token(provided: str | None, expected: str) -> None:
    if provided is None or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")


def health_proof(token: str, challenge: str) -> str:
    return hmac.new(
        token.encode("utf-8"),
        challenge.encode("ascii"),
        sha256,
    ).hexdigest()


def websocket_is_authorized(websocket: WebSocket, expected: str) -> bool:
    provided = websocket.headers.get(TOKEN_HEADER)
    return provided is not None and hmac.compare_digest(provided, expected)


def origin_is_allowed(origin: str | None) -> bool:
    """Native desktop clients omit Origin; browser origins must be loopback."""
    if origin is None:
        return True
    try:
        parsed = urlparse(origin)
        port = parsed.port
        return (
            parsed.scheme in {"http", "https"}
            and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            and parsed.username is None
            and parsed.password is None
            and (port is None or 1 <= port <= 65535)
            and parsed.path in {"", "/"}
            and not parsed.params
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


class MiningContactPayload(BaseModel):
    email: str = Field(min_length=3, max_length=320)


def create_app(*, backend_token: str | None = None) -> FastAPI:
    app = FastAPI(title="AUTOLABEL Backend", version="0.4.0")
    services = ServiceContainer()
    expected_token = backend_token or configured_token()

    def authenticate(
        token: str | None = Header(default=None, alias=TOKEN_HEADER),
    ) -> None:
        require_http_token(token, expected_token)

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "name": "AUTOLABEL Backend",
            "version": "0.4.0",
            "endpoints": {
                "health": "/health",
                "mining_contact": "/settings/mining-contact",
                "websocket": f"ws://{HOST}:{PORT}/ws",
            },
        }

    @app.get("/health")
    async def health(
        challenge: str | None = None,
        _: None = Depends(authenticate),
    ) -> dict[str, str]:
        if challenge is None or re.fullmatch(r"[0-9a-f]{64}", challenge) is None:
            raise HTTPException(status_code=400, detail="Invalid health challenge")
        return {
            "status": "ok",
            "challenge": challenge,
            "proof": health_proof(expected_token, challenge),
        }

    @app.get("/settings/mining-contact")
    async def get_mining_contact(_: None = Depends(authenticate)) -> dict[str, Any]:
        from backend.services.mining_contact import get_mining_contact as read_contact

        return read_contact()

    @app.post("/settings/mining-contact")
    async def set_mining_contact(
        payload: MiningContactPayload,
        _: None = Depends(authenticate),
    ) -> dict[str, Any]:
        from backend.services.mining_contact import set_mining_contact as save_contact

        try:
            return save_contact(str(payload.email))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        from fastapi import WebSocketDisconnect

        if not websocket_is_authorized(websocket, expected_token):
            await websocket.close(code=1008, reason="Unauthorized")
            return
        if not origin_is_allowed(websocket.headers.get("origin")):
            await websocket.close(code=1008, reason="Origin not allowed")
            return

        await websocket.accept()
        logger.info("WebSocket client connected")

        try:
            while True:
                raw = await websocket.receive_text()
                if len(raw.encode("utf-8")) > WEBSOCKET_MAX_MESSAGE_BYTES:
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "error",
                                "code": "MESSAGE_TOO_LARGE",
                                "message": "WebSocket message exceeds the size limit.",
                            }
                        )
                    )
                    continue
                try:
                    response = await dispatch_command(raw, services, websocket)
                except Exception:
                    logger.exception("Unhandled WebSocket command failure")
                    request_id: str | None = None
                    try:
                        parsed = json.loads(raw)
                        if isinstance(parsed, dict) and isinstance(
                            parsed.get("request_id"), str
                        ):
                            request_id = parsed["request_id"]
                    except (json.JSONDecodeError, TypeError):
                        pass
                    response = {
                        "type": "error",
                        "code": "INTERNAL_ERROR",
                        "message": "The backend could not complete the request.",
                        **({"request_id": request_id} if request_id else {}),
                    }
                if response is not None:
                    await websocket.send_text(json.dumps(response))
        except WebSocketDisconnect:
            logger.info("WebSocket client disconnected")

    return app
