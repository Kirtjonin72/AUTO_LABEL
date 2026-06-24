from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

DetectionModelId = Literal["florence-2-base", "florence-2-large"]
SegmentationModelId = Literal[
    "sam2-tiny",
    "sam2-small",
    "sam2-base-plus",
    "sam2-large",
    "sam3.1",
]
DeviceKind = Literal["cuda", "cpu"]


@dataclass(frozen=True)
class EngineConfig:
    detection_model: DetectionModelId | None
    segmentation_model: SegmentationModelId | None
    device: DeviceKind = "cuda"
    dtype: str = "float16"
    inference_max_side: int = 0

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "EngineConfig":
        from backend.ai.registry import normalize_segmentation_model_id

        max_side_raw = payload.get("inference_max_side")
        if max_side_raw is None:
            inference_max_side = 0
        else:
            try:
                inference_max_side = int(max_side_raw)
            except (TypeError, ValueError):
                inference_max_side = 0

        return cls(
            detection_model=payload.get("detection_model"),
            segmentation_model=normalize_segmentation_model_id(payload.get("segmentation_model")),
            device=payload.get("device", "cuda"),
            dtype=payload.get("dtype", "float16"),
            inference_max_side=inference_max_side,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "detection_model": self.detection_model,
            "segmentation_model": self.segmentation_model,
            "device": self.device,
            "dtype": self.dtype,
            "inference_max_side": self.inference_max_side,
        }
