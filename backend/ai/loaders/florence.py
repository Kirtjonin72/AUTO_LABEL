from __future__ import annotations

import logging
from typing import Any

import torch
from transformers import AutoProcessor, Florence2ForConditionalGeneration

from backend.ai.registry import FLORENCE_MODELS, FlorenceSpec

logger = logging.getLogger(__name__)


class FlorenceModelHandle:
    def __init__(self, spec: FlorenceSpec, device: str, dtype: torch.dtype) -> None:
        self.spec = spec
        self.device = device
        self.dtype = dtype
        self.model: Any = None
        self.processor: Any = None

    def load(self) -> None:
        if self.model is not None:
            return

        from backend.ai.model_catalog import assert_model_installed

        assert_model_installed(self.spec.id)
        logger.info("Loading Florence-2: %s", self.spec.hf_model_id)
        self.processor = AutoProcessor.from_pretrained(
            self.spec.hf_model_id,
            local_files_only=True,
        )
        self.model = Florence2ForConditionalGeneration.from_pretrained(
            self.spec.hf_model_id,
            torch_dtype=self.dtype,
            local_files_only=True,
        ).to(self.device)
        self.model.eval()

    def unload(self) -> None:
        self.model = None
        self.processor = None


def create_florence_handle(model_id: str, device: str, dtype: str) -> FlorenceModelHandle:
    spec = FLORENCE_MODELS[model_id]
    torch_dtype = torch.float16 if dtype == "float16" else torch.float32
    return FlorenceModelHandle(spec, device, torch_dtype)
