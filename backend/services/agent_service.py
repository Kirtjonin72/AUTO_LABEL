from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.ai.factory import AIEngineFactory
from backend.ai.segmentation_tasks import preload_segmentation_model
from backend.config import (
    IMAGENET_HF_PREFETCH,
    IMAGENET_HF_PREFETCH_MAX,
    MINING_CONCURRENCY,
    MINING_MAX_SEARCH_BATCHES,
    RETRIEVAL_BATCH_MULTIPLIER,
)
from backend.mining.downloader import purge_directory
from backend.mining.imagenet import _prefetch_buffer_for, prefetch_hf_candidates
from backend.mining.search import available_search_backends, missing_backends_message
from backend.retrieval.pipeline import PipelineProgress, SmartRetrievalPipeline
from backend.retrieval.registry import select_sources, source_display_label, source_plan_message
from backend.retrieval.validator import FlorenceValidator
from backend.services.pipeline_service import PipelineService
from backend.services.types import PipelineMode
from backend.utils.ai_executor import run_in_ai_thread

logger = logging.getLogger(__name__)


def _preload_agent_models(factory: AIEngineFactory, load_sam: bool) -> None:
    """Load Florence-2 and optionally SAM on the dedicated AI worker thread."""
    factory.get_florence()
    if load_sam:
        preload_segmentation_model(factory)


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
    export_formats: list[str] = field(default_factory=lambda: ["yolo"])
    search_backends: list[str] = field(default_factory=list)
    objects_clause: str = ""
    concurrency: int = MINING_CONCURRENCY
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
            export_formats=list(payload.get("export_formats") or ["yolo"]),
            search_backends=list(payload.get("search_backends") or []),
            objects_clause=str(payload.get("objects_clause", "")).strip(),
            concurrency=max(1, int(payload.get("concurrency", MINING_CONCURRENCY))),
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
            base = Path(request.output_dir)
            images_dir = base / "images"
        else:
            images_dir = Path(images_dir)
        images_dir.mkdir(parents=True, exist_ok=True)
        return paths.export_dir, images_dir, request.project_id

    base = Path(request.output_dir)
    images_dir = base / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    return base, images_dir, None


