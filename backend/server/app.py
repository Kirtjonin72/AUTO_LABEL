from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket
from pydantic import BaseModel, Field

from backend.config import HOST, PORT
from backend.server.service_container import ServiceContainer
from backend.server.ws_handlers import dispatch_command

logger = logging.getLogger(__name__)


class MiningContactPayload(BaseModel):
    email: str = Field(min_length=3, max_length=320)


def create_app() -> FastAPI:
    app = FastAPI(title="AUTOLABEL Backend", version="0.4.0")
    services = ServiceContainer()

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
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/settings/mining-contact")
    async def get_mining_contact() -> dict[str, Any]:
        from backend.services.mining_contact import get_mining_contact as read_contact

        return read_contact()

    @app.post("/settings/mining-contact")
    async def set_mining_contact(payload: MiningContactPayload) -> dict[str, Any]:
        from backend.services.mining_contact import set_mining_contact as save_contact

        try:
            return save_contact(str(payload.email))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        from fastapi import WebSocketDisconnect

        await websocket.accept()
        logger.info("WebSocket client connected")

        try:
            while True:
                raw = await websocket.receive_text()
                response = await dispatch_command(raw, services, websocket)
                if response is not None:
                    await websocket.send_text(json.dumps(response))
        except WebSocketDisconnect:
            logger.info("WebSocket client disconnected")

    return app
