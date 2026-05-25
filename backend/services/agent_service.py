from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import tempfile
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from backend.ai.factory import AIEngineFactory
from backend.ai.segmentation_tasks import preload_segmentation_model
from backend.config import MINING_CONCURRENCY, MINING_MAX_SEARCH_BATCHES
from backend.mining.downloader import download_image, purge_directory, purge_file
from backend.mining.search import available_search_backends, stream_image_candidates
from backend.mining.types import ImageCandidate
from backend.mining.verification import verify_target_in_image
from backend.utils.image_io import numbered_image_name
from backend.services.pipeline_service import PipelineService
from backend.services.types import PipelineMode

logger = logging.getLogger(__name__)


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
    concurrency: int = MINING_CONCURRENCY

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
            concurrency=max(1, int(payload.get("concurrency", MINING_CONCURRENCY))),
        )


class _VerifiedCounter:
    def __init__(self, target: int) -> None:
        self.target = target
        self.paths: list[Path] = []
        self._lock = asyncio.Lock()
        self._stop = asyncio.Event()

    def is_complete(self) -> bool:
        return len(self.paths) >= self.target

    def should_stop(self) -> bool:
        return self._stop.is_set()

    def stop_now(self) -> None:
        self._stop.set()

    async def claim_verified_path(
        self,
        staging_path: Path,
        images_dir: Path,
        candidate: ImageCandidate,
    ) -> Path | None:
        async with self._lock:
            if self.is_complete():
                self._stop.set()
                return None

            index = len(self.paths) + 1
            dest = images_dir / numbered_image_name(index)
            shutil.move(str(staging_path), str(dest))
            self.paths.append(dest)

            if self.is_complete():
                self._stop.set()
            return dest


