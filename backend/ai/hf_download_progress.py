"""Report Hugging Face snapshot download progress via cache folder size."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

ProgressUpdate = Callable[[float | None, str], None]


def _folder_size_bytes(path: Path) -> int:
    if not path.is_dir():
        return 0
    total = 0
    try:
        for file in path.rglob("*"):
            if file.is_file():
                total += file.stat().st_size
    except OSError:
        pass
    return total


def estimate_repo_download_bytes(repo_id: str, token: str | None) -> int | None:
    try:
        from huggingface_hub import HfApi

        info = HfApi(token=token).model_info(repo_id, files_metadata=True)
        total = sum(
            int(sibling.size)
            for sibling in (info.siblings or [])
            if getattr(sibling, "size", None)
        )
        return total if total > 0 else None
    except Exception:
        return None


def repo_cache_folder(cache_dir: Path, repo_id: str) -> Path:
    return cache_dir / f"models--{repo_id.replace('/', '--')}"


@contextmanager
def huggingface_download_progress(
    on_progress: ProgressUpdate,
    *,
    repo_id: str,
    cache_dir: Path,
    token: str | None = None,
) -> Iterator[None]:
    expected_bytes = estimate_repo_download_bytes(repo_id, token)
    last_pct = 0.0
    last_emit_at = 0.0
    last_emitted_pct = -1.0

    def emit(pct: float | None, message: str) -> None:
        nonlocal last_pct, last_emit_at, last_emitted_pct
        if pct is not None:
            last_pct = max(last_pct, pct)
        effective_pct = last_pct

        now = time.monotonic()
        if (
            effective_pct > 0
            and effective_pct - last_emitted_pct < 0.5
            and now - last_emit_at < 0.35
        ):
            return

        last_emit_at = now
        last_emitted_pct = effective_pct
        on_progress(effective_pct if effective_pct > 0 else pct, message)

    if expected_bytes:
        total_mb = expected_bytes / (1024 * 1024)
        emit(0.0, f"Downloading... 0/{total_mb:.0f} MB (0%)")
    else:
        emit(0.0, "Downloading...")

    stop = threading.Event()
    folder = repo_cache_folder(cache_dir, repo_id)

    def watch() -> None:
        while not stop.wait(0.35):
            current = _folder_size_bytes(folder)
            if expected_bytes and expected_bytes > 0:
                pct = min(99.0, (current / expected_bytes) * 100.0)
                mb_done = current / (1024 * 1024)
                mb_total = expected_bytes / (1024 * 1024)
                emit(
                    pct,
                    f"Downloading... {mb_done:.0f}/{mb_total:.0f} MB ({pct:.0f}%)",
                )
            elif current > 0:
                emit(None, f"Downloading... {current / (1024 * 1024):.0f} MB")

    watcher = threading.Thread(target=watch, daemon=True, name=f"hf-cache-watch-{repo_id}")
    watcher.start()

    from huggingface_hub.utils import disable_progress_bars, enable_progress_bars

    disable_progress_bars()
    try:
        yield
    finally:
        enable_progress_bars()
        stop.set()
        watcher.join(timeout=2.0)
