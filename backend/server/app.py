from __future__ import annotations

import json
import logging
from typing import Any

import asyncio

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from backend.ai.factory import AIEngineFactory
from backend.config import HOST, PORT
from backend.services.agent_service import SinglePromptAgent
from backend.services.annotation_service import AnnotationService
from backend.services.pipeline_service import PipelineService

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(title="AUTOLABEL Backend", version="0.3.0")
    factory = AIEngineFactory()
    pipeline_service = PipelineService(factory)
    agent = SinglePromptAgent(factory, pipeline_service)
    annotations = AnnotationService()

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
                streamed = await _dispatch(factory, pipeline_service, agent, annotations, raw, websocket)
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
    annotations: AnnotationService,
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

    if command == "load_dataset":
        return annotations.load_dataset(str(payload["output_dir"]))

    if command == "get_image_annotations":
        return annotations.get_image_annotations(
            str(payload["output_dir"]),
            str(payload["file_name"]),
        )

    if command == "update_annotation":
        return annotations.update_annotation(
            str(payload["output_dir"]),
            int(payload["annotation_id"]),
            polygon_norm=list(payload["polygon_norm"]) if payload.get("polygon_norm") else None,
            polygon_parts=[
                [float(v) for v in part]
                for part in payload.get("polygon_parts") or []
            ]
            if payload.get("polygon_parts")
            else None,
            bbox_norm=list(payload["bbox_norm"]) if payload.get("bbox_norm") else None,
            export_formats=list(payload.get("export_formats") or ["yolo"]),
        )

    if command == "create_annotation":
        return annotations.create_annotation(
            str(payload["output_dir"]),
            str(payload["file_name"]),
            label=str(payload.get("label") or "object"),
            bbox_norm=[float(v) for v in payload["bbox_norm"]],
            category_id=int(payload["category_id"]) if payload.get("category_id") is not None else None,
            polygon_norm=[float(v) for v in payload["polygon_norm"]]
            if payload.get("polygon_norm")
            else None,
            polygon_parts=[
                [float(v) for v in part]
                for part in payload.get("polygon_parts") or []
            ]
            if payload.get("polygon_parts")
            else None,
            export_formats=list(payload.get("export_formats") or ["yolo"]),
        )

    if command == "create_brush_mask":
        return annotations.create_brush_mask(
            str(payload["output_dir"]),
            str(payload["file_name"]),
            label=str(payload.get("label") or "object"),
            strokes=[list(stroke) for stroke in payload.get("strokes") or []],
            brush_radius=int(payload.get("brush_radius") or 18),
            category_id=int(payload["category_id"]) if payload.get("category_id") is not None else None,
            export_formats=list(payload.get("export_formats") or ["yolo"]),
        )

    if command == "erase_brush_mask":
        return annotations.erase_brush_mask(
            str(payload["output_dir"]),
            str(payload["file_name"]),
            strokes=[list(stroke) for stroke in payload.get("strokes") or []],
            brush_radius=int(payload.get("brush_radius") or 18),
            export_formats=list(payload.get("export_formats") or ["yolo"]),
        )

    if command == "sam_point_mask":
        if payload.get("engine_config"):
            factory.update_config(payload["engine_config"])

        def _run_sam_point() -> dict[str, Any]:
            sam = factory.get_sam2()
            return annotations.create_sam_point_mask(
                str(payload["output_dir"]),
                str(payload["file_name"]),
                sam_handle=sam,
                x=float(payload["x"]),
                y=float(payload["y"]),
                label=str(payload.get("label") or "object"),
                category_id=int(payload["category_id"])
                if payload.get("category_id") is not None
                else None,
                export_formats=list(payload.get("export_formats") or ["yolo"]),
            )

        try:
            return await asyncio.to_thread(_run_sam_point)
        except Exception as exc:
            logger.exception("SAM point mask failed")
            return {"type": "error", "message": str(exc)}

    if command == "set_annotation_mode":
        return annotations.set_dataset_mode(
            str(payload["output_dir"]),
            str(payload["annotation_mode"]),
        )

    if command == "add_category":
        try:
            return annotations.add_category(
                str(payload["output_dir"]),
                str(payload.get("name") or ""),
            )
        except ValueError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "delete_annotation":
        return annotations.delete_annotation(
            str(payload["output_dir"]),
            int(payload["annotation_id"]),
            export_formats=list(payload.get("export_formats") or ["yolo"]),
        )

    return {"type": "error", "message": f"Unknown command: {command}"}
