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


def download_sam3_checkpoint(
    spec: Sam3Spec,
    on_progress: ProgressCallback | None = None,
) -> Path:
    dest = CHECKPOINTS_DIR / spec.checkpoint_file
    if is_sam3_checkpoint_installed(spec):
        if on_progress is not None:
            on_progress("complete", 100.0, "Already installed")
        return dest

    from sam3.model_builder import download_ckpt_from_hf

    logger.info("Downloading SAM 3.1 checkpoint from Hugging Face...")
    if on_progress is not None:
        on_progress("download", None, "Downloading SAM 3.1 from Hugging Face...")

    try:
        downloaded = Path(download_ckpt_from_hf(version=spec.hf_version))
    except Exception as exc:
        raise RuntimeError(
            f"SAM 3.1 download failed. Open the Models tab and tap Install, "
            f"or check your internet connection and Hugging Face access. "
            f"Original error: {exc}"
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
