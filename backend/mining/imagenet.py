from __future__ import annotations

import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path

from backend.config import (
    HF_TOKEN,
    IMAGENET_ENABLE_HF,
    IMAGENET_HF_DATASET,
    IMAGENET_HF_PREFETCH_MAX,
    IMAGENET_ROOT,
)
from backend.mining.types import ImageCandidate

logger = logging.getLogger(__name__)

_CLASSES_FILE = Path(__file__).resolve().parent / "data" / "imagenet_classes.txt"
# Validation is ~50k images; train is ~1.28M — scan validation first for speed.
_HF_SPLITS = ("validation", "train")
_prefetch_store: dict[str, list[ImageCandidate]] = {}
_prefetch_buffers: dict[str, "_PrefetchBuffer"] = {}


class _PrefetchBuffer:
    """Thread-safe incremental ImageNet prefetch (optional background warmup)."""

    def __init__(self) -> None:
        self._items: list[ImageCandidate] = []
        self._lock = threading.Lock()
        self._done = False

    def extend(self, candidates: list[ImageCandidate]) -> None:
        with self._lock:
            self._items.extend(candidates)

    def mark_done(self) -> None:
        with self._lock:
            self._done = True

    def is_done(self) -> bool:
        with self._lock:
            return self._done

    def size(self) -> int:
        with self._lock:
            return len(self._items)

    def get(self, index: int) -> ImageCandidate | None:
        with self._lock:
            if index < len(self._items):
                return self._items[index]
            return None

    def snapshot(self) -> list[ImageCandidate]:
        with self._lock:
            return list(self._items)


def _prefetch_buffer_for(cache_dir: Path) -> _PrefetchBuffer:
    key = str(cache_dir)
    buffer = _prefetch_buffers.get(key)
    if buffer is None:
        buffer = _PrefetchBuffer()
        _prefetch_buffers[key] = buffer
    return buffer


def is_available() -> bool:
    if _local_root() is not None:
        return True
    return bool(IMAGENET_ENABLE_HF and HF_TOKEN and _datasets_installed())


def match_class_indices(prompt: str) -> list[int]:
    labels = _load_class_names()
    normalized = prompt.strip().lower()
    if not normalized:
        return []

    matched: list[int] = []
    tokens = [token for token in normalized.split() if len(token) >= 3]
    for index, label in enumerate(labels):
        label_l = label.lower()
        if normalized in label_l or label_l in normalized:
            matched.append(index)
            continue
        if any(token in label_l for token in tokens):
            matched.append(index)
    return matched


def resolve_class_indices(prompt: str) -> tuple[list[int], str]:
    """Resolve ImageNet class indices for a prompt via lexical label matching."""
    labels = _load_class_names()
    merged = match_class_indices(prompt)

    if not merged:
        logger.info("ImageNet: no classes matched prompt %r", prompt)
        return [], "none"

    names = [labels[index] for index in merged[:8]]
    suffix = "..." if len(merged) > 8 else ""
    logger.info(
        "ImageNet: matched %s classes for %r via lexical (%s%s)",
        len(merged),
        prompt,
        ", ".join(names),
        suffix,
    )
    return merged, "lexical"


