"""Model catalog: install status and explicit downloads without loading VRAM."""

from __future__ import annotations

import json
import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.ai.loaders.sam2 import is_sam2_checkpoint_installed, sam2_catalog_label
from backend.ai.loaders.sam3 import is_sam3_checkpoint_installed
from backend.ai.model_errors import ModelNotInstalledError
from backend.ai.registry import FLORENCE_MODELS, SAM2_MODELS, SAM3_MODELS, FlorenceSpec
from backend.config import CHECKPOINTS_DIR, HF_CACHE_DIR, HF_TOKEN, RETRIEVAL_CLIP_MODEL

logger = logging.getLogger(__name__)

CLIP_MODEL_ID = "clip-retrieval"

# SAM 3.1 checkpoints are published on Hugging Face (facebook/sam3.1) but the
# repo is gated: users must request access on the repo page and set HF_TOKEN.
# The download flow explains this when access is missing.
SAM3_DOWNLOAD_ENABLED = True

_FLORENCE_LABELS = {
    "florence-2-base": "Florence-2 Base",
    "florence-2-large": "Florence-2 Large",
}

_HF_WEIGHT_PATTERNS = ("model*.safetensors", "pytorch_model*.bin")
_MIN_HF_WEIGHT_BYTES = 1_000_000


@dataclass(frozen=True)
class ModelCatalogEntry:
    id: str
    category: str
    label: str
    description: str
    installed: bool
    size_bytes: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "label": self.label,
            "description": self.description,
            "installed": self.installed,
            "size_bytes": self.size_bytes,
        }


ProgressCallback = Callable[[str, float | None, str], None]


def assert_model_installed(model_id: str) -> None:
    for entry in list_model_entries():
        if entry.id == model_id:
            if entry.installed:
                return
            raise ModelNotInstalledError(model_id, entry.label)
    raise ValueError(f"Unknown model id: {model_id}")


def required_models_for_labeling(
    *,
    pipeline_mode: str,
    segmentation_model: str | None,
    detection_model: str = "florence-2-base",
) -> list[str]:
    from backend.ai.registry import is_sam3_model

    if pipeline_mode == "detection":
        return [detection_model]

    model_id = (segmentation_model or "").strip()
    if not model_id or model_id == "none":
        return []

    if is_sam3_model(model_id):
        return [model_id]

    return [model_id, detection_model]


def assert_labeling_models_installed(
    *,
    pipeline_mode: str,
    segmentation_model: str | None,
    detection_model: str = "florence-2-base",
) -> None:
    for model_id in required_models_for_labeling(
        pipeline_mode=pipeline_mode,
        segmentation_model=segmentation_model,
        detection_model=detection_model,
    ):
        assert_model_installed(model_id)


def _checkpoint_size(path: Path) -> int | None:
    if path.is_file():
        return path.stat().st_size
    return None


def _hf_hub_cache_dir() -> Path:
    hub = HF_CACHE_DIR / "hub"
    hub.mkdir(parents=True, exist_ok=True)
    return hub


def _hf_cache_dirs() -> list[Path]:
    dirs: list[Path] = [_hf_hub_cache_dir()]
    legacy = Path.home() / ".cache" / "huggingface" / "hub"
    if legacy.is_dir() and legacy not in dirs:
        dirs.append(legacy)
    return dirs


def _hf_repo_cache_folder(repo_id: str, cache_dir: Path) -> Path:
    return cache_dir / f"models--{repo_id.replace('/', '--')}"


def _hf_cached_file_path(repo_id: str, filename: str, cache_dir: Path) -> Path | None:
    try:
        from huggingface_hub import try_to_load_from_cache

        raw = try_to_load_from_cache(
            repo_id,
            filename,
            cache_dir=str(cache_dir),
        )
        if raw is None:
            return None
        path = Path(raw)
        if not path.is_file():
            return None
        if path.stat().st_size <= 0:
            return None
        return path
    except Exception:
        return None


