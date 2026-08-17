from __future__ import annotations

import gc
import logging
from typing import Any

import torch

from backend.ai.loaders import (
    FlorenceModelHandle,
    Sam2ModelHandle,
    Sam3ModelHandle,
    create_florence_handle,
    create_sam2_handle,
    create_sam3_handle,
)
from backend.ai.registry import is_sam2_model, is_sam3_model, normalize_segmentation_model_id
from backend.ai.types import EngineConfig
from backend.config import DEFAULT_ENGINE_CONFIG

logger = logging.getLogger(__name__)


def _release_vram() -> None:
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


class AIEngineFactory:
    """Lazy-loads Florence-2 and SAM 2.1 / SAM 3.1 on demand."""

    def __init__(self) -> None:
        self._config = EngineConfig.from_payload(DEFAULT_ENGINE_CONFIG)
        self._florence: FlorenceModelHandle | None = None
        self._sam2: Sam2ModelHandle | None = None
        self._sam3: Sam3ModelHandle | None = None

    @property
    def config(self) -> EngineConfig:
        return self._config

    def update_config(self, payload: dict[str, Any]) -> EngineConfig:
        if "segmentation_model" in payload:
            payload = {
                **payload,
                "segmentation_model": normalize_segmentation_model_id(
                    payload.get("segmentation_model")
                ),
            }
        new_config = EngineConfig.from_payload({**self._config.to_dict(), **payload})
        if new_config.detection_model != self._config.detection_model:
            self._offload_florence()
        if new_config.segmentation_model != self._config.segmentation_model:
            self._offload_segmentation()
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
        if not model_id or not is_sam2_model(model_id):
            raise RuntimeError("SAM 2.1 is not the configured segmentation model")

        if self._sam2 is None or self._sam2.spec.id != model_id:
            self._offload_segmentation()
            self._sam2 = create_sam2_handle(model_id, self._resolve_device())

        self._sam2.load()
        return self._sam2

    def get_sam2_point_helper(self, model_id: str = "sam2-small") -> Sam2ModelHandle:
        """SAM 2 for editor point clicks when SAM 3.1 interactive mode is unavailable."""
        if self._sam2 is None or self._sam2.spec.id != model_id:
            if self._sam2 is not None:
                self._sam2.unload()
                self._sam2 = None
            self._sam2 = create_sam2_handle(model_id, self._resolve_device())

        self._sam2.load()
        return self._sam2

    def offload_sam3_only(self) -> None:
        if self._sam3 is not None:
            logger.info("Offloading SAM 3.1 from VRAM")
            self._sam3.unload()
            del self._sam3
            self._sam3 = None
            _release_vram()

    def get_sam3(self) -> Sam3ModelHandle:
        model_id = self._config.segmentation_model
        if not model_id or not is_sam3_model(model_id):
            raise RuntimeError("SAM 3.1 is not the configured segmentation model")

        if self._sam3 is None or self._sam3.spec.id != model_id:
            self._offload_segmentation()
            self._sam3 = create_sam3_handle(model_id, self._resolve_device())

        self._sam3.load()
        return self._sam3

    def preload_labeling_models(self, pipeline_mode: str) -> None:
        """Load every model needed by a labeling run before image processing."""
        if pipeline_mode == "detection":
            self.get_florence()
            return

        model_id = self._config.segmentation_model
        if is_sam3_model(model_id):
            self.get_sam3()
            return
        if is_sam2_model(model_id):
            self.get_florence()
            self.get_sam2()
            return
        raise RuntimeError(
            f"{pipeline_mode.capitalize()} pipeline requires a segmentation model"
        )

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

    def _offload_segmentation(self) -> None:
        if self._sam2 is not None:
            logger.info("Offloading SAM 2.1 from VRAM")
            self._sam2.unload()
            del self._sam2
            self._sam2 = None
        if self._sam3 is not None:
            logger.info("Offloading SAM 3.1 from VRAM")
            self._sam3.unload()
            del self._sam3
            self._sam3 = None
        _release_vram()

    def release_labeling_memory(self) -> None:
        """Drop Florence/SAM from VRAM after batch labeling or export."""
        self._offload_florence()
        self._offload_segmentation()
