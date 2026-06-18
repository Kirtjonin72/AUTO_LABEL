from __future__ import annotations

import logging
import urllib.request
from pathlib import Path
from typing import Any

import torch

from backend.ai.registry import SAM2_MODELS, Sam2Spec, sam2_config_path, sam2_download_url
from backend.config import CHECKPOINTS_DIR

logger = logging.getLogger(__name__)

_MIN_CKPT_BYTES = 1_000_000


class Sam2ModelHandle:
    def __init__(self, spec: Sam2Spec, device: str) -> None:
        self.spec = spec
        self.device = device
        self.predictor: Any = None
        self._mask_generator: Any = None

    def load(self) -> None:
        if self.predictor is not None:
            return

        from sam2.build_sam import build_sam2
        from sam2.sam2_image_predictor import SAM2ImagePredictor

        checkpoint = _ensure_checkpoint(self.spec)
        config_path = sam2_config_path(self.spec)

        logger.info("Loading SAM 2.1: %s", self.spec.id)
        model = build_sam2(str(config_path), str(checkpoint), device=self.device)
        self.predictor = SAM2ImagePredictor(model)

    def get_mask_generator(self) -> Any:
        if self.predictor is None:
            raise RuntimeError("SAM 2.1 must be loaded before generating automatic masks")

        if self._mask_generator is None:
            from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator

            self._mask_generator = SAM2AutomaticMaskGenerator(
                self.predictor.model,
                points_per_side=12,
                pred_iou_thresh=0.86,
                stability_score_thresh=0.92,
                min_mask_region_area=100,
            )
        return self._mask_generator

    def unload(self) -> None:
        self.predictor = None
        self._mask_generator = None


def _ensure_checkpoint(spec: Sam2Spec) -> Path:
    dest = CHECKPOINTS_DIR / spec.checkpoint_file
    if dest.is_file() and dest.stat().st_size >= _MIN_CKPT_BYTES:
        return dest

    logger.info("Downloading SAM 2.1 checkpoint: %s", spec.checkpoint_file)
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(sam2_download_url(spec), tmp)
    tmp.replace(dest)
    return dest


def create_sam2_handle(model_id: str, device: str) -> Sam2ModelHandle:
    spec = SAM2_MODELS[model_id]
    return Sam2ModelHandle(spec, device)
