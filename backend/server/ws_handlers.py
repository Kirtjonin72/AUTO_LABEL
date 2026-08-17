"""WebSocket command router (Flutter ↔ backend).

Handlers grouped by domain:
- engine: AI config, models, Wikimedia contact, stop agent
- projects: project CRUD
- streaming: run_agent, run_pipeline, download_model (live progress)
- annotations: dataset, annotations, SAM click, preload
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any

from fastapi import WebSocket

from backend.server.service_container import ServiceContainer
from backend.utils.ai_executor import run_in_ai_thread

if TYPE_CHECKING:
    from backend.ai.factory import AIEngineFactory
    from backend.services.annotation_service import AnnotationService

logger = logging.getLogger(__name__)


def _error(code: str, message: str) -> dict[str, Any]:
    return {"type": "error", "code": code, "message": message}


def _correlate(event: dict[str, Any], request_id: str) -> dict[str, Any]:
    return {**event, "request_id": request_id}


async def _send_event(
    websocket: WebSocket,
    event: dict[str, Any],
    request_id: str,
) -> None:
    await websocket.send_text(json.dumps(_correlate(event, request_id)))


async def dispatch_command(
    raw: str,
    services: ServiceContainer,
    websocket: WebSocket,
) -> dict[str, Any] | None:
    try:
        message = json.loads(raw)
    except json.JSONDecodeError:
        return _error("INVALID_JSON", "Invalid JSON payload.")

    if not isinstance(message, dict):
        return _error("INVALID_ENVELOPE", "Invalid command envelope.")

    request_id = message.get("request_id")
    command = message.get("command")
    payload = message.get("payload", {})
    if (
        not isinstance(request_id, str)
        or not request_id.strip()
        or not isinstance(command, str)
        or not command
        or not isinstance(payload, dict)
    ):
        response = _error("INVALID_ENVELOPE", "Invalid command envelope.")
        if isinstance(request_id, str) and request_id:
            return _correlate(response, request_id)
        return response

    def correlated(response: dict[str, Any]) -> dict[str, Any]:
        return _correlate(response, request_id)

    if command == "list_models":
        from backend.ai.model_catalog import list_models_status
        from backend.utils.ai_executor import run_in_ai_thread

        return correlated(await run_in_ai_thread(list_models_status))

    response = handle_engine_command(command, payload, services)
    if response is not None:
        return correlated(response)

    response = handle_project_command(command, payload, services)
    if response is not None:
        return correlated(response)

    if await handle_streaming_command(
        command, payload, services, websocket, request_id
    ):
        return None

    response = handle_annotation_command(command, payload, services.annotations)
    if response is not None:
        if (
            command == "load_dataset"
            and response.get("type") == "dataset_loaded"
            and response.get("project_id")
        ):
            services.projects.update_cached_stats(
                str(response["project_id"]),
                image_count=int(response.get("total_images") or 0),
                has_labels=int(response.get("labeled_count") or 0) > 0,
            )
        return correlated(response)

    if command == "sam_point_mask":
        return correlated(
            await handle_sam_point_mask(payload, services.annotations, services.factory)
        )

    if command == "preload_sam":
        return correlated(await handle_preload_sam(payload, services.factory))

    return correlated(_error("UNKNOWN_COMMAND", "Unknown command."))


def handle_engine_command(
    command: str,
    payload: dict[str, Any],
    services: ServiceContainer,
) -> dict[str, Any] | None:
    if command == "ping":
        return {"type": "pong"}

    if command == "update_engine_config":
        config = services.factory.update_config(payload)
        return {"type": "engine_config_updated", "data": config.to_dict()}

    if command == "list_retrieval_sources":
        from backend.retrieval.registry import (
            list_retrieval_sources_metadata,
            missing_sources_message,
        )

        sources = list_retrieval_sources_metadata()
        response: dict[str, Any] = {
            "type": "retrieval_sources",
            "sources": sources,
        }
        if not sources:
            response["message"] = missing_sources_message()
        return response

    if command == "get_mining_contact":
        from backend.services.mining_contact import get_mining_contact

        return {"type": "mining_contact", **get_mining_contact()}

    if command == "set_mining_contact":
        from backend.services.mining_contact import set_mining_contact

        try:
            result = set_mining_contact(str(payload.get("email") or ""))
        except ValueError:
            logger.exception("Invalid mining contact")
            return _error("INVALID_CONTACT", "Enter a valid contact email.")
        return {"type": "mining_contact_updated", **result}

    if command == "stop_agent":
        agent_stopped = services.agent.request_stop()
        pipeline_stopped = services.pipeline_service.request_stop()
        return {
            "type": "agent_stop_requested",
            "accepted": agent_stopped or pipeline_stopped,
        }

    if command == "uninstall_model":
        from backend.ai.model_catalog import uninstall_model

        if services.pipeline_service.is_running() or services.agent.is_running():
            return _error(
                "MODEL_BUSY",
                "Cannot uninstall models while labeling or downloading is in progress.",
            )

        model_id = str(payload.get("model_id") or "").strip()
        if not model_id:
            return _error("INVALID_MODEL_ID", "A model ID is required.")

        try:
            services.factory.release_labeling_memory()
            uninstall_model(model_id)
        except FileNotFoundError:
            logger.exception("Model not found during uninstall: %s", model_id)
            return _error("MODEL_NOT_FOUND", "The selected model is not installed.")
        except ValueError:
            logger.exception("Invalid model uninstall request: %s", model_id)
            return _error("INVALID_MODEL_ID", "The selected model is invalid.")
        except OSError:
            logger.exception("Could not uninstall model: %s", model_id)
            return _error("MODEL_UNINSTALL_FAILED", "Could not uninstall the model.")

        return {"type": "model_uninstalled", "model_id": model_id}

    return None


def handle_project_command(
    command: str,
    payload: dict[str, Any],
    services: ServiceContainer,
) -> dict[str, Any] | None:
    projects = services.projects

    if command == "list_projects":
        return projects.list_projects()

    if command == "create_project":
        try:
            return projects.create_project(
                name=str(payload.get("name") or ""),
                images_dir=payload.get("images_dir"),
                export_dir=payload.get("export_dir"),
                pipeline_mode=payload.get("pipeline_mode"),
                annotation_mode=payload.get("annotation_mode"),
            )
        except (KeyError, ValueError, FileNotFoundError):
            logger.exception("Could not create project")
            return _error("PROJECT_CREATE_FAILED", "Could not create the project.")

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
        except (KeyError, ValueError, FileNotFoundError):
            logger.exception("Could not update project")
            return _error("PROJECT_UPDATE_FAILED", "Could not update the project.")

    if command == "delete_project":
        try:
            project_id = str(payload["project_id"])
            services.annotations.release_project(project_id, projects)
            return projects.delete_project(project_id)
        except (FileNotFoundError, OSError):
            logger.exception("Could not delete project")
            return _error("PROJECT_DELETE_FAILED", "Could not delete the project.")

    if command == "close_project":
        try:
            project_id = str(payload["project_id"])
            services.annotations.release_project(project_id, projects)
            return {"type": "project_closed", "project_id": project_id}
        except (KeyError, FileNotFoundError):
            logger.exception("Could not close project")
            return _error("PROJECT_CLOSE_FAILED", "Could not close the project.")

    return None


async def handle_streaming_command(
    command: str,
    payload: dict[str, Any],
    services: ServiceContainer,
    websocket: WebSocket,
    request_id: str,
) -> bool:
    """Returns True when the command was handled (response streamed on socket)."""
    if command not in {"run_pipeline", "run_agent", "download_model"}:
        return False

    if not services.job_guard.try_acquire(command):
        await _send_event(
            websocket,
            _error("JOB_BUSY", "Another resource-intensive job is already running."),
            request_id,
        )
        return True

    try:
        await _handle_guarded_streaming_command(
            command,
            payload,
            services,
            websocket,
            request_id,
        )
    finally:
        services.job_guard.release(command)
    return True


async def _handle_guarded_streaming_command(
    command: str,
    payload: dict[str, Any],
    services: ServiceContainer,
    websocket: WebSocket,
    request_id: str,
) -> None:
    if command == "run_pipeline":
        try:
            async for event in services.pipeline_service.run(payload):
                await _send_event(websocket, event, request_id)
        except Exception:
            logger.exception("run_pipeline failed")
            await _send_event(
                websocket,
                _error("PIPELINE_FAILED", "Labeling failed."),
                request_id,
            )
        return

    if command == "run_agent":
        try:
            async for event in services.agent.run(payload):
                await _send_event(websocket, event, request_id)
        except Exception:
            logger.exception("run_agent failed")
            await _send_event(
                websocket,
                _error("AGENT_FAILED", "Agent failed."),
                request_id,
            )
        return

    if command == "download_model":
        await _stream_model_download(payload, websocket, request_id)


async def _stream_model_download(
    payload: dict[str, Any],
    websocket: WebSocket,
    request_id: str,
) -> None:
    from backend.ai.model_catalog import download_model

    model_id = str(payload.get("model_id") or "").strip()
    if not model_id:
        await _send_event(
            websocket,
            _error("INVALID_MODEL_ID", "A model ID is required."),
            request_id,
        )
        return

    loop = asyncio.get_running_loop()
    progress_queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    def on_progress(phase: str, percent: float | None, message: str) -> None:
        event: dict[str, Any] = {
            "type": "model_download_progress",
            "model_id": model_id,
            "phase": phase,
            "message": message,
        }
        if percent is not None:
            event["percent"] = percent
        loop.call_soon_threadsafe(progress_queue.put_nowait, event)

    async def pump_progress() -> None:
        while True:
            event = await progress_queue.get()
            if event is None:
                break
            await _send_event(websocket, event, request_id)

    pump_task = asyncio.create_task(pump_progress())

    def _download() -> None:
        download_model(model_id, on_progress=on_progress)

    try:
        await asyncio.to_thread(_download)
        await _send_event(
            websocket,
            {"type": "model_download_complete", "model_id": model_id},
            request_id,
        )
    except Exception:
        logger.exception("download_model failed for %s", model_id)
        await _send_event(
            websocket,
            _error("MODEL_DOWNLOAD_FAILED", "Model download failed."),
            request_id,
        )
    finally:
        await progress_queue.put(None)
        await pump_task


def handle_annotation_command(
    command: str,
    payload: dict[str, Any],
    annotations: AnnotationService,
) -> dict[str, Any] | None:
    if command == "load_dataset":
        try:
            return annotations.load_dataset(payload)
        except FileNotFoundError:
            logger.exception("Could not load dataset")
            return _error("DATASET_NOT_FOUND", "The dataset could not be found.")

    if command == "get_image_annotations":
        return annotations.get_image_annotations(payload)

    if command == "get_image_annotations_batch":
        return annotations.get_image_annotations_batch(payload)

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
        except ValueError:
            logger.exception("Could not add category")
            return _error("INVALID_CATEGORY", "Could not add the category.")

    if command == "rename_category":
        try:
            return annotations.rename_category(payload)
        except ValueError:
            logger.exception("Could not rename category")
            return _error("INVALID_CATEGORY", "Could not rename the category.")

    if command == "set_category_color":
        try:
            return annotations.set_category_color(payload)
        except ValueError:
            logger.exception("Could not set category color")
            return _error("INVALID_CATEGORY", "Could not update the category color.")

    if command == "delete_category":
        try:
            return annotations.delete_category(payload)
        except ValueError:
            logger.exception("Could not delete category")
            return _error("INVALID_CATEGORY", "Could not delete the category.")

    if command == "delete_annotation":
        return annotations.delete_annotation(payload)

    if command == "clear_image_annotations":
        return annotations.clear_image_annotations(payload)

    if command == "restore_image_annotations":
        # Atomic per-image restore for editor undo/redo stacks.
        try:
            return annotations.restore_image_annotations(payload)
        except (KeyError, ValueError):
            logger.exception("Could not restore image annotations")
            return _error(
                "ANNOTATION_RESTORE_FAILED",
                "Could not restore the image annotations.",
            )

    if command == "delete_dataset_image":
        try:
            return annotations.delete_dataset_image(payload)
        except (FileNotFoundError, KeyError, ValueError):
            logger.exception("Could not delete dataset image")
            return _error(
                "DATASET_IMAGE_DELETE_FAILED",
                "Could not delete the dataset image.",
            )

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
    except Exception:
        logger.exception("SAM point mask failed")
        return _error("SAM_FAILED", "Could not create the segmentation mask.")
