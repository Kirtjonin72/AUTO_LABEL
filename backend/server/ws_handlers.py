"""WebSocket command handlers grouped by domain."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

from backend.ai.factory import AIEngineFactory
from backend.retrieval.registry import list_retrieval_sources_metadata, missing_sources_message
from backend.services.agent_service import GlobalMiningAgent
from backend.services.annotation_service import AnnotationService
from backend.services.pipeline_service import PipelineService
from backend.utils.ai_executor import run_in_ai_thread
from backend.services.project_service import ProjectService

logger = logging.getLogger(__name__)


def handle_engine_command(
    command: str,
    payload: dict[str, Any],
    factory: AIEngineFactory,
) -> dict[str, Any] | None:
    if command == "ping":
        return {"type": "pong"}

    if command == "update_engine_config":
        config = factory.update_config(payload)
        return {"type": "engine_config_updated", "data": config.to_dict()}

    if command == "list_retrieval_sources":
        sources = list_retrieval_sources_metadata()
        response: dict[str, Any] = {
            "type": "retrieval_sources",
            "sources": sources,
        }
        if not sources:
            response["message"] = missing_sources_message()
        return response

    return None


def handle_project_command(
    command: str,
    payload: dict[str, Any],
    projects: ProjectService,
    annotations: AnnotationService | None = None,
) -> dict[str, Any] | None:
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
            kwargs: dict[str, Any] = {
                "name": payload.get("name"),
                "images_dir": payload.get("images_dir"),
                "export_dir": payload.get("export_dir"),
            }
            if "cover_image_path" in payload:
                kwargs["cover_image_path"] = payload.get("cover_image_path")
            if payload.get("reset_cover"):
                kwargs["reset_cover"] = True
            return projects.update_project(str(payload["project_id"]), **kwargs)
        except (KeyError, ValueError, FileNotFoundError) as exc:
            return {"type": "error", "message": str(exc)}

    if command == "delete_project":
        try:
            project_id = str(payload["project_id"])
            if annotations is not None:
                annotations.release_project(project_id, projects)
            return projects.delete_project(project_id)
        except (FileNotFoundError, OSError) as exc:
            return {"type": "error", "message": str(exc)}

    return None


async def handle_streaming_command(
    command: str,
    payload: dict[str, Any],
    pipeline_service: PipelineService,
    agent: GlobalMiningAgent,
    websocket: WebSocket,
) -> bool:
    """Returns True when the command was handled (response streamed on socket)."""
    if command == "run_pipeline":
        async for event in pipeline_service.run(payload):
            await websocket.send_text(json.dumps(event))
        return True

    if command == "run_agent":
        try:
            async for event in agent.run(payload):
                await websocket.send_text(json.dumps(event))
        except Exception as exc:
            logger.exception("run_agent failed")
            await websocket.send_text(
                json.dumps({"type": "error", "message": f"Agent crashed: {exc}"})
            )
        return True

    return False


def handle_annotation_command(
    command: str,
    payload: dict[str, Any],
    annotations: AnnotationService,
) -> dict[str, Any] | None:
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

    if command == "add_category":
        try:
            return annotations.add_category(payload)
        except ValueError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "rename_category":
        try:
            return annotations.rename_category(payload)
        except ValueError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "delete_category":
        try:
            return annotations.delete_category(payload)
        except ValueError as exc:
            return {"type": "error", "message": str(exc)}

    if command == "delete_annotation":
        return annotations.delete_annotation(payload)

    if command == "clear_image_annotations":
        return annotations.clear_image_annotations(payload)

    if command == "delete_dataset_image":
        try:
            return annotations.delete_dataset_image(payload)
        except (FileNotFoundError, KeyError, ValueError) as exc:
            return {"type": "error", "message": str(exc)}

    if command == "sync_exports":
        return annotations.sync_exports(payload)

    if command == "remove_export_format":
        return annotations.remove_export_format(payload)

    return None


async def handle_preload_sam(
    payload: dict[str, Any],
    factory: AIEngineFactory,
) -> dict[str, Any]:
    from backend.ai.segmentation_tasks import preload_segmentation_model

    if payload.get("engine_config"):
        factory.update_config(payload["engine_config"])

    async def _run() -> None:
        def _load() -> None:
            preload_segmentation_model(factory)

        try:
            await run_in_ai_thread(_load)
        except Exception:
            logger.exception("Background SAM preload failed")

    asyncio.create_task(_run())
    return {"type": "sam_preloading"}


async def handle_sam_point_mask(
    payload: dict[str, Any],
    annotations: AnnotationService,
    factory: AIEngineFactory,
) -> dict[str, Any]:
    if payload.get("engine_config"):
        factory.update_config(payload["engine_config"])

    def _run() -> dict[str, Any]:
        return annotations.create_sam_point_mask(payload, factory=factory)

    try:
        return await run_in_ai_thread(_run)
    except Exception as exc:
        logger.exception("SAM point mask failed")
        return {"type": "error", "message": str(exc)}
