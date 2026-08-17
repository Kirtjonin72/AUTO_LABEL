from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from backend.ai.factory import AIEngineFactory
from backend.export.coco_builder import CocoBuilder
from backend.export.dispatcher import export_dataset
from backend.pipelines.detection import run_detection_pipeline
from backend.pipelines.panoptic import run_panoptic_pipeline
from backend.pipelines.prompt_segmentation import (
    run_instance_pipeline,
    run_semantic_pipeline,
)
from backend.pipelines.categories import (
    panoptic_info_for_request,
    prepare_pipeline_categories,
)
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


def _pipeline_completion_message(
    *,
    images_processed: int,
    images_skipped: int,
    failed_images: list[str],
) -> str | None:
    if images_skipped > 0 and failed_images:
        return (
            f"Labeled {images_processed} images ({images_skipped} already had labels); "
            f"{len(failed_images)} failed"
        )
    if images_skipped > 0:
        return f"Labeled {images_processed} images ({images_skipped} already had labels)"
    if failed_images:
        return f"Labeled {images_processed} images; {len(failed_images)} failed"
    return None


def _pipeline_result(**fields: Any) -> dict[str, Any]:
    return {"type": "pipeline_result", **fields}


def _first_labeled_file_name(preview_all: list[dict[str, Any]]) -> str | None:
    if not preview_all:
        return None
    file_name = str(preview_all[0].get("file_name") or "").strip()
    return file_name or None


