from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.export.binary_masks import export_coco_to_binary_masks
from backend.export.panoptic_coco import export_coco_to_panoptic
from backend.export.registry import (
    BINARY_MASKS,
    PANOPTIC_COCO,
    RLE,
    SEMANTIC_PNG,
    VOC,
    YOLO,
    normalize_export_formats,
)
from backend.export.rle import export_coco_to_rle_json
from backend.export.semantic_png import export_coco_to_semantic_png
from backend.export.voc import export_coco_to_voc
from backend.export.yolo import export_coco_to_yolo_labels


def export_dataset(
    coco: dict[str, Any],
    root: Path,
    export_formats: list[str] | None,
    *,
    pipeline_mode: str | None = None,
    editor_mode: str | None = None,
) -> dict[str, Any]:
    formats = normalize_export_formats(
        export_formats,
        pipeline_mode=pipeline_mode,
        editor_mode=editor_mode,
    )
    summary: dict[str, Any] = {"formats": formats}

    if YOLO in formats:
        files, lines, class_names = export_coco_to_yolo_labels(coco, root / "labels")
        summary[YOLO] = {
            "dir": str(root / "labels"),
            "files_written": files,
            "annotation_lines": lines,
            "class_names": class_names,
        }

    if VOC in formats:
        summary[VOC] = export_coco_to_voc(coco, root / "voc")

    if SEMANTIC_PNG in formats:
        summary[SEMANTIC_PNG] = export_coco_to_semantic_png(coco, root / "semantic_masks")

    if RLE in formats:
        summary[RLE] = export_coco_to_rle_json(coco, root / "annotations_rle.json")

    if BINARY_MASKS in formats:
        summary[BINARY_MASKS] = export_coco_to_binary_masks(coco, root / "instance_masks")

    if PANOPTIC_COCO in formats:
        summary[PANOPTIC_COCO] = export_coco_to_panoptic(coco, root / "panoptic")

    return summary
