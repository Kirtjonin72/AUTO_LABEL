from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

PipelineMode = Literal["detection", "instance", "semantic", "panoptic"]


@dataclass
class PipelineRequest:
    pipeline_mode: PipelineMode
    output_dir: str
    prompt: str = ""
    classes: list[dict[str, Any]] = field(default_factory=list)
    engine_config: dict[str, Any] = field(default_factory=dict)
    image_paths: list[str] = field(default_factory=list)
    folder_path: str | None = None
    video_path: str | None = None
    frame_stride: int = 1
    export_formats: list[str] = field(default_factory=lambda: ["coco", "yolo"])

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "PipelineRequest":
        return cls(
            pipeline_mode=payload.get("pipeline_mode", "detection"),
            output_dir=str(payload["output_dir"]),
            prompt=str(payload.get("prompt", "")),
            classes=list(payload.get("classes") or []),
            engine_config=dict(payload.get("engine_config") or {}),
            image_paths=list(payload.get("image_paths") or []),
            folder_path=payload.get("folder_path"),
            video_path=payload.get("video_path"),
            frame_stride=int(payload.get("frame_stride", 1)),
            export_formats=list(payload.get("export_formats") or ["coco", "yolo"]),
        )
