"""Load YOLO or Pascal VOC boxes that already sit next to a dataset."""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

from backend.export.coco_builder import CocoBuilder
from backend.export.registry import xml_export_dir
from backend.export.yolo_import import discover_class_names, import_yolo_label_file

_LABEL_SKIP = {"class_index.txt", "classes_yolo.txt", "classes.txt"}


def absorb_disk_labels(
    builder: CocoBuilder,
    images_dir: Path,
    export_dir: Path,
) -> bool:
    """Import on-disk boxes once, when the project has no annotations yet.

    Returns whether ``builder`` changed and should be saved.
    """
    info = builder.data.setdefault("info", {})
    if info.get("disk_labels_imported"):
        return _fill_empty_categories(builder, images_dir, export_dir)
    if builder.data.get("annotations"):
        changed = _fill_empty_categories(builder, images_dir, export_dir)
        info["disk_labels_imported"] = True
        return changed

    images = {
        str(image.get("file_name") or ""): image
        for image in builder.data.get("images") or []
        if image.get("file_name")
    }
    if not images:
        return False

    _import_yolo(builder, images, images_dir, export_dir)
    _import_voc(builder, images, images_dir, export_dir)
    info["disk_labels_imported"] = True
    return True


def _fill_empty_categories(
    builder: CocoBuilder,
    images_dir: Path,
    export_dir: Path,
) -> bool:
    if builder.data.get("categories"):
        return False
    names = discover_class_names(export_dir, images_dir)
    if not names:
        return False
    _replace_categories(builder, names)
    return True


def _import_yolo(
    builder: CocoBuilder,
    images: dict[str, dict[str, Any]],
    images_dir: Path,
    export_dir: Path,
) -> bool:
    label_files = _yolo_files(export_dir) + _yolo_files(images_dir)
    class_names = discover_class_names(export_dir, images_dir)
    if class_names:
        _replace_categories(builder, class_names)
    else:
        class_names = ["object"]

    added = False
    for file_name, image in images.items():
        label_path = _match_label(file_name, label_files)
        if label_path is None:
            continue
        imported = import_yolo_label_file(
            label_path,
            int(image["width"]),
            int(image["height"]),
            class_names,
        )
        if not imported:
            continue
        added = True
        for item in imported:
            builder.add_annotation(
                image_id=int(image["id"]),
                category_id=int(item["category_id"]),
                bbox=list(item["bbox"]),
                segmentation=list(item["segmentation"]),
                area=float(item["area"]),
            )
    return added


def _import_voc(
    builder: CocoBuilder,
    images: dict[str, dict[str, Any]],
    images_dir: Path,
    export_dir: Path,
) -> bool:
    added = False
    for file_name, image in images.items():
        stem = Path(file_name).stem
        xml_path = _xml_path(export_dir, stem)
        if not xml_path.is_file():
            sibling = images_dir / f"{stem}.xml"
            xml_path = sibling if sibling.is_file() else xml_path
        if not xml_path.is_file():
            continue
        for box in _voc_boxes(xml_path, int(image["width"]), int(image["height"])):
            added = True
            builder.add_annotation(
                image_id=int(image["id"]),
                category_id=_category_id(builder, box["name"]),
                bbox=box["bbox"],
                segmentation=[box["segmentation"]],
                area=box["area"],
            )
    return added


def _yolo_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return [path for path in folder.rglob("*.txt") if _is_label_txt(path)]


def _match_label(file_name: str, label_files: list[Path]) -> Path | None:
    image_rel = Path(file_name.replace("\\", "/"))
    stem = image_rel.stem
    parent = image_rel.parent.name.lower()
    matches = [path for path in label_files if path.stem == stem]
    if not matches:
        return None
    if parent:
        same_folder = [path for path in matches if path.parent.name.lower() == parent]
        if same_folder:
            matches = same_folder
    if len(matches) == 1:
        return matches[0]
    parts = image_rel.parts
    if parts and parts[0].lower() == "images":
        wanted = Path("labels", *parts[1:]).with_suffix(".txt")
        for path in matches:
            try:
                relative = path.resolve().relative_to(path.anchor)
            except ValueError:
                relative = path
            if relative.as_posix().endswith(wanted.as_posix()):
                return path
    return matches[0]


def _xml_path(export_dir: Path, stem: str) -> Path:
    nested = xml_export_dir(export_dir) / f"{stem}.xml"
    if nested.is_file():
        return nested
    return export_dir / "voc" / f"{stem}.xml"


def _voc_boxes(path: Path, width: int, height: int) -> list[dict[str, Any]]:
    try:
        root = ElementTree.parse(path).getroot()
    except (OSError, ElementTree.ParseError):
        return []
    boxes: list[dict[str, Any]] = []
    for obj in root.findall("object"):
        name = (obj.findtext("name") or "object").strip() or "object"
        bndbox = obj.find("bndbox")
        if bndbox is None:
            continue
        try:
            xmin = float(bndbox.findtext("xmin") or 0)
            ymin = float(bndbox.findtext("ymin") or 0)
            xmax = float(bndbox.findtext("xmax") or 0)
            ymax = float(bndbox.findtext("ymax") or 0)
        except ValueError:
            continue
        box_w = max(0.0, min(width, xmax) - max(0.0, xmin))
        box_h = max(0.0, min(height, ymax) - max(0.0, ymin))
        if box_w <= 0 or box_h <= 0:
            continue
        x = max(0.0, xmin)
        y = max(0.0, ymin)
        boxes.append(
            {
                "name": name,
                "bbox": [x, y, box_w, box_h],
                "segmentation": [x, y, x + box_w, y, x + box_w, y + box_h, x, y + box_h],
                "area": box_w * box_h,
            }
        )
    return boxes


def _category_id(builder: CocoBuilder, name: str) -> int:
    categories = builder.data.setdefault("categories", [])
    for category in categories:
        if str(category.get("name") or "") == name:
            return int(category["id"])
    next_id = max((int(category["id"]) for category in categories), default=0) + 1
    categories.append({"id": next_id, "name": name, "isthing": 1})
    return next_id


def _replace_categories(builder: CocoBuilder, names: list[str]) -> None:
    builder.data["categories"] = [
        {"id": index + 1, "name": name, "isthing": 1}
        for index, name in enumerate(names)
    ]


def _is_label_txt(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() == ".txt" and path.name.lower() not in _LABEL_SKIP