class GlobalMiningAgent:
    """Multi-source image retrieval with Florence-2 validation and optional SAM labeling."""

    def __init__(self, factory: AIEngineFactory, pipeline_service: PipelineService) -> None:
        self._factory = factory
        self._pipeline_service = pipeline_service

    async def run(self, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        try:
            request = AgentRequest.from_payload(payload)
        except (KeyError, ValueError, TypeError) as exc:
            yield {"type": "error", "message": str(exc)}
            return

        if request.engine_config:
            if request.label_images:
                self._factory.update_config(request.engine_config)
            elif request.engine_config.get("detection_model"):
                self._factory.update_config(
                    {"detection_model": request.engine_config["detection_model"]}
                )

        search_backends = request.search_backends or available_search_backends()
        if not search_backends:
            yield {"type": "error", "message": missing_backends_message()}
            return

        probe_cache = Path(tempfile.mkdtemp(prefix="autolabel_source_plan_"))
        try:
            planned_sources = select_sources(probe_cache, search_backends)
            search_plan = source_plan_message(planned_sources)
            uses_imagenet = any(source.name == "imagenet" for source in planned_sources)
        finally:
            shutil.rmtree(probe_cache, ignore_errors=True)

        output_dir, images_dir, project_id = _resolve_workspace_paths(request)
        purge_directory(images_dir)
        images_dir.mkdir(parents=True, exist_ok=True)

        mining_cache = Path(tempfile.mkdtemp(prefix="autolabel_retrieval_"))
        try:
            load_sam = bool(
                request.label_images and self._factory.config.segmentation_model
            )
            prefetch_dir = mining_cache / "imagenet" / "prefetch"
            max_prefetch = min(
                IMAGENET_HF_PREFETCH_MAX or 24,
                request.total_images * RETRIEVAL_BATCH_MULTIPLIER,
            )
            run_prefetch = uses_imagenet and IMAGENET_HF_PREFETCH and max_prefetch > 0

            yield {
                "type": "agent_progress",
                "status": "loading_models",
                "current": 0,
                "target": request.total_images,
                "phase": "mining",
                "detail": (
                    "Loading Florence-2 into VRAM"
                    + (f" and {self._factory.config.segmentation_model}" if load_sam else "")
                    + (" (ImageNet warmup in background)" if run_prefetch else "")
                    + "..."
                ),
            }

            model_task = asyncio.create_task(
                run_in_ai_thread(_preload_agent_models, self._factory, load_sam)
            )
            prefetch_task: asyncio.Task[int] | None = None
            if run_prefetch:
                _prefetch_buffer_for(prefetch_dir)
                prefetch_task = asyncio.create_task(
                    asyncio.to_thread(
                        prefetch_hf_candidates,
                        request.prompt,
                        prefetch_dir,
                        max_prefetch,
                    )
                )

            warmup_seconds = 0
            try:
                while not model_task.done():
                    await asyncio.sleep(2)
                    warmup_seconds += 2
                    yield {
                        "type": "agent_progress",
                        "status": "loading_models",
                        "current": 0,
                        "target": request.total_images,
                        "phase": "mining",
                        "detail": (
                            (
                                "Loading Florence-2 + SAM (GPU)"
                                if load_sam
                                else "Loading Florence-2 (GPU)"
                            )
                            + f" ({warmup_seconds}s elapsed)..."
                        ),
                    }

                await model_task
            except Exception as exc:
                if prefetch_task is not None and not prefetch_task.done():
                    prefetch_task.cancel()
                logger.exception("Model warmup failed")
                yield {
                    "type": "error",
                    "message": f"Failed to load AI models: {exc}",
                }
                return

            yield {
                "type": "agent_progress",
                "status": "mining",
                "current": 0,
                "target": request.total_images,
                "phase": "mining",
                "detail": search_plan,
            }

            progress_events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
            mining_task = asyncio.create_task(
                self._run_smart_retrieval(
                    request,
                    images_dir,
                    search_backends,
                    progress_events,
                    mining_cache,
                )
            )

            while True:
                if mining_task.done() and progress_events.empty():
                    break
                try:
                    event = progress_events.get_nowait()
                except asyncio.QueueEmpty:
                    await asyncio.sleep(0.05)
                    continue
                if event is None:
                    break
                yield {"type": "agent_progress", **event}

            try:
                verified_paths, scanned_count = await mining_task
            except Exception as exc:
                logger.exception("Smart retrieval failed")
                yield {"type": "error", "message": f"Mining failed: {exc}"}
                return

            if len(verified_paths) < request.total_images:
                if len(verified_paths) == 0:
                    purge_directory(images_dir)
                    if scanned_count == 0:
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

                yield {
                    "type": "agent_progress",
                    "status": "mining",
                    "current": len(verified_paths),
                    "target": request.total_images,
                    "phase": "mining",
                    "detail": (
                        f"Verified {len(verified_paths)} of {request.total_images} "
                        f"(scanned {scanned_count} candidates). Continuing with available images..."
                    ),
                }
                partial_warning = (
                    f"Only verified {len(verified_paths)} of {request.total_images} "
                    f"required images (scanned {scanned_count} candidates)."
                )
            else:
                partial_warning = None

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

            yield {
                "type": "agent_progress",
                "status": "labeling",
                "current": 0,
                "target": len(verified_paths),
                "phase": "labeling",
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
                    file_name = event.get("file_name")
                    current = event.get("current", 0)
                    target = event.get("target", len(verified_paths))
                    yield {
                        "type": "agent_progress",
                        "status": "labeling",
                        "current": current,
                        "target": target,
                        "phase": "labeling",
                        "file_name": file_name,
                        "detail": (
                            f"Labeling {file_name} ({current}/{target})"
                            if file_name
                            else f"Labeling image {current}/{target}"
                        ),
                    }
                elif event.get("type") == "pipeline_result":
                    result = {
                        "type": "agent_result",
                        "status": "completed",
                        "verified_images": len(verified_paths),
                        "export": event.get("export"),
                    }
                    if project_id:
                        result["project_id"] = project_id
                    if partial_warning:
                        result["warning"] = partial_warning
                    yield result
                elif event.get("type") == "error":
                    yield event
        finally:
            shutil.rmtree(mining_cache, ignore_errors=True)

    async def _run_smart_retrieval(
        self,
        request: AgentRequest,
        images_dir: Path,
        search_backends: list[str],
        progress_events: asyncio.Queue[dict[str, Any] | None],
        cache_dir: Path,
    ) -> tuple[list[Path], int]:
        try:
            sources = select_sources(cache_dir, search_backends)
            if not sources:
                return [], 0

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

            pipeline = SmartRetrievalPipeline(
                sources=sources,
                validator=FlorenceValidator(self._factory),
                cache_dir=cache_dir,
                images_dir=images_dir,
                batch_multiplier=RETRIEVAL_BATCH_MULTIPLIER,
                concurrency=1,
                max_batches_per_source=MINING_MAX_SEARCH_BATCHES,
            )

            verified_paths, scanned_count = await run_in_ai_thread(
                pipeline.run,
                request.prompt,
                request.objects_clause or request.prompt,
                request.total_images,
                on_progress,
            )
            return verified_paths, scanned_count
        finally:
            await progress_events.put(None)

