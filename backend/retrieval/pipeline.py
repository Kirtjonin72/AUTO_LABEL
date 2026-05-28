from __future__ import annotations

import logging
import queue
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from backend.retrieval.base import BaseImageDataset
from backend.retrieval.clip_scorer import ClipScorer
from backend.retrieval.image_quality import filter_retrieval_candidates
from backend.retrieval.registry import source_display_label
from backend.retrieval.resolver import resolve_references_parallel
from backend.retrieval.validator import ClipValidator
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


@dataclass(frozen=True)
class _QueuedCandidate:
    path: Path
    score: float


class SmartRetrievalPipeline:
    """
    Retrieval pipeline: stage candidates, rank with batched CLIP once per batch,
    then accept survivors by precomputed score (no duplicate inference).
    """

    def __init__(
        self,
        sources: list[BaseImageDataset],
        validator: ClipValidator,
        *,
        cache_dir: Path,
        images_dir: Path,
        batch_multiplier: int = 3,
        max_batches_per_source: int = 20,
        clip_scorer: ClipScorer | None = None,
        image_index_offset: int = 0,
    ) -> None:
        self._sources = [source for source in sources if source.is_available()]
        self._validator = validator
        self._clip = clip_scorer
        self._cache_dir = cache_dir
        self._images_dir = images_dir
        self._batch_multiplier = max(1, batch_multiplier)
        self._max_batches_per_source = max(1, max_batches_per_source)
        self._image_index_offset = max(0, image_index_offset)
        self._seen: set[str] = set()

    def run(
        self,
        prompt: str,
        num_images_needed: int,
        progress_callback: Callable[[PipelineProgress], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> tuple[list[Path], int]:
        """CPU staging and GPU CLIP ranking overlap via a bounded producer queue."""
        if num_images_needed <= 0:
            raise ValueError("num_images_needed must be positive")

        def stopped() -> bool:
            return should_stop() if should_stop is not None else False

        tags = prompt.strip()
        verified: list[Path] = []
        scanned = 0
        stage_queue: queue.Queue[_QueuedCandidate | object] = queue.Queue(maxsize=_STAGE_QUEUE_MAX)
        state = {"verified": 0}
        state_lock = threading.Lock()

        def target_reached() -> bool:
            with state_lock:
                return state["verified"] >= num_images_needed

        def should_continue() -> bool:
            return not target_reached() and not stopped()

        def emit(progress: PipelineProgress) -> None:
            if progress_callback is not None:
                progress_callback(progress)

        def producer() -> None:
            try:
                self._produce_staged_candidates(
                    prompt,
                    num_images_needed,
                    stage_queue,
                    should_continue,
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
            while should_continue():
                try:
                    item = stage_queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                if item is _STAGE_SENTINEL:
                    break

                candidate = item
                scanned += 1
                if self._validator.accepts_score(
                    candidate.score,
                    path_name=candidate.path.name,
                ):
                    staged = candidate.path
                    with state_lock:
                        if state["verified"] >= num_images_needed:
                            self._purge(staged)
                            continue
                        dest = self._images_dir / numbered_image_name(
                            self._image_index_offset + state["verified"] + 1
                        )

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
                    self._purge(candidate.path)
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

        if self._clip is not None:
            scored, filtered = self._clip.stats()
            logger.info(
                "CLIP ranking: scored=%s filtered=%s threshold=%.3f device=%s",
                scored,
                filtered,
                self._clip.threshold,
                self._clip.device,
            )

        confirmed, rejected = self._validator.stats()
        if confirmed or rejected:
            logger.info(
                "Retrieval acceptance: confirmed=%s rejected=%s",
                confirmed,
                rejected,
            )

        return verified, scanned

    def _produce_staged_candidates(
        self,
        prompt: str,
        num_images_needed: int,
        stage_queue: queue.Queue[_QueuedCandidate | object],
        should_continue: Callable[[], bool],
        emit: Callable[[PipelineProgress], None],
    ) -> None:
        scanned = 0

        for source in self._sources:
            if not should_continue():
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
                if not should_continue():
                    logger.info(
                        "SmartRetrievalPipeline: stopping producer",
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
                batch_staged = resolve_references_parallel(
                    fresh_candidates,
                    self._cache_dir,
                    source_name=source.name,
                )

                if not batch_staged:
                    empty_batches += 1
                    if empty_batches >= 3:
                        break
                    continue

                batch_staged = filter_retrieval_candidates(batch_staged)
                if not batch_staged:
                    empty_batches += 1
                    if empty_batches >= 3:
                        break
                    continue

                empty_batches = 0

                if self._clip is not None:
                    scored = self._clip.score_batch(batch_staged, prompt)
                    survivors = [
                        (path, score)
                        for path, score in scored
                        if score >= self._clip.threshold
                    ]
                    survivors.sort(key=lambda item: item[1], reverse=True)
                    survivor_paths = {path for path, _ in survivors}
                    for staged in batch_staged:
                        if staged not in survivor_paths:
                            self._purge(staged)
                    for path, score in survivors:
                        if not should_continue():
                            self._purge(path)
                            continue
                        logger.debug(
                            "CLIP queued %s (score=%.3f)",
                            path.name,
                            score,
                        )
                        stage_queue.put(_QueuedCandidate(path=path, score=score))

    @staticmethod
    def _drain_stage_queue(stage_queue: queue.Queue[_QueuedCandidate | object]) -> None:
        while True:
            try:
                item = stage_queue.get_nowait()
            except queue.Empty:
                break
            if item is not _STAGE_SENTINEL and isinstance(item, _QueuedCandidate):
                SmartRetrievalPipeline._purge(item.path)

    @staticmethod
    def _purge(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
