"""Model catalog: install status and explicit downloads without loading VRAM."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.ai.loaders.sam2 import is_sam2_checkpoint_installed, sam2_catalog_label
from backend.ai.loaders.sam3 import is_sam3_checkpoint_installed
from backend.ai.registry import FLORENCE_MODELS, SAM2_MODELS, SAM3_MODELS, FlorenceSpec
from backend.config import CHECKPOINTS_DIR, RETRIEVAL_CLIP_MODEL

logger = logging.getLogger(__name__)

CLIP_MODEL_ID = "clip-retrieval"

from backend.ai.model_errors import ModelNotInstalledError

_FLORENCE_LABELS = {
    "florence-2-base": "Florence-2 Base",
    "florence-2-large": "Florence-2 Large",
}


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


def _is_hf_model_cached(repo_id: str) -> bool:
    try:
        from huggingface_hub import try_to_load_from_cache

        return try_to_load_from_cache(repo_id, "config.json") is not None
    except Exception:
        return False


def _hf_cache_size_bytes(repo_id: str) -> int | None:
    """Size of one cached snapshot only — avoids scan_cache_dir() on every list."""
    try:
        from huggingface_hub import try_to_load_from_cache

        cached_path = try_to_load_from_cache(repo_id, "config.json")
        if cached_path is None:
            return None
        snapshot_dir = Path(cached_path).resolve().parent
        total = sum(
            file.stat().st_size for file in snapshot_dir.rglob("*") if file.is_file()
        )
        return total if total > 0 else None
    except Exception:
        return None


def _delete_hf_cache(repo_id: str) -> None:
    from huggingface_hub import scan_cache_dir

    cache = scan_cache_dir()
    revision_hashes: list[str] = []
    for repo in cache.repos:
        if repo.repo_id == repo_id:
            revision_hashes.extend(revision.commit_hash for revision in repo.revisions)

    if not revision_hashes:
        raise FileNotFoundError(f"No cached files found for {repo_id}")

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
        description="Segmentation model checkpoint",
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
        entries.append(_sam3_entry(spec_id))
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
    if _is_hf_model_cached(spec.hf_model_id):
        _emit(on_progress, "complete", 100.0, "Already installed")
        return

    from huggingface_hub import snapshot_download

    _emit(on_progress, "download", None, f"Downloading {spec.hf_model_id}...")
    snapshot_download(spec.hf_model_id)
    _emit(on_progress, "complete", 100.0, "Download complete")


def _download_clip(on_progress: ProgressCallback | None) -> None:
    if _is_hf_model_cached(RETRIEVAL_CLIP_MODEL):
        _emit(on_progress, "complete", 100.0, "Already installed")
        return

    from huggingface_hub import snapshot_download

    _emit(on_progress, "download", None, f"Downloading {RETRIEVAL_CLIP_MODEL}...")
    snapshot_download(RETRIEVAL_CLIP_MODEL)
    _emit(on_progress, "complete", 100.0, "Download complete")


def download_model(model_id: str, on_progress: ProgressCallback | None = None) -> None:
    """Download model artifacts without loading into VRAM."""
    from backend.ai.loaders.sam2 import download_sam2_checkpoint
    from backend.ai.loaders.sam3 import download_sam3_checkpoint

    if model_id in SAM2_MODELS:
        download_sam2_checkpoint(SAM2_MODELS[model_id], on_progress=on_progress)
        return

    if model_id in SAM3_MODELS:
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
