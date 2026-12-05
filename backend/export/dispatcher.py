from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.export.panoptic_coco import export_coco_to_panoptic
from backend.export.registry import (
    PANOPTIC_COCO,
    RLE,
    SEMANTIC_PNG,
    VOC,
    YOLO,
    YOLO_BOX,
    normalize_export_formats,
    xml_export_dir,
    yolo_box_export_dir,
    yolo_export_dir,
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
        yolo_dir = yolo_export_dir(root)
        files, lines, class_names = export_coco_to_yolo_labels(coco, yolo_dir)
        summary[YOLO] = {
            "dir": str(yolo_dir),
            "files_written": files,
            "annotation_lines": lines,
            "class_names": class_names,
        }

    if YOLO_BOX in formats:
        box_dir = yolo_box_export_dir(root)
        files, lines, class_names = export_coco_to_yolo_labels(
            coco,
            box_dir,
            boxes_only=True,
        )
        summary[YOLO_BOX] = {
            "dir": str(box_dir),
            "files_written": files,
            "annotation_lines": lines,
            "class_names": class_names,
        }

    if VOC in formats:
        summary[VOC] = export_coco_to_voc(coco, xml_export_dir(root))

    if SEMANTIC_PNG in formats:
        summary[SEMANTIC_PNG] = export_coco_to_semantic_png(coco, root)

    if RLE in formats:
        summary[RLE] = export_coco_to_rle_json(coco, root / "annotations_rle.json")

    if PANOPTIC_COCO in formats:
        summary[PANOPTIC_COCO] = export_coco_to_panoptic(coco, root / "panoptic")

    return summary
