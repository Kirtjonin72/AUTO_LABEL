from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from backend.ai.factory import AIEngineFactory
from backend.export.yolo import export_coco_to_yolo_labels
from backend.services.annotation_mode import set_annotation_mode
from backend.pipelines.detection import run_detection_pipeline
from backend.pipelines.instance import run_instance_pipeline
from backend.pipelines.panoptic import run_panoptic_pipeline
from backend.pipelines.semantic import run_semantic_pipeline
from backend.services.types import PipelineRequest
from backend.utils.image_io import collect_image_paths, with_numbered_names

logger = logging.getLogger(__name__)

_PIPELINE_RUNNERS = {
    "detection": run_detection_pipeline,
    "instance": run_instance_pipeline,
    "semantic": run_semantic_pipeline,
    "panoptic": run_panoptic_pipeline,
}


class PipelineService:
    def __init__(self, factory: AIEngineFactory) -> None:
        self._factory = factory

    async def run(self, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        request = PipelineRequest.from_payload(payload)
        if request.engine_config:
            self._factory.update_config(request.engine_config)

        runner = _PIPELINE_RUNNERS.get(request.pipeline_mode)
        if runner is None:
            yield {"type": "error", "message": f"Unknown pipeline_mode: {request.pipeline_mode}"}
            return

        try:
            items = with_numbered_names(
                collect_image_paths(
                    image_paths=request.image_paths,
                    folder_path=request.folder_path,
                    video_path=request.video_path,
                    frame_stride=request.frame_stride,
                )
            )
        except Exception as exc:
            yield {"type": "error", "message": str(exc)}
            return

        if not items:
            yield {"type": "error", "message": "No input images found"}
            return

        total = len(items)
        yield {
            "type": "pipeline_progress",
            "status": "started",
            "pipeline_mode": request.pipeline_mode,
            "current": 0,
            "target": total,
        }

        output_dir = Path(request.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "images").mkdir(parents=True, exist_ok=True)
        if "yolo" in request.export_formats:
            (output_dir / "labels").mkdir(parents=True, exist_ok=True)
        preview_all: list[dict[str, Any]] = []
        dataset_builder = None
        ann_path = output_dir / "annotations.json"

        for index, item in enumerate(items, start=1):
            file_name = item[0]
            yield {
                "type": "pipeline_progress",
                "status": "processing",
                "pipeline_mode": request.pipeline_mode,
                "current": index,
                "target": total,
                "file_name": file_name,
                "detail": f"Processing {file_name}...",
            }

            item_builder, preview, _ = await asyncio.to_thread(runner, self._factory, request, [item])
            preview_all.extend(preview)
            if dataset_builder is None:
                dataset_builder = item_builder
            else:
                dataset_builder.merge(item_builder)
            await asyncio.to_thread(dataset_builder.save, ann_path)
            if index == 1:
                set_annotation_mode(
                    dataset_builder.data,
                    "segmentation" if request.pipeline_mode != "detection" else "bbox",
                )

        if dataset_builder is None:
            yield {"type": "error", "message": "Pipeline produced no dataset output"}
            return

        export_summary: dict[str, Any] = {"coco_path": str(ann_path)}
        if "yolo" in request.export_formats:
            labels_dir = output_dir / "labels"
            files, lines, class_names = await asyncio.to_thread(
                export_coco_to_yolo_labels,
                dataset_builder.data,
                labels_dir,
            )
            export_summary["yolo"] = {
                "labels_dir": str(labels_dir),
                "files_written": files,
                "annotation_lines": lines,
                "class_names": class_names,
            }

        yield {
            "type": "pipeline_result",
            "status": "completed",
            "pipeline_mode": request.pipeline_mode,
            "images_processed": total,
            "export": export_summary,
            "preview": preview_all,
        }
