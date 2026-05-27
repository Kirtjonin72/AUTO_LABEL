from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from backend.ai.factory import AIEngineFactory
from backend.export.coco_builder import CocoBuilder
from backend.export.dispatcher import export_dataset
from backend.pipelines.detection import run_detection_pipeline
from backend.pipelines.instance import run_instance_pipeline
from backend.pipelines.panoptic import run_panoptic_pipeline
from backend.pipelines.semantic import run_semantic_pipeline
from backend.services.annotation_mode import set_annotation_mode
from backend.services.project_service import ProjectService
from backend.services.project_storage import purge_stray_annotations
from backend.services.types import PipelineRequest
from backend.utils.ai_executor import run_in_ai_thread
from backend.utils.image_io import collect_image_paths, with_numbered_names

logger = logging.getLogger(__name__)

_PIPELINE_RUNNERS = {
    "detection": run_detection_pipeline,
    "instance": run_instance_pipeline,
    "semantic": run_semantic_pipeline,
    "panoptic": run_panoptic_pipeline,
}


def _labeled_file_names(builder: CocoBuilder) -> set[str]:
    labeled_ids = {
        int(ann["image_id"])
        for ann in builder.data.get("annotations") or []
    }
    return {
        str(image["file_name"])
        for image in builder.data.get("images") or []
        if int(image["id"]) in labeled_ids
    }


def _unlabeled_items(
    items: list[tuple[str, Path | None, Any]],
    builder: CocoBuilder,
) -> list[tuple[str, Path | None, Any]]:
    labeled = _labeled_file_names(builder)
    return [item for item in items if item[0] not in labeled]


class PipelineService:
    _PIPELINE_SAVE_EVERY = 100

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
            items = collect_image_paths(
                image_paths=request.image_paths,
                folder_path=request.folder_path if not request.image_paths else None,
                video_path=request.video_path,
                frame_stride=request.frame_stride,
            )
            if not request.in_place:
                items = with_numbered_names(items)
        except Exception as exc:
            yield {"type": "error", "message": str(exc)}
            return

        ann_path = (
            Path(request.annotations_path)
            if request.annotations_path
            else Path(request.output_dir) / "annotations.json"
        )
        dataset_builder = CocoBuilder.from_file(ann_path) if ann_path.is_file() else None

        skipped_labeled = 0
        if request.in_place and not request.image_paths and dataset_builder is not None:
            before = len(items)
            items = _unlabeled_items(items, dataset_builder)
            skipped_labeled = before - len(items)

        if not items:
            if skipped_labeled > 0:
                yield {
                    "type": "pipeline_result",
                    "status": "completed",
                    "pipeline_mode": request.pipeline_mode,
                    "images_processed": 0,
                    "images_skipped": skipped_labeled,
                    "message": "All images already have labels",
                    "project_id": request.project_id,
                }
                return
            yield {"type": "error", "message": "No input images found"}
            return

        total = len(items)
        yield {
            "type": "pipeline_progress",
            "status": "started",
            "pipeline_mode": request.pipeline_mode,
            "current": 0,
            "target": total,
            "detail": (
                f"Skipping {skipped_labeled} already labeled"
                if skipped_labeled > 0
                else None
            ),
        }

        output_dir = Path(request.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        if not request.in_place:
            (output_dir / "images").mkdir(parents=True, exist_ok=True)
        preview_all: list[dict[str, Any]] = []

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

            try:
                item_builder, preview, _ = await run_in_ai_thread(
                    runner, self._factory, request, [item]
                )
            except Exception as exc:
                logger.exception("Pipeline failed on %s", file_name)
                yield {
                    "type": "error",
                    "message": f"Failed on {file_name}: {exc}",
                }
                return
            preview_all.extend(preview)
            if dataset_builder is None:
                dataset_builder = item_builder
            else:
                dataset_builder.merge(item_builder)
            if index == total or index % self._PIPELINE_SAVE_EVERY == 0:
                await asyncio.to_thread(dataset_builder.save, ann_path)
            if index == 1:
                set_annotation_mode(
                    dataset_builder.data,
                    "segmentation" if request.pipeline_mode != "detection" else "bbox",
                )

        if dataset_builder is None:
            yield {"type": "error", "message": "Pipeline produced no dataset output"}
            return

        export_summary = await asyncio.to_thread(
            export_dataset,
            dataset_builder.data,
            output_dir,
            request.export_formats,
            pipeline_mode=request.pipeline_mode,
        )
        dataset_builder.data.setdefault("info", {})["export_formats"] = export_summary.get(
            "formats", request.export_formats
        )
        await asyncio.to_thread(dataset_builder.save, ann_path)
        export_summary["coco_master"] = str(ann_path)
        if request.project_id:
            paths = ProjectService().dataset_paths(request.project_id)
            removed = await asyncio.to_thread(purge_stray_annotations, paths)
            if removed:
                export_summary["removed_stray_annotations"] = removed
            export_summary["project_id"] = request.project_id

        yield {
            "type": "pipeline_result",
            "status": "completed",
            "pipeline_mode": request.pipeline_mode,
            "images_processed": total,
            "images_skipped": skipped_labeled,
            "export": export_summary,
            "preview": preview_all,
            "project_id": request.project_id,
        }
