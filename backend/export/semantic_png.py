from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.export.coco_helpers import iter_labeled_images
from backend.export.raster import build_semantic_class_map

TRAIN_DIR_NAME = "semantic_masks"


def _write_lossless_png(path: Path, mask: np.ndarray) -> None:
    if path.suffix.lower() != ".png":
        raise ValueError(f"Mask exports must use PNG (lossless), not {path.suffix!r}")
    if not cv2.imwrite(
        str(path),
        mask,
        [int(cv2.IMWRITE_PNG_COMPRESSION), 3],
    ):
        raise OSError(f"Failed to write PNG mask: {path}")


def _train_mask(class_map: np.ndarray) -> np.ndarray:
    """Binary train mask: background=0, labeled pixels=255."""
    train = np.zeros(class_map.shape, dtype=np.uint8)
    train[class_map > 0] = 255
    return train


def export_coco_to_semantic_png(
    coco: dict[str, Any],
    export_root: Path,
) -> dict[str, Any]:
    train_dir = export_root / TRAIN_DIR_NAME
    legacy_preview_dir = export_root / "semantic_masks_preview"
    for directory in (train_dir, legacy_preview_dir):
        if directory.exists():
            shutil.rmtree(directory)
    train_dir.mkdir(parents=True, exist_ok=True)

    files_written = 0
    labeled_pixels = 0
    for image in iter_labeled_images(coco):
        image_id = int(image["id"])
        file_name = str(image.get("file_name", ""))
        if not file_name:
            continue
        width = int(image["width"])
        height = int(image["height"])
        if width <= 0 or height <= 0:
            continue

        class_map = build_semantic_class_map(coco, image_id, height, width)
        if not class_map.any():
            continue

        labeled_pixels += int(np.count_nonzero(class_map))
        stem = Path(file_name).stem

        _write_lossless_png(train_dir / f"{stem}.png", _train_mask(class_map))
        files_written += 1

    return {
        "dir": str(train_dir),
        "files_written": files_written,
        "labeled_pixels": labeled_pixels,
    }
