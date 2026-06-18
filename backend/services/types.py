from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

PipelineMode = Literal["detection", "instance", "semantic", "panoptic"]


def _same_path(left: str, right: str) -> bool:
    try:
        return Path(left).resolve() == Path(right).resolve()
    except OSError:
        return left.rstrip("\\/") == right.rstrip("\\/")


@dataclass
class PipelineRequest:
    pipeline_mode: PipelineMode
    output_dir: str
    prompt: str = ""
    things_prompt: str = ""
    stuff_prompt: str = ""
    classes: list[dict[str, Any]] = field(default_factory=list)
    engine_config: dict[str, Any] = field(default_factory=dict)
    image_paths: list[str] = field(default_factory=list)
    folder_path: str | None = None
    video_path: str | None = None
    frame_stride: int = 1
    export_formats: list[str] = field(default_factory=list)
    in_place: bool = False
    project_id: str | None = None
    annotations_path: str | None = None
    max_images: int | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "PipelineRequest":
        project_id = payload.get("project_id")
        folder_path = payload.get("folder_path")
        annotations_path = None

        if project_id:
            from backend.services.project_service import ProjectService

            paths = ProjectService().dataset_paths(str(project_id))
            output_dir = str(paths.export_dir)
            annotations_path = str(paths.annotations_path)
            if not folder_path and paths.images_dir is not None:
                folder_path = str(paths.images_dir)
        else:
            output_dir = str(payload.get("output_dir") or payload.get("export_dir") or ".")

        in_place = bool(
            project_id
            or (folder_path and _same_path(str(folder_path), output_dir))
        )

        max_images_raw = payload.get("max_images")
        max_images: int | None = None
        if max_images_raw is not None:
            try:
                parsed = int(max_images_raw)
                if parsed > 0:
                    max_images = parsed
            except (TypeError, ValueError):
                max_images = None

        return cls(
            pipeline_mode=payload.get("pipeline_mode", "instance"),
            output_dir=output_dir,
            prompt=str(payload.get("prompt", "")).strip(),
            things_prompt=str(payload.get("things_prompt", "")).strip(),
            stuff_prompt=str(payload.get("stuff_prompt", "")).strip(),
            classes=list(payload.get("classes") or []),
            engine_config=dict(payload.get("engine_config") or {}),
            image_paths=list(payload.get("image_paths") or []),
            folder_path=folder_path,
            video_path=payload.get("video_path"),
            frame_stride=int(payload.get("frame_stride", 1)),
            export_formats=list(payload.get("export_formats") or []),
            in_place=in_place,
            project_id=str(project_id) if project_id else None,
            annotations_path=annotations_path,
            max_images=max_images,
        )
