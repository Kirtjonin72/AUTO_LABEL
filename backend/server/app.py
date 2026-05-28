from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from backend.config import HOST, PORT
from backend.server.service_container import ServiceContainer
from backend.server.ws_handlers import dispatch_command

logger = logging.getLogger(__name__)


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
                "websocket": f"ws://{HOST}:{PORT}/ws",
            },
        }

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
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
