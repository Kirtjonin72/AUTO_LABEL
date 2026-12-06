from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_CLASS_LIST_FILES = ("classes_yolo.txt", "classes.txt")


def _read_class_names(labels_dir: Path) -> list[str]:
    found = discover_class_names(labels_dir)
    return found if found else ["object"]


def discover_class_names(*roots: Path) -> list[str] | None:
    """Class names from a YOLO list, a data.yaml, or COCO categories."""
    seen: set[Path] = set()
    for root in roots:
        if root is None:
            continue
        resolved = Path(root).resolve()
        if resolved in seen or not resolved.exists():
            continue
        seen.add(resolved)
        names = _names_near(resolved)
        if names:
            return names
    return None


def _names_near(root: Path) -> list[str] | None:
    search_roots = [root, root / "labels", root / "annotations"]
    if root.parent != root:
        search_roots.append(root.parent)
    for folder in search_roots:
        if not folder.is_dir():
            continue
        for file_name in _CLASS_LIST_FILES:
            names = _names_from_lines(folder / file_name)
            if names:
                return names
        for file_name in ("data.yaml", "data.yml"):
            names = _names_from_yaml(folder / file_name)
            if names:
                return names
    for path in _coco_files(root):
        names = _names_from_coco(path)
        if names:
            return names
    return None


def _names_from_lines(path: Path) -> list[str] | None:
    if not path.is_file():
        return None
    try:
        lines = [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except OSError:
        return None
    return lines or None


def _names_from_yaml(path: Path) -> list[str] | None:
    if not path.is_file():
        return None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("names:"):
            continue
        rest = stripped[len("names:") :].strip()
        if rest.startswith("[") and rest.endswith("]"):
            parts = [
                part.strip().strip("'\"")
                for part in rest[1:-1].split(",")
                if part.strip().strip("'\"")
            ]
            return parts or None
        indexed: dict[int, str] = {}
        sequence: list[str] = []
        for follow in lines[index + 1 :]:
            if follow and not follow.startswith((" ", "\t")):
                break
            item = follow.strip()
            if not item or item.startswith("#"):
                continue
            if item.startswith("- "):
                sequence.append(item[2:].strip().strip("'\""))
                continue
            if ":" in item:
                key, value = item.split(":", 1)
                key = key.strip()
                value = value.strip().strip("'\"")
                if key.isdigit() and value:
                    indexed[int(key)] = value
        if indexed:
            return [indexed.get(i, f"class_{i}") for i in range(max(indexed) + 1)]
        return sequence or None
    return None


def _coco_files(root: Path) -> list[Path]:
    candidates = [
        root / "annotations.json",
        root / "annotations" / "instances_train.json",
        root / "annotations" / "instances_val.json",
        root / "annotations" / "instances_test.json",
    ]
    annotations = root / "annotations"
    if annotations.is_dir():
        candidates.extend(sorted(annotations.glob("*.json")))
    if root.parent != root:
        candidates.append(root.parent / "annotations.json")
        parent_annotations = root.parent / "annotations"
        if parent_annotations.is_dir():
            candidates.extend(
                [
                    parent_annotations / "instances_train.json",
                    parent_annotations / "instances_val.json",
                ]
            )
    seen: set[Path] = set()
    ordered: list[Path] = []
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen or not path.is_file():
            continue
        seen.add(resolved)
        ordered.append(path)
    return ordered


def _names_from_coco(path: Path) -> list[str] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    categories = payload.get("categories") if isinstance(payload, dict) else None
    if not isinstance(categories, list):
        return None
    parsed: list[tuple[int, str]] = []
    for category in categories:
        if not isinstance(category, dict):
            continue
        name = str(category.get("name") or "").strip()
        if not name:
            continue
        try:
            category_id = int(category.get("id"))
        except (TypeError, ValueError):
            category_id = len(parsed) + 1
        parsed.append((category_id, name))
    if not parsed:
        return None
    parsed.sort()
    shift = 1 if parsed[0][0] >= 1 else 0
    by_index = {category_id - shift: name for category_id, name in parsed}
    return [by_index.get(index, f"class_{index}") for index in range(max(by_index) + 1)]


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
