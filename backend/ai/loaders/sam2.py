from __future__ import annotations

import logging
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from backend.ai.model_errors import ModelNotInstalledError
from backend.ai.registry import SAM2_MODELS, Sam2Spec, sam2_config_path, sam2_download_url
from backend.config import CHECKPOINTS_DIR

logger = logging.getLogger(__name__)

_MIN_CKPT_BYTES = 1_000_000

ProgressCallback = Callable[[str, float | None, str], None]

_SAM2_LABELS = {
    "sam2-tiny": "SAM 2.1 Tiny",
    "sam2-small": "SAM 2.1 Small",
    "sam2-base-plus": "SAM 2.1 Base+",
    "sam2-large": "SAM 2.1 Large",
}


def sam2_catalog_label(spec: Sam2Spec) -> str:
    return _SAM2_LABELS.get(spec.id, f"SAM 2.1 {spec.title}")


def is_sam2_checkpoint_installed(spec: Sam2Spec) -> bool:
    dest = CHECKPOINTS_DIR / spec.checkpoint_file
    return dest.is_file() and dest.stat().st_size >= _MIN_CKPT_BYTES


def require_sam2_checkpoint(spec: Sam2Spec) -> Path:
    if not is_sam2_checkpoint_installed(spec):
        label = sam2_catalog_label(spec)
        raise ModelNotInstalledError(spec.id, label)
    return CHECKPOINTS_DIR / spec.checkpoint_file


def download_sam2_checkpoint(
    spec: Sam2Spec,
    on_progress: ProgressCallback | None = None,
) -> Path:
    dest = CHECKPOINTS_DIR / spec.checkpoint_file
    if is_sam2_checkpoint_installed(spec):
        if on_progress is not None:
            on_progress("complete", 100.0, "Already installed")
        return dest

    logger.info("Downloading SAM 2.1 checkpoint: %s", spec.checkpoint_file)
    if on_progress is not None:
        on_progress("download", 0.0, f"Downloading {spec.checkpoint_file}...")

    tmp = dest.with_suffix(dest.suffix + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)

    def _reporthook(blocknum: int, blocksize: int, totalsize: int) -> None:
        if on_progress is None or totalsize <= 0:
            return
        downloaded = min(blocknum * blocksize, totalsize)
        percent = downloaded * 100.0 / totalsize
        on_progress("download", percent, f"Downloading {spec.checkpoint_file}...")

    urllib.request.urlretrieve(sam2_download_url(spec), tmp, reporthook=_reporthook)
    tmp.replace(dest)

    if on_progress is not None:
        on_progress("complete", 100.0, "Download complete")
    return dest


class Sam2ModelHandle:
    def __init__(self, spec: Sam2Spec, device: str) -> None:
        self.spec = spec
        self.device = device
        self.predictor: Any = None

    def load(self) -> None:
        if self.predictor is not None:
            return

        from sam2.build_sam import build_sam2
        from sam2.sam2_image_predictor import SAM2ImagePredictor

        checkpoint = require_sam2_checkpoint(self.spec)
        config_path = sam2_config_path(self.spec)

        logger.info("Loading SAM 2.1: %s", self.spec.id)
        model = build_sam2(str(config_path), str(checkpoint), device=self.device)
        self.predictor = SAM2ImagePredictor(model)

    def unload(self) -> None:
        self.predictor = None


def create_sam2_handle(model_id: str, device: str) -> Sam2ModelHandle:
    spec = SAM2_MODELS[model_id]
    return Sam2ModelHandle(spec, device)
