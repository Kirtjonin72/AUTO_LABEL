from __future__ import annotations

import asyncio
import logging
import shutil
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from backend.ai.factory import AIEngineFactory
from backend.config import MINING_CONCURRENCY, MINING_MAX_SEARCH_BATCHES
from backend.mining.downloader import download_image, purge_directory, purge_file
from backend.mining.search import available_search_backends, stream_image_candidates
from backend.mining.types import ImageCandidate
from backend.mining.verification import verify_target_in_image
from backend.services.pipeline_service import PipelineService
from backend.services.types import PipelineMode

logger = logging.getLogger(__name__)


@dataclass
class AgentRequest:
    prompt: str
    total_images: int
    output_dir: str
    engine_config: dict[str, Any] = field(default_factory=dict)
    pipeline_mode: PipelineMode = "instance"
    export_formats: list[str] = field(default_factory=lambda: ["coco", "yolo"])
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
            engine_config=dict(payload.get("engine_config") or {}),
            pipeline_mode=payload.get("pipeline_mode", "instance"),
            export_formats=list(payload.get("export_formats") or ["coco", "yolo"]),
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
        verified_dir: Path,
        candidate: ImageCandidate,
    ) -> Path | None:
        async with self._lock:
            if self.is_complete():
                self._stop.set()
                return None

            index = len(self.paths) + 1
            dest = verified_dir / f"verified_{index:04d}_{candidate.source}.jpg"
            shutil.move(str(staging_path), str(dest))
            self.paths.append(dest)

            if self.is_complete():
                self._stop.set()
            return dest


class GlobalMiningAgent:
    """Open-web image miner with Florence-2 guardrail and SAM 2 handover."""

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
            self._factory.update_config(request.engine_config)

        search_backends = request.search_backends or available_search_backends()
        if not search_backends:
            yield {"type": "error", "message": "No search backends available"}
            return

        output_dir = Path(request.output_dir)
        cache_dir = output_dir / "_web_cache"
        verified_dir = output_dir / "verified"
        cache_dir.mkdir(parents=True, exist_ok=True)
        verified_dir.mkdir(parents=True, exist_ok=True)

        yield {
            "type": "agent_progress",
            "status": "mining",
            "current": 0,
            "target": request.total_images,
            "phase": "mining",
        }

        progress_events: asyncio.Queue[int | None] = asyncio.Queue()
        mining_task = asyncio.create_task(
            self._mine_verified_images(
                request,
                cache_dir,
                verified_dir,
                search_backends,
                progress_events,
            )
        )

        while True:
            if mining_task.done() and progress_events.empty():
                break
            try:
                current = progress_events.get_nowait()
            except asyncio.QueueEmpty:
                await asyncio.sleep(0.05)
                continue
            if current is None:
                break
            yield {
                "type": "agent_progress",
                "status": "mining",
                "current": current,
                "target": request.total_images,
                "phase": "mining",
            }

        try:
            verified_paths = await mining_task
        except Exception as exc:
            logger.exception("Open-web mining failed")
            purge_directory(cache_dir)
            yield {"type": "error", "message": f"Mining failed: {exc}"}
            return

        if len(verified_paths) < request.total_images:
            purge_directory(cache_dir)
            yield {
                "type": "error",
                "message": (
                    f"Could only verify {len(verified_paths)} of "
                    f"{request.total_images} required images"
                ),
            }
            return

        purge_directory(cache_dir)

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
            "classes": [{"id": 1, "name": request.prompt}],
            "output_dir": str(output_dir),
            "image_paths": [str(path) for path in verified_paths],
            "export_formats": request.export_formats,
            "engine_config": request.engine_config,
        }

        async for event in self._pipeline_service.run(pipeline_payload):
            if event.get("type") == "pipeline_progress":
                yield {
                    "type": "agent_progress",
                    "status": "labeling",
                    "current": event.get("current", 0),
                    "target": event.get("target", request.total_images),
                    "phase": "labeling",
                    "file_name": event.get("file_name"),
                }
            elif event.get("type") == "pipeline_result":
                yield {
                    "type": "agent_result",
                    "status": "completed",
                    "verified_images": len(verified_paths),
                    "export": event.get("export"),
                    "preview": event.get("preview"),
                }
            elif event.get("type") == "error":
                yield event

    async def _mine_verified_images(
        self,
        request: AgentRequest,
        cache_dir: Path,
        verified_dir: Path,
        search_backends: list[str],
        progress_events: asyncio.Queue[int | None],
    ) -> list[Path]:
        counter = _VerifiedCounter(request.total_images)
        queue: asyncio.Queue[ImageCandidate | None] = asyncio.Queue(maxsize=request.concurrency * 4)

        async def producer() -> None:
            try:
                async for candidate in stream_image_candidates(
                    request.prompt,
                    counter._stop,
                    backends=search_backends,
                    max_batches=MINING_MAX_SEARCH_BATCHES,
                ):
                    if counter.should_stop():
                        break
                    await queue.put(candidate)
            finally:
                for _ in range(request.concurrency):
                    await queue.put(None)

        async def worker(client: httpx.AsyncClient) -> None:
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

                    if counter.should_stop():
                        purge_file(cache_path)
                        continue

                    passed = await asyncio.to_thread(
                        verify_target_in_image,
                        cache_path,
                        request.prompt,
                        self._factory,
                    )
                    if not passed:
                        purge_file(cache_path)
                        continue

                    if counter.should_stop():
                        purge_file(cache_path)
                        continue

                    verified_path = await counter.claim_verified_path(
                        cache_path,
                        verified_dir,
                        candidate,
                    )
                    if verified_path is None:
                        purge_file(cache_path)
                        continue

                    await progress_events.put(len(counter.paths))
                finally:
                    queue.task_done()

        async with httpx.AsyncClient() as client:
            producer_task = asyncio.create_task(producer())
            workers = [asyncio.create_task(worker(client)) for _ in range(request.concurrency)]
            await producer_task
            await queue.join()
            await asyncio.gather(*workers, return_exceptions=True)

        await progress_events.put(None)
        return counter.paths


# Backward-compatible alias for existing WebSocket wiring.
SinglePromptAgent = GlobalMiningAgent
