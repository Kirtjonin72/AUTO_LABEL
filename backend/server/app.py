from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from backend.ai.factory import AIEngineFactory
from backend.config import HOST, PORT
from backend.services.agent_service import SinglePromptAgent
from backend.services.pipeline_service import PipelineService

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(title="AUTOLABEL Backend", version="0.3.0")
    factory = AIEngineFactory()
    pipeline_service = PipelineService(factory)
    agent = SinglePromptAgent(factory, pipeline_service)

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "name": "AUTOLABEL Backend",
            "version": "0.3.0",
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
                streamed = await _dispatch(factory, pipeline_service, agent, raw, websocket)
                if streamed is not None:
                    await websocket.send_text(json.dumps(streamed))
        except WebSocketDisconnect:
            logger.info("WebSocket client disconnected")
        finally:
            factory.offload_all()

    return app


async def _dispatch(
    factory: AIEngineFactory,
    pipeline_service: PipelineService,
    agent: SinglePromptAgent,
    raw: str,
    websocket: WebSocket,
) -> dict[str, Any] | None:
    try:
        message = json.loads(raw)
    except json.JSONDecodeError:
        return {"type": "error", "message": "Invalid JSON payload"}

    command = message.get("command")
    payload = message.get("payload", {})

    if command == "ping":
        return {"type": "pong"}

    if command == "get_status":
        return {"type": "status", "data": factory.status()}

    if command == "update_engine_config":
        config = factory.update_config(payload)
        return {"type": "engine_config_updated", "data": config.to_dict()}

    if command == "load_detection_model":
        handle = factory.get_florence()
        return {"type": "model_loaded", "model": "florence", "id": handle.spec.id}

    if command == "load_segmentation_model":
        handle = factory.get_sam2()
        return {"type": "model_loaded", "model": "sam2", "id": handle.spec.id}

    if command == "offload_models":
        factory.offload_all()
        return {"type": "models_offloaded", "data": factory.status()}

    if command == "run_pipeline":
        async for event in pipeline_service.run(payload):
            await websocket.send_text(json.dumps(event))
        return None

    if command == "run_agent":
        async for event in agent.run(payload):
            await websocket.send_text(json.dumps(event))
        return None

    return {"type": "error", "message": f"Unknown command: {command}"}
