"""Prompt-based segmentation pipelines (instance and semantic modes)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from backend.ai.factory import AIEngineFactory
from backend.ai.masks import mask_to_polygons, normalize_flat_coords
from backend.ai.segmentation_tasks import (
    label_instance_prompts,
    label_semantic_prompts,
)
from backend.export.coco_builder import CocoBuilder
from backend.pipelines.detection import _resolve_categories
from backend.pipelines.io import save_pipeline_image
from backend.pipelines.prompts import prompts_for_request
from backend.services.types import PipelineRequest
from backend.utils.image_io import load_bgr_image, load_rgb_image

PromptLabeler = Callable[
    [AIEngineFactory, PipelineRequest, Any, list[dict[str, Any]], list[str]],
    Iterable[tuple[str, int, Any]],
]


def run_instance_pipeline(
    factory: AIEngineFactory,
    request: PipelineRequest,
    items: list[tuple[str, Path | None, Any]],
) -> tuple[CocoBuilder, list[dict[str, Any]], list[str]]:
    return run_prompt_segmentation_pipeline(
        factory,
        request,
        items,
        mode_name="Instance",
        labeler=label_instance_prompts,
    )


def run_semantic_pipeline(
    factory: AIEngineFactory,
    request: PipelineRequest,
    items: list[tuple[str, Path | None, Any]],
) -> tuple[CocoBuilder, list[dict[str, Any]], list[str]]:
    return run_prompt_segmentation_pipeline(
        factory,
        request,
        items,
        mode_name="Semantic",
        labeler=label_semantic_prompts,
    )


def run_prompt_segmentation_pipeline(
    factory: AIEngineFactory,
    request: PipelineRequest,
    items: list[tuple[str, Path | None, Any]],
    *,
    mode_name: str,
    labeler: PromptLabeler,
) -> tuple[CocoBuilder, list[dict[str, Any]], list[str]]:
    """Run the equivalent image loop shared by instance and semantic modes."""
    categories = _resolve_categories(request)
    builder = CocoBuilder(categories)
    preview: list[dict[str, Any]] = []
    saved_images: list[str] = []

    if not factory.config.segmentation_model:
        raise ValueError(
            f"{mode_name} pipeline requires segmentation_model in engine_config"
        )

    text_prompts = prompts_for_request(request)
    for file_name, source_path, preloaded_bgr in items:
        bgr = (
            preloaded_bgr
            if preloaded_bgr is not None
            else load_bgr_image(source_path)
        )
        rgb = load_rgb_image(None, bgr)
        height, width = rgb.shape[:2]
        image_id = builder.add_image(file_name, width, height)
        image_preview: list[dict[str, Any]] = []

        for label, category_id, segment in labeler(
            factory,
            request,
            rgb,
            categories,
            text_prompts,
        ):
            for polygon in mask_to_polygons(segment.mask):
                builder.add_annotation(
                    image_id=image_id,
                    category_id=category_id,
                    bbox=list(polygon.bbox),
                    segmentation=[polygon.segmentation],
                    area=polygon.area,
                )
                image_preview.append(
                    {
                        "category_id": category_id,
                        "label": label,
                        "bbox_norm": normalize_flat_coords(
                            list(segment.bbox_xyxy),
                            width,
                            height,
                        ),
                        "polygon_norm": normalize_flat_coords(
                            polygon.segmentation,
                            width,
                            height,
                        ),
                    }
                )

        preview.append({"file_name": file_name, "annotations": image_preview})
        saved = save_pipeline_image(request, file_name, source_path, bgr)
        if saved:
            saved_images.append(saved)

    return builder, preview, saved_images