def _snapshot_candidates(repo_id: str, cache_dir: Path) -> list[Path]:
    """Return likely snapshot directories in preferred-revision order."""
    repo_dir = _hf_repo_cache_folder(repo_id, cache_dir)
    snapshots_dir = repo_dir / "snapshots"
    candidates: list[Path] = []

    cached_config = _hf_cached_file_path(repo_id, "config.json", cache_dir)
    if cached_config is not None:
        candidates.append(cached_config.parent)

    main_ref = repo_dir / "refs" / "main"
    try:
        revision = main_ref.read_text(encoding="utf-8").strip()
    except OSError:
        revision = ""
    if revision:
        candidates.append(snapshots_dir / revision)

    try:
        snapshots = sorted(
            (path for path in snapshots_dir.iterdir() if path.is_dir()),
            key=lambda path: path.stat().st_mtime_ns,
            reverse=True,
        )
    except OSError:
        snapshots = []
    candidates.extend(snapshots)

    unique: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        absolute = candidate.absolute()
        if absolute not in seen:
            seen.add(absolute)
            unique.append(absolute)
    return unique


def _complete_hf_snapshot(snapshot_dir: Path) -> bool:
    config_path = snapshot_dir / "config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    if not isinstance(config, dict) or not config:
        return False

    for pattern in _HF_WEIGHT_PATTERNS:
        try:
            weights = snapshot_dir.glob(pattern)
            if any(
                weight.is_file() and weight.stat().st_size >= _MIN_HF_WEIGHT_BYTES
                for weight in weights
            ):
                return True
        except OSError:
            continue
    return False


def resolve_hf_snapshot(repo_id: str) -> Path | None:
    """Find a complete local snapshot across release and legacy HF caches."""
    for cache_dir in _hf_cache_dirs():
        for snapshot_dir in _snapshot_candidates(repo_id, cache_dir):
            if _complete_hf_snapshot(snapshot_dir):
                return snapshot_dir
    return None


def _is_hf_model_cached(repo_id: str) -> bool:
    return resolve_hf_snapshot(repo_id) is not None


def _remove_partial_hf_repo(repo_id: str, cache_dir: Path) -> None:
    folder = _hf_repo_cache_folder(repo_id, cache_dir)
    if folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
        logger.info("Removed partial Hugging Face cache for %s at %s", repo_id, folder)


def _hf_cache_size_bytes(repo_id: str) -> int | None:
    """Size of one cached snapshot only — avoids scan_cache_dir() on every list."""
    try:
        snapshot_dir = resolve_hf_snapshot(repo_id)
        if snapshot_dir is None:
            return None
        total = sum(
            file.stat().st_size for file in snapshot_dir.rglob("*") if file.is_file()
        )
        if total > 0:
            return total
        return None
    except Exception:
        return None


def _download_hf_repo(repo_id: str, on_progress: ProgressCallback | None) -> None:
    if _is_hf_model_cached(repo_id):
        _emit(on_progress, "complete", 100.0, "Already installed")
        return

    from huggingface_hub import snapshot_download

    from backend.ai.hf_hub_windows import force_copy_mode, is_windows_hf_cache_error

    for hub_dir in _hf_cache_dirs():
        force_copy_mode(hub_dir)
    cache_dir_path = _hf_hub_cache_dir()
    _remove_partial_hf_repo(repo_id, cache_dir_path)

    cache_dir = str(cache_dir_path)

    from backend.ai.hf_download_progress import huggingface_download_progress

    def _report_hf_progress(percent: float | None, message: str) -> None:
        _emit(on_progress, "download", percent, message)

    try:
        with huggingface_download_progress(
            _report_hf_progress,
            repo_id=repo_id,
            cache_dir=cache_dir_path,
            token=HF_TOKEN or None,
        ):
            snapshot_download(
                repo_id,
                cache_dir=cache_dir,
                token=HF_TOKEN or None,
            )
    except OSError as exc:
        _remove_partial_hf_repo(repo_id, cache_dir_path)
        if is_windows_hf_cache_error(exc):
            raise RuntimeError(
                f"Could not install {repo_id}: Windows blocked writing to the Hugging Face "
                f"cache. Partial cache was cleared — try Install again. Cache: {cache_dir}"
            ) from exc
        raise RuntimeError(
            f"Could not download {repo_id}. Check your internet connection and "
            f"try again. Cache folder: {cache_dir}. Details: {exc}"
        ) from exc
    except Exception as exc:
        _remove_partial_hf_repo(repo_id, cache_dir_path)
        if is_windows_hf_cache_error(exc):
            raise RuntimeError(
                f"Could not install {repo_id}: Windows blocked writing to the Hugging Face "
                f"cache. Partial cache was cleared — try Install again. Cache: {cache_dir}"
            ) from exc
        raise RuntimeError(
            f"Could not download {repo_id}. Check your internet connection and "
            f"try again. Cache folder: {cache_dir}. Details: {exc}"
        ) from exc

    if not _is_hf_model_cached(repo_id):
        _remove_partial_hf_repo(repo_id, cache_dir_path)
        raise RuntimeError(
            f"Download finished but {repo_id} is incomplete in {cache_dir}. "
            "Try Install again."
        )
    _emit(on_progress, "complete", 100.0, "Download complete")