class PipelineService:
    _PIPELINE_SAVE_EVERY = 100

    def __init__(self, factory: AIEngineFactory) -> None:
        self._factory = factory
        self._cancel_event: threading.Event | None = None

    def request_stop(self) -> bool:
        if self._cancel_event is None:
            return False
        self._cancel_event.set()
        return True

    def is_running(self) -> bool:
        return self._cancel_event is not None

    def _is_cancelled(self) -> bool:
        return self._cancel_event is not None and self._cancel_event.is_set()

    async def _prepare_request_categories(
        self,
        request: PipelineRequest,
        ann_path: Path,
        dataset_builder: CocoBuilder | None,
    ) -> CocoBuilder:
        existing = list((dataset_builder.data.get("categories") if dataset_builder else []) or [])
        categories = prepare_pipeline_categories(request, existing)
        request.classes = categories

        if dataset_builder is None:
            dataset_builder = CocoBuilder(categories)
        else:
            dataset_builder.data["categories"] = categories

        if request.pipeline_mode == "panoptic":
            dataset_builder.data.setdefault("info", {})["panoptic"] = panoptic_info_for_request(
                request,
                categories,
            )

        ann_path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(dataset_builder.save, ann_path)
        return dataset_builder

    async def run(self, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        self._cancel_event = threading.Event()
        try:
            async for event in self._run_pipeline(payload):
                yield event
                if event.get("type") in {"pipeline_result", "error"}:
                    return
        except Exception as exc:
            logger.exception("Pipeline run failed")
            yield {"type": "error", "message": str(exc)}
        finally:
            self._cancel_event = None

    async def _run_pipeline(self, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        request = PipelineRequest.from_payload(payload)
        if request.engine_config:
            self._factory.update_config(request.engine_config)

        from backend.ai.model_catalog import assert_labeling_models_installed
        from backend.ai.model_errors import ModelNotInstalledError

        try:
            assert_labeling_models_installed(
                pipeline_mode=request.pipeline_mode,
                segmentation_model=self._factory.config.segmentation_model,
                detection_model=self._factory.config.detection_model,
            )
        except ModelNotInstalledError as exc:
            yield {"type": "error", "message": str(exc)}
            return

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
        dataset_builder = await self._prepare_request_categories(
            request,
            ann_path,
            dataset_builder,
        )

        skipped_labeled = 0
        if request.in_place and not request.image_paths and dataset_builder is not None:
            before = len(items)
            items = _unlabeled_items(items, dataset_builder)
            skipped_labeled = before - len(items)

        if request.max_images is not None and len(items) > request.max_images:
            items = items[: request.max_images]

        if not items:
            if skipped_labeled > 0:
                yield _pipeline_result(
                    status="completed",
                    pipeline_mode=request.pipeline_mode,
                    images_processed=0,
                    images_skipped=skipped_labeled,
                    message="All images already have labels",
                    project_id=request.project_id,
                )
                return
            yield {"type": "error", "message": "No input images found"}
            return

        try:
            await run_in_ai_thread(
                self._factory.preload_labeling_models,
                request.pipeline_mode,
            )
        except Exception as exc:
            logger.exception("Could not preload labeling models")
            try:
                await asyncio.to_thread(self._factory.release_labeling_memory)
            except Exception:
                logger.exception("VRAM release failed after model preload error")
            yield {
                "type": "error",
                "message": f"Could not load required labeling models: {exc}",
            }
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
        images_processed = 0
        failed_images: list[str] = []

        for index, item in enumerate(items, start=1):
            if self._is_cancelled():
                if dataset_builder is not None:
                    await asyncio.to_thread(dataset_builder.save, ann_path)
                await asyncio.to_thread(self._factory.release_labeling_memory)
                yield _pipeline_result(
                    status="cancelled",
                    pipeline_mode=request.pipeline_mode,
                    images_processed=images_processed,
                    images_skipped=skipped_labeled,
                    message=(
                        f"Labeling stopped after {images_processed} of {total} images"
                        if images_processed > 0
                        else "Labeling stopped before any images were processed"
                    ),
                    project_id=request.project_id,
                )
                return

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
                failed_images.append(f"{file_name}: {exc}")
                continue
            preview_all.extend(preview)
            if dataset_builder is None:
                dataset_builder = item_builder
            else:
                dataset_builder.merge(item_builder)
            if images_processed == 0:
                set_annotation_mode(
                    dataset_builder.data,
                    "segmentation" if request.pipeline_mode != "detection" else "bbox",
                )
            images_processed += 1
            if images_processed % self._PIPELINE_SAVE_EVERY == 0 or index == total:
                await asyncio.to_thread(dataset_builder.save, ann_path)

        if images_processed == 0 and failed_images:
            await asyncio.to_thread(self._factory.release_labeling_memory)
            yield {
                "type": "error",
                "message": failed_images[0],
            }
            return

        if dataset_builder is None:
            yield {"type": "error", "message": "Pipeline produced no dataset output"}
            return

        if self._is_cancelled():
            await asyncio.to_thread(dataset_builder.save, ann_path)
            await asyncio.to_thread(self._factory.release_labeling_memory)
            yield _pipeline_result(
                status="cancelled",
                pipeline_mode=request.pipeline_mode,
                images_processed=images_processed,
                images_skipped=skipped_labeled,
                message=f"Labeling stopped after {images_processed} of {total} images",
                project_id=request.project_id,
            )
            return

        yield {
            "type": "pipeline_progress",
            "status": "exporting",
            "pipeline_mode": request.pipeline_mode,
            "current": total,
            "target": total,
            "detail": "Exporting labels...",
        }

        export_summary: dict[str, Any] = {"formats": list(request.export_formats)}
        try:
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
        except Exception as exc:
            logger.exception("Pipeline export/finalize failed")
            try:
                await asyncio.to_thread(dataset_builder.save, ann_path)
            except Exception:
                logger.exception("Could not save annotations after export failure")
            try:
                await asyncio.to_thread(self._factory.release_labeling_memory)
            except Exception:
                logger.exception("VRAM release failed after export failure")
            export_summary.setdefault("coco_master", str(ann_path))
            if request.project_id:
                export_summary["project_id"] = request.project_id
            yield _pipeline_result(
                status="completed",
                pipeline_mode=request.pipeline_mode,
                images_processed=images_processed,
                images_skipped=skipped_labeled,
                export=export_summary,
                preview=preview_all,
                project_id=request.project_id,
                failed_images=failed_images,
                first_labeled_file_name=_first_labeled_file_name(preview_all),
                message=(
                    f"Labels saved for {images_processed} images "
                    f"(export step failed: {exc})"
                ),
            )
            return

        try:
            await asyncio.to_thread(self._factory.release_labeling_memory)
        except Exception:
            logger.exception("VRAM release failed after pipeline export")

        yield _pipeline_result(
            status="completed",
            pipeline_mode=request.pipeline_mode,
            images_processed=images_processed,
            images_skipped=skipped_labeled,
            export=export_summary,
            preview=preview_all,
            project_id=request.project_id,
            failed_images=failed_images,
            first_labeled_file_name=_first_labeled_file_name(preview_all),
            message=_pipeline_completion_message(
                images_processed=images_processed,
                images_skipped=skipped_labeled,
                failed_images=failed_images,
            ),
        )
