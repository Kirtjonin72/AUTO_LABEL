from __future__ import annotations

import os
import shutil
from pathlib import Path

# Stable format IDs sent over WebSocket / stored in export_formats.
YOLO = "yolo"
YOLO_BOX = "yolo_box"
VOC = "voc"
SEMANTIC_PNG = "semantic_png"
RLE = "rle"
PANOPTIC_COCO = "panoptic_coco"

EXPORT_FORMAT_LABELS: dict[str, str] = {
    YOLO: "YOLO TXT — polygon when the label has a mask, otherwise a box",
    YOLO_BOX: "YOLO boxes — class cx cy w h, for training a detector",
    VOC: "XML — axis-aligned bboxes in pixels",
    SEMANTIC_PNG: "Semantic PNG — per-pixel class label mask",
    RLE: "RLE JSON — COCO run-length encoded instance masks",
    PANOPTIC_COCO: "COCO Panoptic — RGB segment-ID PNG + panoptic.json",
}

FORMATS_BY_PIPELINE_MODE: dict[str, list[str]] = {
    "detection": [YOLO, VOC],
    "semantic": [SEMANTIC_PNG, RLE],
    "instance": [YOLO, YOLO_BOX, RLE],
    "panoptic": [PANOPTIC_COCO],
}

DEFAULT_FORMATS_BY_PIPELINE_MODE: dict[str, list[str]] = {
    "detection": [],
    "semantic": [],
    "instance": [],
    "panoptic": [],
}

FORMATS_BY_EDITOR_MODE: dict[str, list[str]] = {
    "bbox": [YOLO, VOC],
    "segmentation": [YOLO, YOLO_BOX, RLE, SEMANTIC_PNG],
}


def normalize_export_formats(
    formats: list[str] | None,
    *,
    pipeline_mode: str | None = None,
    editor_mode: str | None = None,
) -> list[str]:
    allowed = allowed_formats(pipeline_mode=pipeline_mode, editor_mode=editor_mode)
    if not formats:
        return []

    seen: set[str] = set()
    normalized: list[str] = []
    for fmt in formats:
        key = str(fmt).strip().lower()
        if not key or key in seen:
            continue
        if key not in allowed:
            continue
        seen.add(key)
        normalized.append(key)
    return normalized


def allowed_formats(
    *,
    pipeline_mode: str | None = None,
    editor_mode: str | None = None,
) -> set[str]:
    if pipeline_mode:
        return set(FORMATS_BY_PIPELINE_MODE.get(pipeline_mode, [YOLO]))
    if editor_mode:
        return set(FORMATS_BY_EDITOR_MODE.get(editor_mode, [YOLO]))
    return set(EXPORT_FORMAT_LABELS)


def yolo_export_dir(export_dir: Path) -> Path:
    """YOLO .txt files live under labels/yolo_txt."""
    return export_dir / "labels" / "yolo_txt"


def yolo_box_export_dir(export_dir: Path) -> Path:
    """Detector-style YOLO boxes live under labels/yolo_box."""
    return export_dir / "labels" / "yolo_box"


def xml_export_dir(export_dir: Path) -> Path:
    """VOC XML files live under labels/xml."""
    return export_dir / "labels" / "xml"


def export_summary_paths(root: str, formats: list[str]) -> dict[str, str]:
    base = Path(root)
    paths: dict[str, str] = {
        "coco_master": str(base / "annotations.json"),
    }
    if YOLO in formats:
        paths[YOLO] = str(yolo_export_dir(base))
    if YOLO_BOX in formats:
        paths[YOLO_BOX] = str(yolo_box_export_dir(base))
    if VOC in formats:
        paths[VOC] = str(xml_export_dir(base))
    if SEMANTIC_PNG in formats:
        paths[SEMANTIC_PNG] = str(base / "semantic_masks")
    if RLE in formats:
        paths[RLE] = str(base / "annotations_rle.json")
    if PANOPTIC_COCO in formats:
        paths[PANOPTIC_COCO] = str(base / "panoptic")
    return paths