def _delete_hf_cache(repo_id: str) -> None:
    from huggingface_hub import scan_cache_dir

    cache_dir = str(_hf_hub_cache_dir())
    cache = scan_cache_dir(cache_dir=cache_dir)
    revision_hashes: list[str] = []
    for repo in cache.repos:
        if repo.repo_id == repo_id:
            revision_hashes.extend(revision.commit_hash for revision in repo.revisions)

    if not revision_hashes:
        hub = _hf_hub_cache_dir()
        _remove_partial_hf_repo(repo_id, hub)
        legacy = Path.home() / ".cache" / "huggingface" / "hub"
        if legacy.is_dir():
            _remove_partial_hf_repo(repo_id, legacy)
        logger.info("Removed Hugging Face cache for %s", repo_id)
        return

    strategy = cache.delete_revisions(*revision_hashes)
    strategy.execute()
    logger.info("Removed Hugging Face cache for %s", repo_id)


def _repo_id_for_model(model_id: str) -> str | None:
    if model_id in FLORENCE_MODELS:
        return FLORENCE_MODELS[model_id].hf_model_id
    if model_id == CLIP_MODEL_ID:
        return RETRIEVAL_CLIP_MODEL
    return None


def _sam2_entry(spec_id: str) -> ModelCatalogEntry:
    spec = SAM2_MODELS[spec_id]
    checkpoint = CHECKPOINTS_DIR / spec.checkpoint_file
    installed = is_sam2_checkpoint_installed(spec)
    return ModelCatalogEntry(
        id=spec.id,
        category="sam2",
        label=sam2_catalog_label(spec),
        description="Segmentation model checkpoint",
        installed=installed,
        size_bytes=_checkpoint_size(checkpoint) if installed else None,
    )


def _sam3_entry(spec_id: str) -> ModelCatalogEntry:
    spec = SAM3_MODELS[spec_id]
    checkpoint = CHECKPOINTS_DIR / spec.checkpoint_file
    installed = is_sam3_checkpoint_installed(spec)
    return ModelCatalogEntry(
        id=spec.id,
        category="sam3",
        label="SAM 3.1",
        description="Text-prompt segmentation. Copy sam3.1_multiplex.pt into the checkpoints folder.",
        installed=installed,
        size_bytes=_checkpoint_size(checkpoint) if installed else None,
    )


def _florence_entry(spec_id: str) -> ModelCatalogEntry:
    spec = FLORENCE_MODELS[spec_id]
    installed = _is_hf_model_cached(spec.hf_model_id)
    size_bytes = _hf_cache_size_bytes(spec.hf_model_id) if installed else None
    return ModelCatalogEntry(
        id=spec.id,
        category="florence",
        label=_FLORENCE_LABELS.get(spec.id, spec.id),
        description="Detection and captioning model (Hugging Face)",
        installed=installed,
        size_bytes=size_bytes,
    )


def _clip_entry() -> ModelCatalogEntry:
    installed = _is_hf_model_cached(RETRIEVAL_CLIP_MODEL)
    size_bytes = _hf_cache_size_bytes(RETRIEVAL_CLIP_MODEL) if installed else None
    return ModelCatalogEntry(
        id=CLIP_MODEL_ID,
        category="clip",
        label="CLIP (web download filter)",
        description="Semantic filter for web image downloads",
        installed=installed,
        size_bytes=size_bytes,
    )