class GlobalMiningAgent:
    """Open-web image miner with Florence-2 guardrail and optional SAM segmentation."""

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
            yield {"type": "error", "message": "No search backends available"}
            return

        output_dir = Path(request.output_dir)
        images_dir = output_dir / "images"
        purge_directory(images_dir)
        images_dir.mkdir(parents=True, exist_ok=True)

        yield {
            "type": "agent_progress",
            "status": "loading_models",
            "current": 0,
            "target": request.total_images,
            "phase": "mining",
            "detail": "Loading Florence-2 into VRAM (first run may take several minutes)...",
        }
        load_task = asyncio.create_task(asyncio.to_thread(self._factory.get_florence))
        load_wait_seconds = 0
        try:
            while not load_task.done():
                await asyncio.sleep(3)
                load_wait_seconds += 3
                yield {
                    "type": "agent_progress",
                    "status": "loading_models",
                    "current": 0,
                    "target": request.total_images,
                    "phase": "mining",
                    "detail": (
                        "Loading Florence-2 into VRAM "
                        f"({load_wait_seconds}s elapsed)..."
                    ),
                }
            await load_task
        except Exception as exc:
            logger.exception("Florence-2 preload failed")
            yield {"type": "error", "message": f"Failed to load Florence-2: {exc}"}
            return

        if request.label_images and self._factory.config.segmentation_model:
            sam_model = self._factory.config.segmentation_model
            yield {
                "type": "agent_progress",
                "status": "loading_models",
                "current": 0,
                "target": request.total_images,
                "phase": "mining",
                "detail": f"Loading {sam_model} into VRAM...",
            }
            sam_wait_seconds = 0
            sam_task = asyncio.create_task(asyncio.to_thread(preload_segmentation_model, self._factory))
            try:
                while not sam_task.done():
                    await asyncio.sleep(3)
                    sam_wait_seconds += 3
                    yield {
                        "type": "agent_progress",
                        "status": "loading_models",
                        "current": 0,
                        "target": request.total_images,
                        "phase": "mining",
                        "detail": f"Loading {sam_model} into VRAM ({sam_wait_seconds}s elapsed)...",
                    }
                await sam_task
            except Exception as exc:
                logger.exception("Segmentation model preload failed")
                yield {"type": "error", "message": f"Failed to load {sam_model}: {exc}"}
                return

        yield {
            "type": "agent_progress",
            "status": "mining",
            "current": 0,
            "target": request.total_images,
            "phase": "mining",
            "detail": "Searching the web for images...",
        }

        progress_events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        mining_task = asyncio.create_task(
            self._mine_verified_images(
                request,
                images_dir,
                search_backends,
                progress_events,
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
            logger.exception("Open-web mining failed")
            yield {"type": "error", "message": f"Mining failed: {exc}"}
            return

        if len(verified_paths) < request.total_images:
            purge_directory(images_dir)
            if scanned_count == 0:
                message = (
                    f"Web search returned no usable images for prompt {request.prompt!r}. "
                    "Check your internet connection and try again in a few minutes."
                )
            else:
                message = (
                    f"Could only verify {len(verified_paths)} of "
                    f"{request.total_images} required images "
                    f"(scanned {scanned_count} downloads)."
                )
            yield {"type": "error", "message": message}
            return

        if not request.label_images:
            yield {
                "type": "agent_result",
                "status": "completed",
                "verified_images": len(verified_paths),
                "labeled": False,
            }
            return

        yield {
            "type": "agent_progress",
            "status": "labeling",
            "current": 0,
            "target": request.total_images,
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
        if request.pipeline_mode == "panoptic":
            pipeline_payload["things_prompt"] = request.things_prompt
            pipeline_payload["stuff_prompt"] = request.stuff_prompt

        async for event in self._pipeline_service.run(pipeline_payload):
            if event.get("type") == "pipeline_progress":
                file_name = event.get("file_name")
                current = event.get("current", 0)
                target = event.get("target", request.total_images)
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
                yield {
                    "type": "agent_result",
                    "status": "completed",
                    "verified_images": len(verified_paths),
                    "export": event.get("export"),
                }
            elif event.get("type") == "error":
                yield event

    async def _mine_verified_images(
        self,
        request: AgentRequest,
        images_dir: Path,
        search_backends: list[str],
        progress_events: asyncio.Queue[dict[str, Any] | None],
    ) -> tuple[list[Path], int]:
        cache_dir = Path(tempfile.mkdtemp(prefix="autolabel_mine_"))
        try:
            return await self._run_mining_workers(
                request,
                cache_dir,
                images_dir,
                search_backends,
                progress_events,
            )
        finally:
            shutil.rmtree(cache_dir, ignore_errors=True)

    async def _run_mining_workers(
        self,
        request: AgentRequest,
        cache_dir: Path,
        images_dir: Path,
        search_backends: list[str],
        progress_events: asyncio.Queue[dict[str, Any] | None],
    ) -> tuple[list[Path], int]:
        counter = _VerifiedCounter(request.total_images)
        queue: asyncio.Queue[ImageCandidate | None] = asyncio.Queue(maxsize=request.concurrency * 4)
        verify_sem = asyncio.Semaphore(1)
        scanned = 0
        scanned_lock = asyncio.Lock()

        async def emit_progress(current: int, detail: str) -> None:
            await progress_events.put(
                {
                    "status": "mining",
                    "current": current,
                    "target": request.total_images,
                    "phase": "mining",
                    "detail": detail,
                    "scanned": scanned,
                }
            )

        async def producer() -> None:
            first_candidate = asyncio.Event()
            search_seconds = 0

            async def search_heartbeat() -> None:
                nonlocal search_seconds
                while not first_candidate.is_set():
                    await emit_progress(
                        0,
                        f"Searching the web for images ({search_seconds}s)...",
                    )
                    await asyncio.sleep(5)
                    search_seconds += 5

            heartbeat_task = asyncio.create_task(search_heartbeat())
            try:
                async for candidate in stream_image_candidates(
                    request.prompt,
                    counter._stop,
                    backends=search_backends,
                    max_batches=MINING_MAX_SEARCH_BATCHES,
                ):
                    if counter.should_stop():
                        break
                    if not first_candidate.is_set():
                        first_candidate.set()
                        await emit_progress(
                            0,
                            "Found image candidates, downloading and verifying...",
                        )
                    await queue.put(candidate)
            finally:
                first_candidate.set()
                heartbeat_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await heartbeat_task
                for _ in range(request.concurrency):
                    await queue.put(None)

        async def worker(client: httpx.AsyncClient) -> None:
            nonlocal scanned
            while True:
                candidate = await queue.get()
                try:
                    if candidate is None:
                        return
                    if counter.should_stop():
                        continue

                    cache_path = cache_dir / f"{candidate.source}_{candidate.photo_id}.jpg"
                    try:
                        await download_image(client, candidate.url, cache_path)
                    except Exception as exc:
                        logger.debug("Download failed (%s): %s", candidate.url, exc)
                        purge_file(cache_path)
                        continue

                    async with scanned_lock:
                        scanned += 1
                        scanned_count = scanned
                    await emit_progress(
                        len(counter.paths),
                        f"Downloaded candidate {scanned_count}, running Florence-2 filter...",
                    )

                    if counter.should_stop():
                        purge_file(cache_path)
                        continue

                    try:
                        async with verify_sem:
                            passed = await asyncio.to_thread(
                                verify_target_in_image,
                                cache_path,
                                request.prompt,
                                self._factory,
                            )
                    except Exception as exc:
                        logger.warning("Verification failed for %s: %s", cache_path.name, exc)
                        purge_file(cache_path)
                        continue

                    if not passed:
                        purge_file(cache_path)
                        continue

                    if counter.should_stop():
                        purge_file(cache_path)
                        continue

                    verified_path = await counter.claim_verified_path(
                        cache_path,
                        images_dir,
                        candidate,
                    )
                    if verified_path is None:
                        purge_file(cache_path)
                        continue

                    await emit_progress(
                        len(counter.paths),
                        f"Verified {len(counter.paths)} of {request.total_images}",
                    )
                finally:
                    queue.task_done()

        async with httpx.AsyncClient() as client:
            producer_task = asyncio.create_task(producer())
            workers = [asyncio.create_task(worker(client)) for _ in range(request.concurrency)]
            await producer_task
            await queue.join()
            await asyncio.gather(*workers, return_exceptions=True)

        await progress_events.put(None)
        return counter.paths, scanned
