from __future__ import annotations

import asyncio
import gc
import logging
import shutil
import tempfile
import threading
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import torch

from backend.ai.factory import AIEngineFactory
from backend.ai.registry import is_sam3_model
from backend.ai.segmentation_tasks import (
    preload_florence_if_needed,
    preload_segmentation_model,
)
from backend.config import (
    MINING_MAX_SEARCH_BATCHES,
    MINING_TURBO_BATCH_MULTIPLIER,
    MINING_TURBO_MAX_SEARCH_BATCHES,
    RETRIEVAL_BATCH_MULTIPLIER,
)
from backend.utils.image_io import next_numbered_image_index
from backend.retrieval.clip_scorer import ClipScorer
from backend.retrieval.pipeline import PipelineProgress, SmartRetrievalPipeline
from backend.retrieval.registry import (
    available_source_names,
    missing_sources_message,
    select_sources,
    source_plan_message,
)
from backend.retrieval.validator import ClipValidator
from backend.services.mining_contact import require_mining_contact_for_wikimedia
from backend.services.annotation_service import AnnotationService
from backend.services.image_paths import resolve_images_dir
from backend.services.pipeline_service import PipelineService
from backend.services.types import PipelineMode
from backend.utils.ai_executor import run_in_ai_thread

logger = logging.getLogger(__name__)


def _preload_clip_scorer(clip_scorer: ClipScorer | None) -> None:
    """Load CLIP for retrieval validation."""
    if clip_scorer is not None:
        clip_scorer.ensure_loaded()


def _release_clip_scorer(clip_scorer: ClipScorer | None) -> None:
    """Free GPU memory before loading SAM / Florence for labeling."""
    if clip_scorer is not None:
        clip_scorer.unload()
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.synchronize()


@dataclass
class AgentRequest:
    prompt: str
    total_images: int
    output_dir: str
    label_images: bool = False
    engine_config: dict[str, Any] = field(default_factory=dict)
    pipeline_mode: PipelineMode = "instance"
    things_prompt: str = ""
    stuff_prompt: str = ""
    export_formats: list[str] = field(default_factory=list)
    search_backends: list[str] = field(default_factory=list)
    mining_turbo: bool = False
    project_id: str | None = None
    images_dir: str | None = None
    export_dir: str | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "AgentRequest":
        total_images = int(payload["total_images"])
        if total_images <= 0:
            raise ValueError("total_images must be a positive integer")

        prompt = str(payload.get("prompt", "")).strip()
        if not prompt:
            raise ValueError("prompt is required")

        return cls(
            prompt=prompt,
            total_images=total_images,
            output_dir=str(payload["output_dir"]),
            label_images=bool(payload.get("label_images", False)),
            engine_config=dict(payload.get("engine_config") or {}),
            pipeline_mode=payload.get("pipeline_mode", "instance"),
            things_prompt=str(payload.get("things_prompt", "")).strip(),
            stuff_prompt=str(payload.get("stuff_prompt", "")).strip(),
            export_formats=list(payload.get("export_formats") or []),
            search_backends=list(payload.get("search_backends") or []),
            mining_turbo=bool(payload.get("mining_turbo", False)),
            project_id=str(payload["project_id"]) if payload.get("project_id") else None,
            images_dir=str(payload["images_dir"]).strip() if payload.get("images_dir") else None,
            export_dir=str(payload["export_dir"]).strip() if payload.get("export_dir") else None,
        )


def _resolve_workspace_paths(
    request: AgentRequest,
) -> tuple[Path, Path, str | None]:
    """
    Return (pipeline/export root, mined images folder, optional project_id).

    When a project is active, annotations live in private project storage and
    mined images go to the project's images folder (not export_dir/images).
    """
    if request.project_id:
        from backend.services.project_service import ProjectService

        paths = ProjectService().dataset_paths(request.project_id)
        images_dir = paths.images_dir
        if images_dir is None:
            images_dir = Path(request.output_dir) / "images"
        else:
            images_dir = resolve_images_dir(images_dir)
        images_dir.mkdir(parents=True, exist_ok=True)
        return paths.export_dir, images_dir, request.project_id

    base = Path(request.output_dir)
    images_dir = base / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    return base, images_dir, None


