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

        from backend.ai.model_catalog import assert_model_installed, resolve_hf_snapshot

        assert_model_installed(self.spec.id)
        snapshot_dir = resolve_hf_snapshot(self.spec.hf_model_id)
        if snapshot_dir is None:
            raise RuntimeError(
                f"Installed Florence snapshot is incomplete: {self.spec.hf_model_id}"
            )
        logger.info("Loading Florence-2 from %s", snapshot_dir)
        self.processor = AutoProcessor.from_pretrained(
            str(snapshot_dir),
            local_files_only=True,
        )
        self.model = Florence2ForConditionalGeneration.from_pretrained(
            str(snapshot_dir),
            torch_dtype=self.dtype,
            local_files_only=True,
        ).to(self.device)
        self.model.eval()
        if self.device == "cuda" and torch.cuda.is_available():
            torch.backends.cuda.matmul.allow_tf32 = True
            torch.backends.cudnn.allow_tf32 = True

    def unload(self) -> None:
        self.model = None
        self.processor = None


def create_florence_handle(model_id: str, device: str, dtype: str) -> FlorenceModelHandle:
    spec = FLORENCE_MODELS[model_id]
    # CPU float16 falls back to slow kernels. Florence-2 base was about 12x
    # slower in float16 than float32 on the same CPU image pass.
    if device == "cpu":
        torch_dtype = torch.float32
    else:
        torch_dtype = torch.float16 if dtype == "float16" else torch.float32
    return FlorenceModelHandle(spec, device, torch_dtype)
