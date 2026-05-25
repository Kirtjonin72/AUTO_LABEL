from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

import torch

from backend.ai.registry import SAM3_MODELS, Sam3Spec
from backend.ai.sam3_platform import ensure_sam3_importable
from backend.config import CHECKPOINTS_DIR

logger = logging.getLogger(__name__)

_MIN_CKPT_BYTES = 1_000_000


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

        checkpoint = _ensure_checkpoint(self.spec)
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


def _ensure_checkpoint(spec: Sam3Spec) -> Path:
    dest = CHECKPOINTS_DIR / spec.checkpoint_file
    if dest.is_file() and dest.stat().st_size >= _MIN_CKPT_BYTES:
        return dest

    from sam3.model_builder import download_ckpt_from_hf

    logger.info("Downloading SAM 3.1 checkpoint from Hugging Face...")
    try:
        downloaded = Path(download_ckpt_from_hf(version=spec.hf_version))
    except Exception as exc:
        raise RuntimeError(
            "SAM 3.1 checkpoint not found locally and automatic download failed. "
            f"Place {spec.checkpoint_file} in {CHECKPOINTS_DIR} "
            "(bundle it with the app installer). "
            "Hugging Face access is only required when building the release, not for end users. "
            f"Original error: {exc}"
        ) from exc

    if downloaded.resolve() != dest.resolve():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(downloaded, dest)
    return dest


def create_sam3_handle(model_id: str, device: str) -> Sam3ModelHandle:
    spec = SAM3_MODELS[model_id]
    return Sam3ModelHandle(spec, device)