class GlobalMiningAgent:
    """Multi-source image retrieval with CLIP validation and optional SAM labeling."""

    def __init__(self, factory: AIEngineFactory, pipeline_service: PipelineService) -> None:
        self._factory = factory
        self._pipeline_service = pipeline_service
        self._cancel_event: threading.Event | None = None

    def request_stop(self) -> bool:
        if self._cancel_event is None:
            return False
        self._cancel_event.set()
        return True

    def is_running(self) -> bool:
        return self._cancel_event is not None

    async def run(self, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        try:
            request = AgentRequest.from_payload(payload)
        except (KeyError, ValueError, TypeError) as exc:
            yield {"type": "error", "message": str(exc)}
            return

        if request.label_images:
            engine_payload = {
                **self._factory.config.to_dict(),
                **request.engine_config,
            }
            self._factory.update_config(engine_payload)

        search_backends = request.search_backends or available_source_names()
        if not search_backends:
            yield {"type": "error", "message": missing_sources_message()}
            return

        try:
            require_mining_contact_for_wikimedia(search_backends)
        except ValueError as exc:
            yield {"type": "error", "message": str(exc)}
            return

        from backend.ai.model_catalog import (
            CLIP_MODEL_ID,
            assert_labeling_models_installed,
            assert_model_installed,
        )
        from backend.ai.model_errors import ModelNotInstalledError

        if not request.mining_turbo:
            try:
                assert_model_installed(CLIP_MODEL_ID)
            except ModelNotInstalledError as exc:
                yield {"type": "error", "message": str(exc)}
                return

        if request.label_images:
            try:
                assert_labeling_models_installed(
                    pipeline_mode=request.pipeline_mode,
                    segmentation_model=self._factory.config.segmentation_model,
                    detection_model=self._factory.config.detection_model,
                )
            except ModelNotInstalledError as exc:
                yield {"type": "error", "message": str(exc)}
                return

        probe_cache = Path(tempfile.mkdtemp(prefix="autolabel_source_plan_"))
        try:
            planned_sources = select_sources(probe_cache, search_backends)
            search_plan = source_plan_message(planned_sources)
        finally:
            shutil.rmtree(probe_cache, ignore_errors=True)

        output_dir, images_dir, project_id = _resolve_workspace_paths(request)
        annotation_service = AnnotationService()
        image_index_offset = next_numbered_image_index(images_dir)
        images_dir.mkdir(parents=True, exist_ok=True)

        mining_cache = Path(tempfile.mkdtemp(prefix="autolabel_retrieval_"))
        self._cancel_event = threading.Event()
        stopped_early = False
        try:
            if request.mining_turbo:
                clip_scorer = None
                model_task = asyncio.create_task(asyncio.sleep(0))
            else:
                clip_scorer = ClipScorer.create_if_enabled()
                if clip_scorer is None:
                    yield {
                        "type": "error",
                        "message": (
                            "CLIP retrieval is disabled. Set RETRIEVAL_CLIP_ENABLE=true "
                            "in .env or enable Fast download to skip CLIP filtering."
                        ),
                    }
                    return
                model_task = asyncio.create_task(
                    run_in_ai_thread(_preload_clip_scorer, clip_scorer)
                )

            clip_label = (
                "Fast download (no CLIP)"
                if request.mining_turbo
                else f"CLIP ({clip_scorer.device.upper()})"
            )

            yield {
                "type": "agent_progress",
                "status": "mining",
                "current": 0,
                "target": request.total_images,
                "phase": "mining",
                "detail": (
                    f"{search_plan} · {clip_label}"
                    + ("" if request.mining_turbo else " loading in background")
                ),
            }

            progress_events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
            mining_task = asyncio.create_task(
                self._run_smart_retrieval(
                    request,
                    images_dir,
                    search_backends,
                    progress_events,
                    mining_cache,
                    clip_scorer,
                    image_index_offset=image_index_offset,
                )
            )
            clip_wait_seconds = 0
            while True:
                if self._cancel_event.is_set():
                    stopped_early = True

                if mining_task.done() and progress_events.empty():
                    break

                if model_task.done():
                    try:
                        await model_task
                    except Exception as exc:
                        mining_task.cancel()
                        logger.exception("Model warmup failed")
                        yield {
                            "type": "error",
                            "message": f"Failed to load AI models: {exc}",
                        }
                        return

                try:
                    event = progress_events.get_nowait()
                except asyncio.QueueEmpty:
                    if not model_task.done():
                        await asyncio.sleep(2)
                        clip_wait_seconds += 2
                        yield {
                            "type": "agent_progress",
                            "status": "mining",
                            "current": 0,
                            "target": request.total_images,
                            "phase": "mining",
                            "detail": (
                                f"{search_plan} · loading CLIP in background "
                                f"({clip_wait_seconds}s)..."
                            ),
                        }
                    else:
                        await asyncio.sleep(0.05)
                    continue
                if event is None:
                    break
                yield {"type": "agent_progress", **event}

            try:
                verified_paths, scanned_count = await mining_task
            except asyncio.CancelledError:
                stopped_early = True
                verified_paths, scanned_count = [], 0
            except Exception as exc:
                logger.exception("Smart retrieval failed")
                yield {"type": "error", "message": f"Mining failed: {exc}"}
                return

            if stopped_early:
                yield {
                    "type": "agent_progress",
                    "status": "mining",
                    "current": len(verified_paths),
                    "target": request.total_images,
                    "phase": "mining",
                    "detail": (
                        f"Stopped after downloading {len(verified_paths)} image(s). "
                        + (
                            "Starting auto labeling..."
                            if request.label_images and verified_paths
                            else "Finishing..."
                        )
                    ),
                }

            if len(verified_paths) < request.total_images:
                if len(verified_paths) == 0:
                    if stopped_early:
                        message = "Download stopped before any image was saved."
                    elif scanned_count == 0:
                        message = (
                            f"No usable candidates found for prompt {request.prompt!r}. "
                            "Configure at least one retrieval source in .env."
                        )
                    else:
                        message = (
                            f"Could only verify {len(verified_paths)} of "
                            f"{request.total_images} required images "
                            f"(scanned {scanned_count} candidates)."
                        )
                    yield {"type": "error", "message": message}
                    return

                elif not stopped_early:
                    yield {
                        "type": "agent_progress",
                        "status": "mining",
                        "current": len(verified_paths),
                        "target": request.total_images,
                        "phase": "mining",
                        "detail": (
                            f"Verified {len(verified_paths)} of {request.total_images} "
                            f"(scanned {scanned_count} candidates). "
                            "Continuing with available images..."
                        ),
                    }
                partial_warning = (
                    f"Stopped after downloading {len(verified_paths)} of "
                    f"{request.total_images} requested images."
                    if stopped_early
                    else (
                        f"Only verified {len(verified_paths)} of {request.total_images} "
                        f"required images (scanned {scanned_count} candidates)."
                    )
                )
            else:
                partial_warning = None

            if project_id:
                from backend.services.project_service import ProjectService

                paths = ProjectService().dataset_paths(project_id)
                await asyncio.to_thread(
                    annotation_service.sync_manifest_from_disk,
                    paths,
                )

            if not request.label_images:
                result: dict[str, Any] = {
                    "type": "agent_result",
                    "status": "completed",
                    "verified_images": len(verified_paths),
                    "labeled": False,
                }
                if project_id:
                    result["project_id"] = project_id
                if partial_warning:
                    result["warning"] = partial_warning
                yield result
                return

            verified_count = len(verified_paths)
            yield {
                "type": "agent_progress",
                "status": "loading_models",
                "current": 0,
                "target": verified_count,
                "phase": "labeling",
                "detail": (
                    f"Download complete ({verified_count} images). "
                    "Preparing labeling models..."
                ),
            }

            if clip_scorer is not None:
                release_task = asyncio.create_task(
                    run_in_ai_thread(_release_clip_scorer, clip_scorer)
                )
                release_seconds = 0
                while not release_task.done():
                    await asyncio.sleep(2)
                    release_seconds += 2
                    yield {
                        "type": "agent_progress",
                        "status": "loading_models",
                        "current": 0,
                        "target": verified_count,
                        "phase": "labeling",
                        "detail": f"Releasing CLIP from GPU ({release_seconds}s)...",
                    }
                await release_task
                clip_scorer = None

            if not self._factory.config.segmentation_model:
                yield {
                    "type": "error",
                    "message": (
                        "Label images is enabled but no segmentation model is configured. "
                        "Select SAM 2.1 or SAM 3.1 in the pipeline settings."
                    ),
                }
                return

            sam_model = self._factory.config.segmentation_model
            sam_task = asyncio.create_task(
                run_in_ai_thread(preload_segmentation_model, self._factory)
            )
            load_seconds = 0
            while not sam_task.done():
                await asyncio.sleep(2)
                load_seconds += 2
                yield {
                    "type": "agent_progress",
                    "status": "loading_models",
                    "current": 0,
                    "target": verified_count,
                    "phase": "labeling",
                    "detail": f"Loading {sam_model} ({load_seconds}s)...",
                }
            try:
                await sam_task
            except Exception as exc:
                logger.exception("Segmentation model warmup failed")
                hint = ""
                if isinstance(exc, OSError) and getattr(exc, "errno", None) == 22:
                    hint = (
                        " GPU memory may be exhausted after downloading images. "
                        "Restart the backend, try SAM 2.1 Small instead of SAM 3.1, "
                        "or reduce the image count."
                    )
                yield {
                    "type": "error",
                    "message": f"Failed to load segmentation model: {exc}.{hint}",
                }
                return

            needs_florence = request.pipeline_mode in {
                "instance",
                "detection",
                "semantic",
                "panoptic",
            } and not is_sam3_model(sam_model)
            if needs_florence:
                florence_task = asyncio.create_task(
                    run_in_ai_thread(
                        preload_florence_if_needed,
                        self._factory,
                        request.pipeline_mode,
                    )
                )
                florence_seconds = 0
                while not florence_task.done():
                    await asyncio.sleep(2)
                    florence_seconds += 2
                    yield {
                        "type": "agent_progress",
                        "status": "loading_models",
                        "current": 0,
                        "target": verified_count,
                        "phase": "labeling",
                        "detail": (
                            f"Loading Florence-2 for detection "
                            f"({florence_seconds}s)..."
                        ),
                    }
                try:
                    await florence_task
                except Exception as exc:
                    logger.exception("Florence warmup failed")
                    yield {
                        "type": "error",
                        "message": f"Failed to load Florence-2: {exc}",
                    }
                    return

            yield {
                "type": "agent_progress",
                "status": "labeling",
                "current": 0,
                "target": verified_count,
                "phase": "labeling",
                "detail": f"Labeling 0/{verified_count}...",
            }

            pipeline_payload = {
                "pipeline_mode": request.pipeline_mode,
                "prompt": request.prompt,
                "output_dir": str(output_dir),
                "image_paths": [str(path) for path in verified_paths],
                "export_formats": request.export_formats,
                "engine_config": request.engine_config,
            }
            if project_id:
                pipeline_payload["project_id"] = project_id
            if request.pipeline_mode == "panoptic":
                pipeline_payload["things_prompt"] = request.things_prompt
                pipeline_payload["stuff_prompt"] = request.stuff_prompt

            async for event in self._pipeline_service.run(pipeline_payload):
                if event.get("type") == "pipeline_progress":
                    status = event.get("status", "processing")
                    file_name = event.get("file_name")
                    current = event.get("current", 0)
                    target = event.get("target", len(verified_paths))
                    if status == "exporting":
                        detail = event.get("detail") or "Exporting labels..."
                    elif file_name:
                        detail = f"Labeling {file_name} ({current}/{target})"
                    else:
                        detail = event.get("detail") or f"Labeling image {current}/{target}"
                    yield {
                        "type": "agent_progress",
                        "status": "labeling",
                        "current": current,
                        "target": target,
                        "phase": "labeling",
                        "file_name": file_name,
                        "detail": detail,
                    }
                elif event.get("type") == "pipeline_result":
                    result_status = str(event.get("status") or "completed")
                    if result_status == "cancelled":
                        yield {
                            "type": "agent_result",
                            "status": "cancelled",
                            "verified_images": len(verified_paths),
                            "labeled": (event.get("images_processed") or 0) > 0,
                            "message": event.get("message")
                            or "Labeling was stopped before completion",
                        }
                        return
                    annotation_count = 0
                    export = event.get("export") or {}
                    coco_master = export.get("coco_master")
                    if coco_master:
                        try:
                            import json

                            payload = json.loads(Path(coco_master).read_text(encoding="utf-8"))
                            annotation_count = len(payload.get("annotations") or [])
                        except Exception:
                            annotation_count = 0
                    result = {
                        "type": "agent_result",
                        "status": "completed",
                        "verified_images": len(verified_paths),
                        "labeled": True,
                        "annotation_count": annotation_count,
                        "export": export,
                    }
                    warning_parts: list[str] = []
                    if annotation_count == 0:
                        warning_parts.append(
                            "Images were downloaded but no masks were produced. "
                            "Try a simpler prompt (e.g. sports car) or SAM 3.1 if available."
                        )
                    if partial_warning:
                        warning_parts.append(partial_warning)
                    if warning_parts:
                        result["warning"] = " ".join(warning_parts)
                    if project_id:
                        result["project_id"] = project_id
                    first_labeled = event.get("first_labeled_file_name")
                    if first_labeled:
                        result["first_labeled_file_name"] = first_labeled
                    yield result
                elif event.get("type") == "error":
                    yield event
        finally:
            self._cancel_event = None
            shutil.rmtree(mining_cache, ignore_errors=True)

    def _should_stop_mining(self) -> bool:
        return self._cancel_event is not None and self._cancel_event.is_set()

    async def _run_smart_retrieval(
        self,
        request: AgentRequest,
        images_dir: Path,
        search_backends: list[str],
        progress_events: asyncio.Queue[dict[str, Any] | None],
        cache_dir: Path,
        clip_scorer: ClipScorer | None,
        *,
        image_index_offset: int = 0,
    ) -> tuple[list[Path], int]:
        try:
            sources = select_sources(cache_dir, search_backends)
            if not sources:
                return [], 0

            if any(
                name.lower() == "wikimedia" or name.lower().startswith("wikimedia:")
                for name in search_backends
            ):
                from backend.retrieval.wikimedia_rate_governor import reset_governor

                reset_governor()

            loop = asyncio.get_running_loop()

            def on_progress(progress: PipelineProgress) -> None:
                loop.call_soon_threadsafe(
                    progress_events.put_nowait,
                    {
                        "status": "mining",
                        "current": progress.verified,
                        "target": progress.target,
                        "phase": "mining",
                        "detail": progress.detail,
                        "scanned": progress.scanned,
                        "source": progress.source,
                    },
                )

            batch_multiplier = (
                MINING_TURBO_BATCH_MULTIPLIER
                if request.mining_turbo
                else RETRIEVAL_BATCH_MULTIPLIER
            )
            max_batches = (
                MINING_TURBO_MAX_SEARCH_BATCHES
                if request.mining_turbo
                else MINING_MAX_SEARCH_BATCHES
            )

            pipeline = SmartRetrievalPipeline(
                sources=sources,
                validator=ClipValidator(clip_scorer),
                cache_dir=cache_dir,
                images_dir=images_dir,
                batch_multiplier=batch_multiplier,
                max_batches_per_source=max_batches,
                clip_scorer=clip_scorer,
                image_index_offset=image_index_offset,
            )

            verified_paths, scanned_count = await run_in_ai_thread(
                pipeline.run,
                request.prompt,
                request.total_images,
                on_progress,
                self._should_stop_mining,
            )
            return verified_paths, scanned_count
        finally:
            await progress_events.put(None)