class ImageNetCandidateStream:
    """Streams ImageNet-1k images ranked/filtered for the user's prompt."""

    def __init__(
        self,
        prompt: str,
        seen: set[str],
        *,
        prefetch_key: str | None = None,
    ) -> None:
        self._prompt = prompt.strip()
        self._class_indices, _ = resolve_class_indices(prompt)
        self._seen = seen
        self._wnids = _load_class_wnids()
        self._local_paths = _iter_local_paths(self._class_indices, self._wnids)
        self._local_exhausted = _local_root() is None or not self._class_indices
        self._hf_exhausted = not (IMAGENET_ENABLE_HF and HF_TOKEN and _datasets_installed())
        self._hf_iter: Iterator[ImageCandidate] | None = None
        self._hf_splits = list(_HF_SPLITS)
        prefetch_key = prefetch_key or ""
        self._prefetch_buffer = _prefetch_buffers.get(prefetch_key)
        self._prefetched = list(_prefetch_store.get(prefetch_key, []))
        self._prefetch_pos = 0
        if not self._class_indices:
            self._local_exhausted = True
            self._hf_exhausted = True

    def fetch_batch(self, batch_size: int) -> list[ImageCandidate]:
        if batch_size <= 0 or (self._local_exhausted and self._hf_exhausted):
            return []

        return self._fetch_batch_lexical(batch_size)

    def _fetch_batch_lexical(self, batch_size: int) -> list[ImageCandidate]:
        found: list[ImageCandidate] = []
        while len(found) < batch_size:
            candidate = self._next_candidate()
            if candidate is None:
                break

            dedupe_key = f"imagenet:{candidate.photo_id}"
            if dedupe_key in self._seen:
                continue
            self._seen.add(dedupe_key)
            found.append(candidate)
        return found

    def _next_candidate(self) -> ImageCandidate | None:
        if not self._local_exhausted:
            try:
                path = next(self._local_paths)
            except StopIteration:
                self._local_exhausted = True
            else:
                return _candidate_from_local(path)

        return self._next_hf_candidate()

    def _next_hf_candidate(self) -> ImageCandidate | None:
        while self._prefetch_pos < len(self._prefetched):
            candidate = self._prefetched[self._prefetch_pos]
            self._prefetch_pos += 1
            return candidate

        if self._prefetch_buffer is not None:
            buffered = self._prefetch_buffer.get(self._prefetch_pos)
            if buffered is not None:
                self._prefetch_pos += 1
                return buffered

        while True:
            if self._hf_iter is None:
                if not self._hf_splits:
                    return None
                split = self._hf_splits.pop(0)
                self._hf_iter = _iter_hf_split(
                    split,
                    set(self._class_indices),
                )
            try:
                return next(self._hf_iter)
            except StopIteration:
                self._hf_iter = None


def _use_hf_worker() -> bool:
    """HF datasets/pyarrow crash in-process on Windows (especially with CUDA)."""
    if sys.platform == "win32":
        return True
    return _cuda_blocks_hf_streaming()


def _hf_worker_scan_limit(class_indices: set[int], batch_hint: int) -> int:
    return min(64, max(16, batch_hint * 2, len(class_indices) * 4))


def prefetch_hf_candidates(prompt: str, cache_dir: Path, max_candidates: int) -> int:
    """
    Optional background warmup: stage a small ImageNet HF batch via CPU subprocess.

    Writes JPEGs directly into ``cache_dir``. Mining does not wait for this to finish.
    """
    if max_candidates <= 0 or not (IMAGENET_ENABLE_HF and HF_TOKEN and _datasets_installed()):
        return 0

    class_indices = match_class_indices(prompt)
    if not class_indices:
        return 0

    cache_dir.mkdir(parents=True, exist_ok=True)
    buffer = _prefetch_buffer_for(cache_dir)
    index_set = set(class_indices)
    limit = min(max_candidates, IMAGENET_HF_PREFETCH_MAX or max_candidates)

    logger.info(
        "ImageNet prefetch: validation split only (up to %s candidates)",
        limit,
    )
    try:
        batch = _run_hf_worker(
            "validation",
            index_set,
            scan_limit=_hf_worker_scan_limit(index_set, limit),
            output_dir=cache_dir,
        )
    except RuntimeError as exc:
        logger.warning("ImageNet prefetch failed: %s", exc)
        buffer.mark_done()
        return 0

    buffer.extend(batch)
    _prefetch_store[str(cache_dir)] = buffer.snapshot()
    buffer.mark_done()
    logger.info("ImageNet prefetch: cached %s candidates for %r", len(batch), prompt)
    return len(batch)


def _datasets_installed() -> bool:
    try:
        import datasets  # noqa: F401

        return True
    except Exception as exc:
        logger.warning("datasets package unavailable for ImageNet HF: %s", exc)
        return False


def _local_root() -> Path | None:
    if not IMAGENET_ROOT:
        return None
    root = Path(IMAGENET_ROOT)
    if not root.is_dir():
        return None
    return root


