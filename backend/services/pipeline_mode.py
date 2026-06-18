from __future__ import annotations

PIPELINE_MODES = frozenset({"detection", "instance", "semantic", "panoptic"})


def normalize_pipeline_mode(
    pipeline_mode: str | None = None,
    *,
    annotation_mode: str | None = None,
) -> str:
    normalized = str(pipeline_mode or "").strip().lower()
    if normalized in PIPELINE_MODES:
        return normalized
    legacy = str(annotation_mode or "").strip().lower()
    if legacy == "segmentation":
        return "instance"
    return "detection"


def annotation_mode_for_pipeline(pipeline_mode: str) -> str:
    return "bbox" if pipeline_mode == "detection" else "segmentation"
