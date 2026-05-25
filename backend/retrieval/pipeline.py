from __future__ import annotations

import logging
import queue
import shutil
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from backend.retrieval.base import BaseImageDataset
from backend.retrieval.registry import source_display_label
from backend.retrieval.resolver import resolve_reference
from backend.retrieval.validator import FlorenceValidator
from backend.utils.image_io import numbered_image_name

logger = logging.getLogger(__name__)

_STAGE_QUEUE_MAX = 64
_STAGE_SENTINEL = object()


@dataclass(frozen=True)
class PipelineProgress:
    verified: int
    target: int
    scanned: int
    source: str
    detail: str


class SmartRetrievalPipeline:
    """
    Multi-source retrieval with Florence-2 validation and early stopping.

    ``run()`` overlaps CPU candidate staging (producer thread) with GPU validation
    (consumer on the AI thread) via a bounded queue.
    """

    def __init__(
        self,
        sources: list[BaseImageDataset],
        validator: FlorenceValidator,
        *,
        cache_dir: Path,
        images_dir: Path,
        batch_multiplier: int = 3,
        concurrency: int = 1,
        max_batches_per_source: int = 20,
    ) -> None:
        self._sources = [source for source in sources if source.is_available()]
        self._validator = validator
        self._cache_dir = cache_dir
        self._images_dir = images_dir
        self._batch_multiplier = max(1, batch_multiplier)
        self._concurrency = max(1, concurrency)
        self._max_batches_per_source = max(1, max_batches_per_source)
        self._seen: set[str] = set()

    def run(
        self,
        prompt: str,
        objects_clause: str,
        num_images_needed: int,
        progress_callback: Callable[[PipelineProgress], None] | None = None,
    ) -> tuple[list[Path], int]:
        """CPU staging and GPU validation overlap via a bounded producer queue."""
        return self.run_pipelined(
            prompt,
            objects_clause,
            num_images_needed,
            progress_callback,
        )

    def run_pipelined(
        self,
        prompt: str,
        objects_clause: str,
        num_images_needed: int,
        progress_callback: Callable[[PipelineProgress], None] | None = None,
    ) -> tuple[list[Path], int]:
        if num_images_needed <= 0:
            raise ValueError("num_images_needed must be positive")

        tags = objects_clause.strip() or prompt.strip()
        verified: list[Path] = []
        scanned = 0
        stage_queue: queue.Queue[Path | object] = queue.Queue(maxsize=_STAGE_QUEUE_MAX)
        state = {"verified": 0}
        state_lock = threading.Lock()

        def target_reached() -> bool:
            with state_lock:
                return state["verified"] >= num_images_needed

        def emit(progress: PipelineProgress) -> None:
            if progress_callback is not None:
                progress_callback(progress)

        def producer() -> None:
            try:
                self._produce_staged_candidates(
                    prompt,
                    num_images_needed,
                    stage_queue,
                    target_reached,
                    emit,
                )
            finally:
                stage_queue.put(_STAGE_SENTINEL)

        producer_thread = threading.Thread(
            target=producer,
            name="retrieval-stager",
            daemon=True,
        )
        producer_thread.start()

        try:
            while not target_reached():
                item = stage_queue.get()
                if item is _STAGE_SENTINEL:
                    break

                staged = item
                scanned += 1
                if self._validator.validate_image(str(staged), tags):
                    with state_lock:
                        if state["verified"] >= num_images_needed:
                            self._purge(staged)
                            continue
                        dest = self._images_dir / numbered_image_name(state["verified"] + 1)

                    try:
                        shutil.move(str(staged), str(dest))
                    except OSError as exc:
                        logger.warning("Could not move verified image %s: %s", staged, exc)
                        self._purge(staged)
                        continue

                    with state_lock:
                        state["verified"] += 1
                        verified_count = state["verified"]

                    verified.append(dest)
                    detail = f"Verified {verified_count} of {num_images_needed}"
                    logger.info("SmartRetrievalPipeline: %s", detail)
                    emit(
                        PipelineProgress(
                            verified=verified_count,
                            target=num_images_needed,
                            scanned=scanned,
                            source="",
                            detail=detail,
                        )
                    )
                else:
                    self._purge(staged)
                    if scanned % 5 == 0:
                        with state_lock:
                            verified_count = state["verified"]
                        emit(
                            PipelineProgress(
                                verified=verified_count,
                                target=num_images_needed,
                                scanned=scanned,
                                source="",
                                detail=(
                                    f"Scanned {scanned} candidates "
                                    f"({verified_count}/{num_images_needed} verified)"
                                ),
                            )
                        )
        finally:
            producer_thread.join(timeout=2.0)
            self._drain_stage_queue(stage_queue)

        if verified:
            logger.info(
                "SmartRetrievalPipeline: target reached (%s/%s), early stop",
                len(verified),
                num_images_needed,
            )

        return verified, scanned

    def _produce_staged_candidates(
        self,
        prompt: str,
        num_images_needed: int,
        stage_queue: queue.Queue[Path | object],
        target_reached: Callable[[], bool],
        emit: Callable[[PipelineProgress], None],
    ) -> None:
        scanned = 0

        for source in self._sources:
            if target_reached():
                break

            source.reset()
            source_label = source_display_label(source)
            logger.info(
                "SmartRetrievalPipeline: exploring source %r for prompt %r",
                source.name,
                prompt,
            )
            emit(
                PipelineProgress(
                    verified=0,
                    target=num_images_needed,
                    scanned=scanned,
                    source=source.name,
                    detail=f"Searching {source_label}...",
                )
            )
            empty_batches = 0

            for batch_index in range(self._max_batches_per_source):
                if target_reached():
                    logger.info(
                        "SmartRetrievalPipeline: target reached, stopping producer",
                    )
                    break

                remaining = num_images_needed
                batch_size = remaining * self._batch_multiplier
                try:
                    candidates = source.search_candidates(prompt, batch_size)
                except Exception as exc:
                    logger.warning(
                        "Source %r failed on batch %s: %s",
                        source.name,
                        batch_index,
                        exc,
                    )
                    break

                fresh_candidates = [
                    ref for ref in candidates if ref not in self._seen
                ]
                for ref in fresh_candidates:
                    self._seen.add(ref)

                if not fresh_candidates:
                    empty_batches += 1
                    logger.info(
                        "Source %r batch %s returned no new candidates",
                        source.name,
                        batch_index,
                    )
                    if empty_batches >= 3:
                        break
                    continue

                empty_batches = 0
                for reference in fresh_candidates:
                    if target_reached():
                        return

                    cache_key = f"{source.name}_{abs(hash(reference))}"
                    staged = resolve_reference(reference, self._cache_dir, cache_key)
                    if staged is None:
                        continue

                    scanned += 1
                    stage_queue.put(staged)

    @staticmethod
    def _drain_stage_queue(stage_queue: queue.Queue[Path | object]) -> None:
        while True:
            try:
                item = stage_queue.get_nowait()
            except queue.Empty:
                break
            if item is not _STAGE_SENTINEL and isinstance(item, Path):
                SmartRetrievalPipeline._purge(item)

    def run_sequential(
        self,
        prompt: str,
        objects_clause: str,
        num_images_needed: int,
        progress_callback: Callable[[PipelineProgress], None] | None = None,
    ) -> tuple[list[Path], int]:
        """Original batch loop (staging + validation on the same thread)."""
        if num_images_needed <= 0:
            raise ValueError("num_images_needed must be positive")

        tags = objects_clause.strip() or prompt.strip()
        verified: list[Path] = []
        scanned = 0

        for source in self._sources:
            if len(verified) >= num_images_needed:
                break

            source.reset()
            source_label = source_display_label(source)
            logger.info(
                "SmartRetrievalPipeline: exploring source %r for prompt %r",
                source.name,
                prompt,
            )
            if progress_callback is not None:
                progress_callback(
                    PipelineProgress(
                        verified=len(verified),
                        target=num_images_needed,
                        scanned=scanned,
                        source=source.name,
                        detail=f"Searching {source_label}...",
                    )
                )
            empty_batches = 0

            for batch_index in range(self._max_batches_per_source):
                if len(verified) >= num_images_needed:
                    logger.info(
                        "SmartRetrievalPipeline: target reached (%s/%s), early stop",
                        len(verified),
                        num_images_needed,
                    )
                    break

                remaining = num_images_needed - len(verified)
                batch_size = remaining * self._batch_multiplier
                try:
                    candidates = source.search_candidates(prompt, batch_size)
                except Exception as exc:
                    logger.warning(
                        "Source %r failed on batch %s: %s",
                        source.name,
                        batch_index,
                        exc,
                    )
                    break

                fresh_candidates = [
                    ref for ref in candidates if ref not in self._seen
                ]
                for ref in fresh_candidates:
                    self._seen.add(ref)

                if not fresh_candidates:
                    empty_batches += 1
                    logger.info(
                        "Source %r batch %s returned no new candidates",
                        source.name,
                        batch_index,
                    )
                    if empty_batches >= 3:
                        break
                    continue

                empty_batches = 0
                batch_verified, batch_scanned = self._validate_batch(
                    fresh_candidates,
                    tags,
                    source.name,
                    remaining,
                )
                scanned += batch_scanned

                for staged_path in batch_verified:
                    if len(verified) >= num_images_needed:
                        self._purge(staged_path)
                        continue

                    dest = self._images_dir / numbered_image_name(len(verified) + 1)
                    try:
                        shutil.move(str(staged_path), str(dest))
                    except OSError as exc:
                        logger.warning("Could not move verified image %s: %s", staged_path, exc)
                        self._purge(staged_path)
                        continue

                    verified.append(dest)
                    detail = f"Verified {len(verified)} of {num_images_needed} ({source_label})"
                    logger.info("SmartRetrievalPipeline: %s", detail)
                    if progress_callback is not None:
                        progress_callback(
                            PipelineProgress(
                                verified=len(verified),
                                target=num_images_needed,
                                scanned=scanned,
                                source=source.name,
                                detail=detail,
                            )
                        )

                if progress_callback is not None and not batch_verified:
                    progress_callback(
                        PipelineProgress(
                            verified=len(verified),
                            target=num_images_needed,
                            scanned=scanned,
                            source=source.name,
                            detail=(
                                f"Scanned {scanned} candidates on {source.name} "
                                f"({len(verified)}/{num_images_needed} verified)"
                            ),
                        )
                    )

        return verified, scanned

    def _validate_batch(
        self,
        candidates: list[str],
        tags: str,
        source_name: str,
        remaining: int,
    ) -> tuple[list[Path], int]:
        verified: list[Path] = []
        scanned = 0

        def evaluate(reference: str) -> Path | None:
            nonlocal scanned
            cache_key = f"{source_name}_{abs(hash(reference))}"
            staged = resolve_reference(reference, self._cache_dir, cache_key)
            if staged is None:
                return None

            scanned += 1
            if self._validator.validate_image(str(staged), tags):
                return staged

            self._purge(staged)
            return None

        if self._concurrency <= 1:
            for reference in candidates:
                if len(verified) >= remaining:
                    break
                result = evaluate(reference)
                if result is not None:
                    verified.append(result)
            return verified, scanned

        with ThreadPoolExecutor(max_workers=self._concurrency) as pool:
            futures = {
                pool.submit(evaluate, reference): reference for reference in candidates
            }
            for future in as_completed(futures):
                if len(verified) >= remaining:
                    break
                try:
                    result = future.result()
                except Exception as exc:
                    reference = futures[future]
                    logger.debug("Candidate evaluation failed for %s: %s", reference, exc)
                    continue
                if result is not None:
                    verified.append(result)

        return verified[:remaining], scanned

    @staticmethod
    def _purge(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
