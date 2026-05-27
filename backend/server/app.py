from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from backend.ai.factory import AIEngineFactory
from backend.config import HOST, PORT
from backend.server.ws_handlers import (
    handle_annotation_command,
    handle_engine_command,
    handle_preload_sam,
    handle_project_command,
    handle_sam_point_mask,
    handle_streaming_command,
)
from backend.services.agent_service import GlobalMiningAgent
from backend.services.annotation_service import AnnotationService
from backend.services.pipeline_service import PipelineService
from backend.services.project_service import ProjectService

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(title="AUTOLABEL Backend", version="0.4.0")
    factory = AIEngineFactory()
    pipeline_service = PipelineService(factory)
    agent = GlobalMiningAgent(factory, pipeline_service)
    annotations = AnnotationService()
    projects = ProjectService()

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
                response = await _dispatch(
                    raw,
                    factory=factory,
                    pipeline_service=pipeline_service,
                    agent=agent,
                    annotations=annotations,
                    projects=projects,
                    websocket=websocket,
                )
                if response is not None:
                    await websocket.send_text(json.dumps(response))
        except WebSocketDisconnect:
            logger.info("WebSocket client disconnected")

    return app


async def _dispatch(
    raw: str,
    *,
    factory: AIEngineFactory,
    pipeline_service: PipelineService,
    agent: GlobalMiningAgent,
    annotations: AnnotationService,
    projects: ProjectService,
    websocket: WebSocket,
) -> dict[str, Any] | None:
    try:
        message = json.loads(raw)
    except json.JSONDecodeError:
        return {"type": "error", "message": "Invalid JSON payload"}

    command = message.get("command")
    payload = message.get("payload", {})

    response = handle_engine_command(command, payload, factory)
    if response is not None:
        return response

    response = handle_project_command(command, payload, projects, annotations)
    if response is not None:
        return response

    if await handle_streaming_command(
        command, payload, pipeline_service, agent, websocket
    ):
        return None

    response = handle_annotation_command(command, payload, annotations)
    if response is not None:
        return response

    if command == "sam_point_mask":
        return await handle_sam_point_mask(payload, annotations, factory)

    if command == "preload_sam":
        return await handle_preload_sam(payload, factory)

    return {"type": "error", "message": f"Unknown command: {command}"}
