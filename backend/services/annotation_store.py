from __future__ import annotations

import threading
import time

from backend.export.coco_builder import CocoBuilder
from backend.services.dataset_paths import DatasetPaths


class AnnotationStore:
    """Debounced COCO persistence."""

    _DEBOUNCE_SECONDS = 2.0

    def __init__(self) -> None:
        self._pending: dict[str, tuple[CocoBuilder, float]] = {}
        self._lock = threading.Lock()
        self._timers: dict[str, threading.Timer] = {}

    def schedule_save(self, paths: DatasetPaths, builder: CocoBuilder) -> None:
        key = str(paths.annotations_path.resolve())
        with self._lock:
            self._pending[key] = (builder, time.monotonic())
            timer = self._timers.pop(key, None)
            if timer is not None:
                timer.cancel()
            new_timer = threading.Timer(
                self._DEBOUNCE_SECONDS,
                self._flush_key,
                args=(key, paths),
            )
            new_timer.daemon = True
            self._timers[key] = new_timer
            new_timer.start()

    def flush(self, paths: DatasetPaths, builder: CocoBuilder) -> None:
        key = str(paths.annotations_path.resolve())
        with self._lock:
            timer = self._timers.pop(key, None)
            if timer is not None:
                timer.cancel()
            self._pending.pop(key, None)
        paths.annotations_path.parent.mkdir(parents=True, exist_ok=True)
        builder.save(paths.annotations_path)

    def discard(self, paths: DatasetPaths) -> None:
        key = str(paths.annotations_path.resolve())
        with self._lock:
            timer = self._timers.pop(key, None)
            if timer is not None:
                timer.cancel()
            self._pending.pop(key, None)

    def _flush_key(self, key: str, paths: DatasetPaths) -> None:
        with self._lock:
            entry = self._pending.pop(key, None)
            self._timers.pop(key, None)
        if entry is None:
            return
        builder, _ = entry
        paths.annotations_path.parent.mkdir(parents=True, exist_ok=True)
        builder.save(paths.annotations_path)
