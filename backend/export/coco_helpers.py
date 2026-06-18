from __future__ import annotations

from typing import Any

from backend.export.raster import build_instance_masks, build_semantic_class_map


def _image_lookup(coco: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {int(image["id"]): image for image in coco.get("images") or []}


def _annotation_has_geometry(ann: dict[str, Any]) -> bool:
    segmentation = ann.get("segmentation")
    if segmentation:
        return True
    bbox = ann.get("bbox") or []
    if len(bbox) < 4:
        return False
    _, _, width, height = [float(value) for value in bbox[:4]]
    return width > 0 and height > 0


def annotated_image_ids(coco: dict[str, Any]) -> set[int]:
    ids: set[int] = set()
    for ann in coco.get("annotations") or []:
        if _annotation_has_geometry(ann):
            ids.add(int(ann["image_id"]))
    return ids


def image_ids_with_label_masks(coco: dict[str, Any]) -> set[int]:
    """Images that rasterize to at least one labeled pixel."""
    images_by_id = _image_lookup(coco)
    labeled: set[int] = set()
    for image_id in annotated_image_ids(coco):
        image = images_by_id.get(image_id)
        if image is None:
            continue
        width = int(image["width"])
        height = int(image["height"])
        if width <= 0 or height <= 0:
            continue
        class_map = build_semantic_class_map(coco, image_id, height, width)
        if class_map.any():
            labeled.add(image_id)
            continue
        if build_instance_masks(coco, image_id, height, width):
            labeled.add(image_id)
    return labeled


def iter_labeled_images(coco: dict[str, Any]) -> list[dict[str, Any]]:
    ids = image_ids_with_label_masks(coco)
    if not ids:
        return []
    return [
        image
        for image in coco.get("images") or []
        if int(image["id"]) in ids
    ]
