from __future__ import annotations

from pathlib import Path
from typing import Any


def _read_class_names(labels_dir: Path) -> list[str]:
    classes_file = labels_dir / "classes_yolo.txt"
    if classes_file.is_file():
        lines = [
            line.strip()
            for line in classes_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if lines:
            return lines
    return ["object"]


def yolo_lines_to_coco_boxes(
    lines: list[str],
    img_w: int,
    img_h: int,
) -> list[dict[str, Any]]:
    boxes: list[dict[str, Any]] = []
    for line in lines:
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        class_idx = int(float(parts[0]))
        x_c = float(parts[1]) * img_w
        y_c = float(parts[2]) * img_h
        bw = float(parts[3]) * img_w
        bh = float(parts[4]) * img_h
        x = x_c - bw / 2.0
        y = y_c - bh / 2.0
        flat = [x, y, x + bw, y, x + bw, y + bh, x, y + bh]
        boxes.append(
            {
                "category_id": class_idx + 1,
                "bbox": [x, y, max(0.0, bw), max(0.0, bh)],
                "segmentation": [flat],
                "area": max(0.0, bw) * max(0.0, bh),
            }
        )
    return boxes


def import_yolo_label_file(
    label_path: Path,
    img_w: int,
    img_h: int,
    class_names: list[str],
) -> list[dict[str, Any]]:
    if not label_path.is_file():
        return []
    lines = label_path.read_text(encoding="utf-8").splitlines()
    raw_boxes = yolo_lines_to_coco_boxes(lines, img_w, img_h)
    for box in raw_boxes:
        idx = int(box["category_id"]) - 1
        if 0 <= idx < len(class_names):
            box["label"] = class_names[idx]
        else:
            box["label"] = class_names[0] if class_names else "object"
    return raw_boxes