def _load_class_names() -> list[str]:
    return [
        line.strip()
        for line in _CLASSES_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _load_class_wnids() -> list[str]:
    from timm.data import ImageNetInfo

    return list(ImageNetInfo().label_names())


def _iter_local_paths(class_indices: list[int], wnids: list[str]) -> Iterator[Path]:
    root = _local_root()
    if root is None:
        return iter(())

    train_root = root / "train"
    if not train_root.is_dir():
        logger.warning("ImageNet local root has no train/ folder: %s", train_root)
        return iter(())

    for class_index in class_indices:
        if class_index >= len(wnids):
            continue
        folder = train_root / wnids[class_index]
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.JPEG")):
            yield path
        for path in sorted(folder.glob("*.jpg")):
            yield path


def _candidate_from_local(path: Path) -> ImageCandidate:
    return ImageCandidate(
        url="",
        source="imagenet",
        photo_id=path.stem,
        local_path=path,
    )


def _cuda_blocks_hf_streaming() -> bool:
    try:
        import torch

        return torch.cuda.is_initialized()
    except ImportError:
        return False


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _run_hf_worker(
    split: str,
    class_indices: set[int],
    *,
    scan_limit: int,
    output_dir: Path | None = None,
) -> list[ImageCandidate]:
    python = sys.executable
    persistent = output_dir is not None
    if persistent:
        output_dir.mkdir(parents=True, exist_ok=True)
        work_dir = output_dir
        tmp_ctx = None
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="autolabel_imagenet_hf_")
        work_dir = Path(tmp_ctx.name)

    try:
        request_path = work_dir / "request.json"
        images_dir = work_dir if persistent else work_dir / "images"
        request_path.write_text(
            json.dumps(
                {
                    "split": split,
                    "class_indices": sorted(class_indices),
                    "scan_limit": scan_limit,
                    "output_dir": str(images_dir),
                    "dataset_id": IMAGENET_HF_DATASET,
                    "token": HF_TOKEN,
                }
            ),
            encoding="utf-8",
        )
        env = os.environ.copy()
        env["CUDA_VISIBLE_DEVICES"] = ""
        env["PYTHONPATH"] = str(_project_root())
        result = subprocess.run(
            [python, "-m", "backend.mining.imagenet_hf_worker", str(request_path)],
            capture_output=True,
            text=True,
            env=env,
            cwd=str(_project_root()),
            check=False,
        )
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            stdout = (result.stdout or "").strip()
            message = stderr or stdout or f"exit code {result.returncode}"
            if "gated" in message.lower() or "access" in message.lower():
                raise RuntimeError(
                    f"ImageNet on Hugging Face requires access approval. "
                    f"Open https://huggingface.co/datasets/{IMAGENET_HF_DATASET} "
                    f"while logged in as your HF account, accept the license, "
                    f"then retry. Original error: {message}"
                )
            raise RuntimeError(f"ImageNet Hugging Face worker failed: {message}")

        payload = json.loads(result.stdout or "{}")
        candidates: list[ImageCandidate] = []
        for entry in payload.get("candidates", []):
            path = Path(entry["path"])
            if not path.is_file():
                continue
            if persistent:
                candidates.append(
                    ImageCandidate(
                        url="",
                        source="imagenet",
                        photo_id=str(entry["photo_id"]),
                        local_path=path,
                    )
                )
            else:
                candidates.append(
                    ImageCandidate(
                        url="",
                        source="imagenet",
                        photo_id=str(entry["photo_id"]),
                        image_bytes=path.read_bytes(),
                    )
                )
        return candidates
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def _iter_hf_split(split: str, class_indices: set[int]) -> Iterator[ImageCandidate]:
    logger.info("ImageNet: streaming Hugging Face split %r", split)
    if _use_hf_worker():
        logger.info(
            "ImageNet: using isolated CPU worker for HF split %r",
            split,
        )
        yield from _run_hf_worker(
            split,
            class_indices,
            scan_limit=_hf_worker_scan_limit(class_indices, 64),
        )
        return

    from datasets import load_dataset

    try:
        dataset = load_dataset(
            IMAGENET_HF_DATASET,
            split=split,
            streaming=True,
            token=HF_TOKEN,
        )
    except Exception as exc:
        message = str(exc)
        if "gated" in message.lower() or "access" in message.lower():
            raise RuntimeError(
                f"ImageNet on Hugging Face requires access approval. "
                f"Open https://huggingface.co/datasets/{IMAGENET_HF_DATASET} "
                f"while logged in as your HF account, accept the license, "
                f"then retry. Original error: {message}"
            ) from exc
        raise
    try:
        for row_index, row in enumerate(dataset):
            label = int(row["label"])
            if label not in class_indices:
                continue
            image = row["image"]
            if not hasattr(image, "convert"):
                continue
            buffer = io.BytesIO()
            image.convert("RGB").save(buffer, format="JPEG", quality=95)
            yield ImageCandidate(
                url="",
                source="imagenet",
                photo_id=f"{split}_{label}_{row_index}",
                image_bytes=buffer.getvalue(),
            )
    except Exception as exc:
        logger.exception("ImageNet HF stream failed on split %r", split)
        raise RuntimeError(f"ImageNet Hugging Face stream failed: {exc}") from exc
