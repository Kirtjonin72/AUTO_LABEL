from __future__ import annotations

import gc
import logging
from typing import Any

import torch

from backend.ai.loaders import FlorenceModelHandle, Sam2ModelHandle, create_florence_handle, create_sam2_handle
from backend.ai.types import EngineConfig
from backend.config import DEFAULT_ENGINE_CONFIG

logger = logging.getLogger(__name__)


def _release_vram() -> None:
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


class AIEngineFactory:
    """Lazy-loads Florence-2 and SAM 2 on demand and offloads VRAM on config changes."""

    def __init__(self) -> None:
        self._config = EngineConfig.from_payload(DEFAULT_ENGINE_CONFIG)
        self._florence: FlorenceModelHandle | None = None
        self._sam2: Sam2ModelHandle | None = None

    @property
    def config(self) -> EngineConfig:
        return self._config

    def update_config(self, payload: dict[str, Any]) -> EngineConfig:
        new_config = EngineConfig.from_payload({**self._config.to_dict(), **payload})
        if new_config.detection_model != self._config.detection_model:
            self._offload_florence()
        if new_config.segmentation_model != self._config.segmentation_model:
            self._offload_sam2()
        self._config = new_config
        return self._config

    def get_florence(self) -> FlorenceModelHandle:
        model_id = self._config.detection_model
        if not model_id:
            raise RuntimeError("No detection model configured")

        if self._florence is None or self._florence.spec.id != model_id:
            self._offload_florence()
            self._florence = create_florence_handle(
                model_id,
                self._resolve_device(),
                self._config.dtype,
            )

        self._florence.load()
        return self._florence

    def get_sam2(self) -> Sam2ModelHandle:
        model_id = self._config.segmentation_model
        if not model_id:
            raise RuntimeError("No segmentation model configured")

        if self._sam2 is None or self._sam2.spec.id != model_id:
            self._offload_sam2()
            self._sam2 = create_sam2_handle(model_id, self._resolve_device())

        self._sam2.load()
        return self._sam2

    def offload_all(self) -> None:
        self._offload_florence()
        self._offload_sam2()

    def status(self) -> dict[str, Any]:
        return {
            "config": self._config.to_dict(),
            "loaded": {
                "florence": self._florence is not None and self._florence.model is not None,
                "sam2": self._sam2 is not None and self._sam2.predictor is not None,
            },
        }

    def _resolve_device(self) -> str:
        if self._config.device == "cuda" and torch.cuda.is_available():
            return "cuda"
        return "cpu"

    def _offload_florence(self) -> None:
        if self._florence is None:
            return
        logger.info("Offloading Florence-2 from VRAM")
        self._florence.unload()
        del self._florence
        self._florence = None
        _release_vram()

    def _offload_sam2(self) -> None:
        if self._sam2 is None:
            return
        logger.info("Offloading SAM 2 from VRAM")
        self._sam2.unload()
        del self._sam2
        self._sam2 = None
        _release_vram()
