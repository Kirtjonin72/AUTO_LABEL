"""
Web image pipeline: search -> download -> normalize -> de-duplicate -> CLIP.

Everything streams through one worker pool, so searching, downloading and
CLIP scoring overlap instead of running batch after batch. When an image is
accepted, its source page is scraped (Firecrawl-style) for more pictures of
the same subject; those jump the queue because they are usually on-topic.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

from backend.config import (
    MINING_CANDIDATE_BUDGET_FACTOR,
    MINING_DOWNLOAD_WORKERS,
    MINING_DUPLICATE_HAMMING,
    MINING_IMAGES_PER_PAGE,
    MINING_MAX_PAGES_TO_SCAN,
    MINING_MIN_IMAGE_SIDE,
)
from backend.retrieval.clip_scorer import ClipScorer
from backend.retrieval.image_quality import (
    difference_hash,
    is_degenerate_retrieval_image,
    is_near_duplicate,
    normalize_to_jpeg,
)
from backend.retrieval.web.fetch import (
    FetchError,
    allowed_by_robots,
    download_image,
    fetch_page,
)
from backend.retrieval.web.html_images import extract_page_images
from backend.retrieval.web.search import BingImageSearch, ImageSearchEngine, WebImageSearch
from backend.retrieval.web.urls import ImageCandidate, dedup_key
from backend.utils.image_io import list_sorted_images, numbered_image_name

logger = logging.getLogger(__name__)

SOURCE_LABEL = "the web (Bing Images)"
_POLL_SECONDS = 0.25
_SCORE_WAIT_SECONDS = 1.5
_PROGRESS_INTERVAL_SECONDS = 1.0
_EXISTING_HASH_LIMIT = 5000
_PAGE_WORKERS = 2


@dataclass(frozen=True)
class PipelineProgress:
    verified: int
    target: int
    scanned: int
    source: str
    detail: str


@dataclass(frozen=True)
class _Staged:
    path: Path
    candidate: ImageCandidate
    image_hash: int


class WebImagePipeline:
    def __init__(
        self,
        *,
        clip_scorer: ClipScorer | None,
        cache_dir: Path,
        images_dir: Path,
        sources_dir: Path | None = None,
        image_index_offset: int = 0,
        engine: ImageSearchEngine | None = None,
        workers: int = MINING_DOWNLOAD_WORKERS,
    ) -> None:
        self._clip = clip_scorer
        self._cache_dir = cache_dir
        self._images_dir = images_dir
        self._sources_dir = sources_dir or (images_dir.parent / "sources")
        self._image_index_offset = max(0, image_index_offset)
        self._engine = engine or BingImageSearch()
        self._workers = max(1, workers)

    def run(
        self,
        prompt: str,
        num_images_needed: int,
        progress_callback: Callable[[PipelineProgress], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> tuple[list[Path], int]:
        """Return the accepted image paths and how many candidates were checked."""
        if num_images_needed <= 0:
            raise ValueError("num_images_needed must be positive")
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        run = _Run(self, prompt, num_images_needed, progress_callback, should_stop)
        return run.execute()


class _Run:
    """State of one pipeline run; lives on the calling thread."""

    def __init__(
        self,
        pipeline: WebImagePipeline,
        prompt: str,
        target: int,
        progress_callback: Callable[[PipelineProgress], None] | None,
        should_stop: Callable[[], bool] | None,
    ) -> None:
        self.p = pipeline
        self.prompt = prompt
        self.target = target
        self.emit_cb = progress_callback
        self.should_stop = should_stop or (lambda: False)
        self.search = WebImageSearch(prompt, pipeline._engine)
        self.abort = threading.Event()
        self.pool = ThreadPoolExecutor(
            max_workers=pipeline._workers,
            thread_name_prefix="web-retrieval",
        )
        self.page_pool = ThreadPoolExecutor(
            max_workers=_PAGE_WORKERS,
            thread_name_prefix="web-pages",
        )

        self.queue: deque[ImageCandidate] = deque()
        self.deferred_pages: deque[ImageCandidate] = deque()
        self.seen_urls: set[str] = set()
        self.seen_hashes: list[int] = []
        self.pages_requested: set[str] = set()
        self.pages_scanned = 0
        self.verified: list[Path] = []
        self.batch: list[_Staged] = []
        self.batch_started = 0.0
        self.scanned = 0
        self.submitted = 0
        self.budget = max(200, target * MINING_CANDIDATE_BUDGET_FACTOR)
        self.last_progress = 0.0

        self.search_future: Future | None = None
        self.hash_future: Future | None = None
        self.downloads: set[Future] = set()
        self.pages: set[Future] = set()

    # --- main loop ---

    def execute(self) -> tuple[list[Path], int]:
        self.emit(f"Searching {SOURCE_LABEL}...", force=True)
        try:
            self.hash_future = self.pool.submit(_existing_hashes, self.p._images_dir)
            while not self._done():
                self._schedule()
                if self._idle():
                    break
                self._wait_and_collect()
                if self._batch_ready():
                    self._score_batch()
                self.emit(self._status_detail())
        finally:
            self.abort.set()
            self.search.close()
            # In-flight jobs see ``abort`` and clean up after themselves, so
            # the caller does not wait for slow servers it no longer needs.
            self.page_pool.shutdown(wait=False, cancel_futures=True)
            self.pool.shutdown(wait=False, cancel_futures=True)
            leftovers = [staged.path for staged in self.batch]
            leftovers += [
                staged.path
                for future in self.downloads
                if future.done()
                and not future.cancelled()
                and (staged := _result_or(future, None))
            ]
            for path in leftovers:
                _purge(path)
        logger.info(
            "Web retrieval finished: %s/%s accepted, %s candidates checked, %s pages scanned",
            len(self.verified),
            self.target,
            self.scanned,
            self.pages_scanned,
        )
        return self.verified, self.scanned

    def _done(self) -> bool:
        return len(self.verified) >= self.target or self.should_stop()

    def _idle(self) -> bool:
        """Nothing running or waiting, and no way to get more candidates."""
        if self.downloads or self.pages or self.search_future or self.batch:
            return False
        budget_spent = self.submitted >= self.budget
        return budget_spent or (
            not self.queue and not self.deferred_pages and self.search.exhausted
        )

    def _schedule(self) -> None:
        wanted_in_flight = self.p._workers * 2
        low_water = wanted_in_flight * 2
        if (
            self.search_future is None
            and not self.search.exhausted
            and len(self.queue) < low_water
        ):
            self.search_future = self.pool.submit(self.search.next_round)
        # Source pages are slower and yield fewer new pictures than search
        # results, so they are only scraped when the queue runs low.
        while (
            self.deferred_pages
            and len(self.queue) < low_water
            and len(self.pages) < _PAGE_WORKERS
        ):
            candidate = self.deferred_pages.popleft()
            self.pages.add(self.page_pool.submit(self._scan_page, candidate))
            self.pages_scanned += 1
        while (
            self.queue
            and len(self.downloads) < wanted_in_flight
            and self.submitted < self.budget
        ):
            candidate = self.queue.popleft()
            self.downloads.add(self.pool.submit(self._stage, candidate))
            self.submitted += 1

    def _wait_and_collect(self) -> None:
        pending = set(self.downloads) | set(self.pages)
        if self.search_future is not None:
            pending.add(self.search_future)
        if not pending:
            return
        done, _ = wait(pending, timeout=_POLL_SECONDS, return_when=FIRST_COMPLETED)
        for future in done:
            if future is self.search_future:
                self.search_future = None
                self._enqueue(_result_or(future, []), front=False)
            elif future in self.pages:
                self.pages.discard(future)
                self._enqueue(_result_or(future, []), front=True)
            else:
                self.downloads.discard(future)
                self._collect_staged(_result_or(future, None))

    def _enqueue(self, candidates: list[ImageCandidate], *, front: bool) -> None:
        fresh = []
        for candidate in candidates:
            key = dedup_key(candidate.image_url)
            if key in self.seen_urls:
                continue
            self.seen_urls.add(key)
            fresh.append(candidate)
        if front:
            self.queue.extendleft(reversed(fresh))
        else:
            self.queue.extend(fresh)

    def _collect_staged(self, staged: _Staged | None) -> None:
        if staged is None:
            return
        self.scanned += 1
        self._merge_existing_hashes()
        if is_near_duplicate(staged.image_hash, self.seen_hashes, MINING_DUPLICATE_HAMMING):
            logger.debug("Duplicate image skipped: %s", staged.candidate.image_url)
            _purge(staged.path)
            return
        self.seen_hashes.append(staged.image_hash)
        if not self.batch:
            self.batch_started = time.monotonic()
        self.batch.append(staged)

    def _merge_existing_hashes(self) -> None:
        if self.hash_future is not None and self.hash_future.done():
            self.seen_hashes.extend(_result_or(self.hash_future, []))
            self.hash_future = None

    def _batch_ready(self) -> bool:
        if not self.batch:
            return False
        if self.p._clip is None:
            return True
        return (
            len(self.batch) >= self.p._clip.batch_size
            or not self.downloads
            or time.monotonic() - self.batch_started >= _SCORE_WAIT_SECONDS
        )

    # --- scoring & acceptance ---

    def _score_batch(self) -> None:
        batch, self.batch = self.batch, []
        if self.p._clip is None:
            ranked = [(staged, 1.0) for staged in batch]
        else:
            by_path = {staged.path: staged for staged in batch}
            scored = self.p._clip.score_batch([staged.path for staged in batch], self.prompt)
            ranked = sorted(
                (
                    (by_path[path], score)
                    for path, score in scored
                    if score >= self.p._clip.threshold
                ),
                key=lambda item: -item[1],
            )
        accepted_paths: set[Path] = set()
        for staged, score in ranked:
            if self._done():
                break
            if self._accept(staged, score):
                accepted_paths.add(staged.path)
        for staged in batch:
            if staged.path not in accepted_paths:
                _purge(staged.path)

    def _accept(self, staged: _Staged, score: float) -> bool:
        index = self.p._image_index_offset + len(self.verified) + 1
        dest = self.p._images_dir / numbered_image_name(index)
        try:
            shutil.move(str(staged.path), str(dest))
        except OSError as exc:
            logger.warning("Could not save %s: %s", dest.name, exc)
            return False
        _write_source_sidecar(self.p._sources_dir, dest.name, staged.candidate, score)
        self.verified.append(dest)
        self._maybe_scan_page(staged.candidate)
        self.emit(f"Verified {len(self.verified)} of {self.target}", force=True)
        return True

    def _maybe_scan_page(self, candidate: ImageCandidate) -> None:
        page_url = candidate.page_url
        if (
            not page_url
            or candidate.origin != "search"
            or len(self.pages_requested) >= MINING_MAX_PAGES_TO_SCAN
        ):
            return
        key = dedup_key(page_url)
        if key in self.pages_requested:
            return
        self.pages_requested.add(key)
        self.deferred_pages.append(candidate)

    # --- worker jobs (run on pool threads) ---

    def _stage(self, candidate: ImageCandidate) -> _Staged | None:
        if self.abort.is_set():
            return None
        raw = self.p._cache_dir / f"{uuid.uuid4().hex}.download"
        urls = [candidate.image_url]
        if candidate.thumbnail_url:
            urls.append(candidate.thumbnail_url)
        for url in urls:
            try:
                image_format = download_image(
                    url,
                    raw,
                    referer=candidate.page_url,
                    abort=self.abort,
                )
            except FetchError as exc:
                logger.debug("Download failed for %s: %s", url, exc)
                continue
            staged = _prepare(raw, image_format, candidate)
            if staged is not None and self.abort.is_set():
                _purge(staged.path)
                return None
            if staged is not None:
                return staged
        _purge(raw)
        return None

    def _scan_page(self, candidate: ImageCandidate) -> list[ImageCandidate]:
        page_url = candidate.page_url or ""
        try:
            if not allowed_by_robots(page_url, abort=self.abort):
                logger.debug("robots.txt disallows %s", page_url)
                return []
            final_url, html = fetch_page(page_url, abort=self.abort)
        except FetchError as exc:
            logger.debug("Page scan failed for %s: %s", page_url, exc)
            return []
        images = extract_page_images(html, final_url, limit=MINING_IMAGES_PER_PAGE)
        logger.info("Page %s: %s candidate images", final_url, len(images))
        return [
            ImageCandidate(
                image_url=image.url,
                page_url=final_url,
                title=image.alt or candidate.title,
                origin="page",
                query=candidate.query,
            )
            for image in images
        ]

    # --- progress ---

    def _status_detail(self) -> str:
        if self.scanned == 0:
            return f"Searching {SOURCE_LABEL}..."
        return f"Checked {self.scanned} images ({len(self.verified)}/{self.target} kept)"

    def emit(self, detail: str, *, force: bool = False) -> None:
        if self.emit_cb is None:
            return
        now = time.monotonic()
        if not force and now - self.last_progress < _PROGRESS_INTERVAL_SECONDS:
            return
        self.last_progress = now
        self.emit_cb(
            PipelineProgress(
                verified=len(self.verified),
                target=self.target,
                scanned=self.scanned,
                source="web",
                detail=detail,
            )
        )


def _prepare(raw: Path, image_format: str, candidate: ImageCandidate) -> _Staged | None:
    path = raw.with_suffix(".jpg")
    if not normalize_to_jpeg(raw, path, image_format=image_format, min_side=MINING_MIN_IMAGE_SIDE):
        _purge(raw)
        return None
    if is_degenerate_retrieval_image(path):
        _purge(path)
        return None
    image_hash = difference_hash(path)
    if image_hash is None:
        _purge(path)
        return None
    return _Staged(path=path, candidate=candidate, image_hash=image_hash)


def _existing_hashes(images_dir: Path) -> list[int]:
    hashes: list[int] = []
    for path in list_sorted_images(images_dir)[:_EXISTING_HASH_LIMIT]:
        image_hash = difference_hash(path)
        if image_hash is not None:
            hashes.append(image_hash)
    return hashes


def _write_source_sidecar(
    sources_dir: Path,
    image_name: str,
    candidate: ImageCandidate,
    score: float,
) -> None:
    payload = {
        "image_url": candidate.image_url,
        "page_url": candidate.page_url,
        "title": candidate.title,
        "query": candidate.query,
        "found_via": candidate.origin,
        "clip_score": round(score, 4),
    }
    path = sources_dir / f"{Path(image_name).stem}.source.json"
    try:
        sources_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.debug("Could not write source sidecar for %s: %s", image_name, exc)


def _result_or(future: Future, default):
    try:
        return future.result()
    except Exception as exc:
        logger.debug("Retrieval job failed: %s", exc)
        return default


def _purge(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