_SKIP_FILENAMES = {"class_index.txt", "classes_yolo.txt", "classes.txt"}


def _dir_has_export_files(path: Path) -> bool:
    if not path.is_dir():
        return False
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_file(follow_symlinks=False):
                        if entry.name.lower() not in _SKIP_FILENAMES:
                            return True
                    elif entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
        except OSError:
            continue
    return False


def _format_has_artifacts(path: Path, fmt: str) -> bool:
    if fmt == RLE:
        return path.is_file() and path.stat().st_size > 2
    if fmt == PANOPTIC_COCO:
        return (path / "panoptic.json").is_file()
    if fmt == YOLO and path.is_dir():
        for entry in path.iterdir():
            if entry.is_file() and entry.suffix.lower() == ".txt":
                if entry.name.lower() not in _SKIP_FILENAMES:
                    return True
        return False
    return _dir_has_export_files(path)


def has_existing_exports(export_dir: Path, formats: list[str]) -> bool:
    return bool(list_existing_export_formats(export_dir, formats))


def list_existing_export_formats(
    export_dir: Path,
    formats: list[str] | None = None,
) -> list[str]:
    if not export_dir.is_dir():
        return []

    allowed = list(formats or EXPORT_FORMAT_LABELS)
    existing: list[str] = []
    for fmt in allowed:
        if _format_is_present(export_dir, fmt):
            existing.append(fmt)
    return existing


def _format_is_present(export_dir: Path, fmt: str) -> bool:
    current = export_summary_paths(str(export_dir), [fmt]).get(fmt, "")
    if current and _format_has_artifacts(Path(current), fmt):
        return True
    if fmt == YOLO:
        flat = export_dir / "labels"
        return flat.is_dir() and any(
            path.is_file()
            and path.suffix.lower() == ".txt"
            and path.name.lower() not in _SKIP_FILENAMES
            for path in flat.iterdir()
        )
    if fmt == VOC:
        old = export_dir / "voc"
        return old.is_dir() and any(
            path.is_file() and path.suffix.lower() == ".xml" for path in old.iterdir()
        )
    return False


def _format_artifact_paths(export_dir: Path, fmt: str) -> list[Path]:
    current = export_summary_paths(str(export_dir), [fmt]).get(fmt, "")
    paths = [Path(current)] if current else []
    if fmt == VOC:
        paths.append(export_dir / "voc")
    return paths


def remove_export_format_files(export_dir: Path, fmt: str) -> bool:
    """Delete on-disk artifacts for a single export format."""
    if fmt == SEMANTIC_PNG:
        removed = False
        for folder in ("semantic_masks", "semantic_masks_preview"):
            path = export_dir / folder
            if path.is_dir():
                shutil.rmtree(path)
                removed = True
        return removed

    removed = False
    for path in _format_artifact_paths(export_dir, fmt):
        if fmt == YOLO and path == export_dir / "labels":
            if not path.is_dir():
                continue
            for label in path.glob("*.txt"):
                label.unlink(missing_ok=True)
                removed = True
            continue
        if path.is_dir():
            shutil.rmtree(path)
            removed = True
        elif path.is_file():
            path.unlink(missing_ok=True)
            removed = True
    return removed


def remove_export_artifacts_for_image(export_dir: Path, file_name: str) -> None:
    """Delete per-image export sidecars (YOLO/VOC/masks). Aggregate exports need re-sync."""
    stem = Path(file_name).stem
    candidates = [
        yolo_export_dir(export_dir) / f"{stem}.txt",
        yolo_box_export_dir(export_dir) / f"{stem}.txt",
        export_dir / "labels" / f"{stem}.txt",
        xml_export_dir(export_dir) / f"{stem}.xml",
        export_dir / "voc" / f"{stem}.xml",
        export_dir / "semantic_masks" / f"{stem}.png",
    ]
    for path in candidates:
        if path.is_file():
            path.unlink(missing_ok=True)
