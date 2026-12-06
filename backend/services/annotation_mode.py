from __future__ import annotations

from typing import Any


def _is_axis_aligned_rect_polygon(flat: list[float]) -> bool:
    if len(flat) != 8:
        return False
    xs = [float(flat[i]) for i in range(0, 8, 2)]
    ys = [float(flat[i]) for i in range(1, 8, 2)]
    x_unique = len({round(x, 1) for x in xs}) <= 2
    y_unique = len({round(y, 1) for y in ys}) <= 2
    return x_unique and y_unique


def ann_has_mask_segmentation(ann: dict[str, Any]) -> bool:
    seg = ann.get("segmentation")
    if seg is None:
        return False
    if isinstance(seg, dict) and seg:
        return True
    if not isinstance(seg, list):
        return False
    for poly in seg:
        if not isinstance(poly, (list, tuple)) or len(poly) < 6:
            continue
        flat = [float(v) for v in poly]
        if not _is_axis_aligned_rect_polygon(flat):
            return True
    return False


def annotation_mode_for_open(
    builder_data: dict[str, Any],
    pipeline_mode: str | None,
) -> str:
    """Keep the editor on the type chosen for the project.

    A detection project stays boxes even when an imported label file stored
    a polygon. Without a project type, the shape of the labels decides.
    """
    from backend.services.pipeline_mode import annotation_mode_for_pipeline

    normalized = str(pipeline_mode or "").strip().lower()
    if normalized in {"detection", "instance", "semantic", "panoptic"}:
        return annotation_mode_for_pipeline(normalized)
    return infer_annotation_mode(builder_data)


def infer_annotation_mode(builder_data: dict[str, Any]) -> str:
    info = builder_data.get("info") or {}
    stored = str(info.get("annotation_mode") or "").strip().lower()
    if stored in {"bbox", "segmentation"}:
        return stored

    annotations = builder_data.get("annotations") or []
    if not annotations:
        return "bbox"

    for ann in annotations:
        if ann_has_mask_segmentation(ann):
            return "segmentation"
    return "bbox"


def set_annotation_mode(builder_data: dict[str, Any], mode: str) -> None:
    normalized = mode.strip().lower()
    if normalized not in {"bbox", "segmentation"}:
        raise ValueError(f"Unsupported annotation_mode: {mode}")
    builder_data.setdefault("info", {})["annotation_mode"] = normalized
