from __future__ import annotations

import json
import logging
from typing import Any

import asyncio

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from backend.ai.factory import AIEngineFactory
from backend.config import HOST, PORT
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
                streamed = await _dispatch(
                    factory,
                    pipeline_service,
                    agent,
                    annotations,
                    projects,
                    raw,
                    websocket,
                )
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
    agent: GlobalMiningAgent,
    annotations: AnnotationService,
    projects: ProjectService,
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

    if command == "update_engine_config":
        config = factory.update_config(payload)
        return {"type": "engine_config_updated", "data": config.to_dict()}

    if command == "list_projects":
        return projects.list_projects()

    if command == "create_project":
        try:
            return projects.create_project(
                name=str(payload.get("name") or ""),
                images_dir=payload.get("images_dir"),
                export_dir=payload.get("export_dir"),
                annotation_mode=str(payload.get("annotation_mode") or "bbox"),
            )
        except (KeyError, ValueError, FileNotFoundError) as exc:
            return {"type": "error", "message": str(exc)}

    if command == "update_project":
        try:
            return projects.update_project(
                str(payload["project_id"]),
                name=payload.get("name"),
                images_dir=payload.get("images_dir"),
                export_dir=payload.get("export_dir"),
            )
        except (KeyError, ValueError, FileNotFoundError) as exc:
            return {"type": "error", "message": str(exc)}

    if command == "get_project":
        try:
            return projects.get_project(str(payload["project_id"]))
        except FileNotFoundError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "delete_project":
        try:
            return projects.delete_project(str(payload["project_id"]))
        except FileNotFoundError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "refresh_project_cover":
        try:
            project = projects.refresh_cover(str(payload["project_id"]))
            return {"type": "project_updated", "project": project}
        except FileNotFoundError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "run_pipeline":
        async for event in pipeline_service.run(payload):
            await websocket.send_text(json.dumps(event))
        return None

    if command == "run_agent":
        async for event in agent.run(payload):
            await websocket.send_text(json.dumps(event))
        return None

    if command == "load_dataset":
        try:
            return annotations.load_dataset(payload)
        except FileNotFoundError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "get_image_annotations":
        return annotations.get_image_annotations(payload)

    if command == "update_annotation":
        return annotations.update_annotation(payload)

    if command == "create_annotation":
        return annotations.create_annotation(payload)

    if command == "create_brush_mask":
        return annotations.create_brush_mask(payload)

    if command == "erase_brush_mask":
        return annotations.erase_brush_mask(payload)

    if command == "sam_point_mask":
        if payload.get("engine_config"):
            factory.update_config(payload["engine_config"])

        def _run_sam_point() -> dict[str, Any]:
            return annotations.create_sam_point_mask(payload, factory=factory)

        try:
            return await asyncio.to_thread(_run_sam_point)
        except Exception as exc:
            logger.exception("SAM point mask failed")
            return {"type": "error", "message": str(exc)}

    if command == "add_category":
        try:
            return annotations.add_category(payload)
        except ValueError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "delete_annotation":
        return annotations.delete_annotation(payload)

    if command == "sync_exports":
        return annotations.sync_exports(payload)

    return {"type": "error", "message": f"Unknown command: {command}"}