def list_model_entries() -> list[ModelCatalogEntry]:
    entries: list[ModelCatalogEntry] = []
    for spec_id in SAM2_MODELS:
        entries.append(_sam2_entry(spec_id))
    for spec_id in SAM3_MODELS:
        entry = _sam3_entry(spec_id)
        if entry.installed or SAM3_DOWNLOAD_ENABLED:
            entries.append(entry)
    for spec_id in FLORENCE_MODELS:
        entries.append(_florence_entry(spec_id))
    entries.append(_clip_entry())
    return entries


def list_models_status() -> dict[str, Any]:
    entries = list_model_entries()
    installed_count = sum(1 for entry in entries if entry.installed)
    total_bytes = sum(entry.size_bytes or 0 for entry in entries if entry.installed)
    return {
        "type": "models_status",
        "models": [entry.to_dict() for entry in entries],
        "checkpoints_dir": str(CHECKPOINTS_DIR),
        "hf_cache_dir": str(HF_CACHE_DIR),
        "installed_count": installed_count,
        "total_size_bytes": total_bytes,
    }


def _emit(
    callback: ProgressCallback | None,
    phase: str,
    percent: float | None,
    message: str,
) -> None:
    if callback is not None:
        callback(phase, percent, message)


def _download_florence(spec: FlorenceSpec, on_progress: ProgressCallback | None) -> None:
    _download_hf_repo(spec.hf_model_id, on_progress)


def _download_clip(on_progress: ProgressCallback | None) -> None:
    repo_id = RETRIEVAL_CLIP_MODEL.strip()
    if not repo_id:
        raise RuntimeError("RETRIEVAL_CLIP_MODEL is empty in configuration.")
    _download_hf_repo(repo_id, on_progress)


def download_model(model_id: str, on_progress: ProgressCallback | None = None) -> None:
    """Download model artifacts without loading into VRAM."""
    from backend.ai.loaders.sam2 import download_sam2_checkpoint
    from backend.ai.loaders.sam3 import download_sam3_checkpoint

    if model_id in SAM2_MODELS:
        download_sam2_checkpoint(SAM2_MODELS[model_id], on_progress=on_progress)
        return

    if model_id in SAM3_MODELS:
        if not SAM3_DOWNLOAD_ENABLED:
            raise ValueError(
                "SAM 3.1 cannot be downloaded from the app yet. "
                f"Place {SAM3_MODELS[model_id].checkpoint_file} in {CHECKPOINTS_DIR} "
                "if you have the checkpoint."
            )
        download_sam3_checkpoint(SAM3_MODELS[model_id], on_progress=on_progress)
        return

    if model_id in FLORENCE_MODELS:
        _download_florence(FLORENCE_MODELS[model_id], on_progress)
        return

    if model_id == CLIP_MODEL_ID:
        _download_clip(on_progress)
        return

    raise ValueError(f"Unknown model id: {model_id}")


def uninstall_model(model_id: str) -> None:
    """Remove local model artifacts without touching the runtime."""
    if model_id in SAM2_MODELS:
        spec = SAM2_MODELS[model_id]
        if not is_sam2_checkpoint_installed(spec):
            raise FileNotFoundError(f"{spec.checkpoint_file} is not installed")
        checkpoint = CHECKPOINTS_DIR / spec.checkpoint_file
        checkpoint.unlink(missing_ok=True)
        logger.info("Removed SAM 2 checkpoint %s", checkpoint)
        return

    if model_id in SAM3_MODELS:
        spec = SAM3_MODELS[model_id]
        if not is_sam3_checkpoint_installed(spec):
            raise FileNotFoundError(f"{spec.checkpoint_file} is not installed")
        checkpoint = CHECKPOINTS_DIR / spec.checkpoint_file
        checkpoint.unlink(missing_ok=True)
        logger.info("Removed SAM 3 checkpoint %s", checkpoint)
        return

    repo_id = _repo_id_for_model(model_id)
    if repo_id is None:
        raise ValueError(f"Unknown model id: {model_id}")
    if not _is_hf_model_cached(repo_id):
        raise FileNotFoundError(f"{repo_id} is not installed")
    _delete_hf_cache(repo_id)
