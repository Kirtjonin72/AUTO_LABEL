from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from backend.ai.model_errors import ModelNotInstalledError
from backend.ai.registry import SAM3_MODELS, Sam3Spec
from backend.ai.sam3_platform import ensure_sam3_importable
from backend.config import CHECKPOINTS_DIR

logger = logging.getLogger(__name__)

_MIN_CKPT_BYTES = 1_000_000

ProgressCallback = Callable[[str, float | None, str], None]


def is_sam3_checkpoint_installed(spec: Sam3Spec) -> bool:
    dest = CHECKPOINTS_DIR / spec.checkpoint_file
    return dest.is_file() and dest.stat().st_size >= _MIN_CKPT_BYTES


def require_sam3_checkpoint(spec: Sam3Spec) -> Path:
    if not is_sam3_checkpoint_installed(spec):
        raise ModelNotInstalledError(spec.id, "SAM 3.1")
    return CHECKPOINTS_DIR / spec.checkpoint_file


def _sam3_repo_id(spec: Sam3Spec) -> str:
    # Mirrors sam3.model_builder.download_ckpt_from_hf's version -> repo map.
    return f"facebook/{spec.hf_version}"


def _is_gated_access_error(exc: Exception) -> bool:
    try:
        from huggingface_hub.errors import (
            GatedRepoError,
            RepositoryNotFoundError,
        )

        # HF answers 401/403 for gated repos, and hides them behind 404
        # (RepositoryNotFoundError) when the request is unauthenticated.
        if isinstance(exc, (GatedRepoError, RepositoryNotFoundError)):
            return True
    except ImportError:
        pass
    text = str(exc).lower()
    return "gated" in text or "401" in text or "403" in text


def download_sam3_checkpoint(
    spec: Sam3Spec,
    on_progress: ProgressCallback | None = None,
) -> Path:
    dest = CHECKPOINTS_DIR / spec.checkpoint_file
    if is_sam3_checkpoint_installed(spec):
        if on_progress is not None:
            on_progress("complete", 100.0, "Already installed")
        return dest

    from huggingface_hub import hf_hub_download

    from backend.ai.hf_download_progress import huggingface_download_progress
    from backend.config import HF_CACHE_DIR, HF_TOKEN, USER_ENV_PATH

    repo_id = _sam3_repo_id(spec)
    logger.info("Downloading SAM 3.1 checkpoint from %s...", repo_id)
    if on_progress is not None:
        on_progress("download", None, "Downloading SAM 3.1 from Hugging Face...")

    def _report(percent: float | None, message: str) -> None:
        if on_progress is not None:
            on_progress("download", percent, message)

    try:
        with huggingface_download_progress(
            _report,
            repo_id=repo_id,
            cache_dir=HF_CACHE_DIR / "hub",
            token=HF_TOKEN or None,
        ):
            downloaded = Path(
                hf_hub_download(
                    repo_id=repo_id,
                    filename=spec.checkpoint_file,
                    token=HF_TOKEN or None,
                )
            )
    except Exception as exc:
        if _is_gated_access_error(exc):
            raise RuntimeError(
                "SAM 3.1 is a gated model on Hugging Face. To install it: "
                f"1) request access at https://huggingface.co/{repo_id} with your "
                "Hugging Face account, 2) create an access token at "
                "https://huggingface.co/settings/tokens, and 3) add "
                f"HF_TOKEN=<your token> to {USER_ENV_PATH} and restart AUTOLABEL. "
                "Then tap Install again."
            ) from exc
        raise RuntimeError(
            f"SAM 3.1 download failed. Check your internet connection and "
            f"Hugging Face access, then try Install again. Original error: {exc}"
        ) from exc

    if downloaded.resolve() != dest.resolve():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(downloaded, dest)

    if on_progress is not None:
        on_progress("complete", 100.0, "Download complete")
    return dest


class Sam3ModelHandle:
    def __init__(self, spec: Sam3Spec, device: str) -> None:
        self.spec = spec
        self.device = device
        self.model: Any = None
        self.processor: Any = None

    def load(self) -> None:
        if self.model is not None:
            return

        ensure_sam3_importable()
        from sam3.model.sam3_image_processor import Sam3Processor
        from sam3.model_builder import build_sam3_image_model

        checkpoint = require_sam3_checkpoint(self.spec)
        logger.info("Loading SAM 3.1 from %s", checkpoint)
        self.model = build_sam3_image_model(
            device=self.device,
            checkpoint_path=str(checkpoint),
            load_from_HF=False,
            enable_segmentation=True,
            enable_inst_interactivity=True,
        )
        self.processor = Sam3Processor(self.model, device=self.device)

    def unload(self) -> None:
        self.processor = None
        self.model = None


def create_sam3_handle(model_id: str, device: str) -> Sam3ModelHandle:
    spec = SAM3_MODELS[model_id]
    return Sam3ModelHandle(spec, device)
