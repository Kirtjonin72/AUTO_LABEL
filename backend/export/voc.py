from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import Element, SubElement, tostring

from xml.dom import minidom

from backend.export.coco_helpers import iter_labeled_images


def _pretty_xml(element: Element) -> str:
    rough = tostring(element, encoding="unicode")
    return minidom.parseString(rough).toprettyxml(indent="  ")


def export_coco_to_voc(
    coco: dict[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    categories = {
        int(cat["id"]): str(cat.get("name", f"class_{cat['id']}"))
        for cat in coco.get("categories") or []
    }
    by_image: dict[int, list[dict[str, Any]]] = {}
    for ann in coco.get("annotations") or []:
        by_image.setdefault(int(ann["image_id"]), []).append(ann)

    files_written = 0
    objects_total = 0
    for image in iter_labeled_images(coco):
        image_id = int(image["id"])
        file_name = str(image.get("file_name", ""))
        if not file_name:
            continue
        width = int(image["width"])
        height = int(image["height"])

        annotation = Element("annotation")
        SubElement(annotation, "folder").text = "images"
        SubElement(annotation, "filename").text = file_name
        size = SubElement(annotation, "size")
        SubElement(size, "width").text = str(width)
        SubElement(size, "height").text = str(height)
        SubElement(size, "depth").text = "3"

        image_objects = 0
        for ann in by_image.get(image_id, []):
            bbox = ann.get("bbox") or []
            if len(bbox) < 4:
                continue
            x, y, w, h = [float(v) for v in bbox[:4]]
            xmin = max(0, int(round(x)))
            ymin = max(0, int(round(y)))
            xmax = min(width, int(round(x + w)))
            ymax = min(height, int(round(y + h)))
            if xmax <= xmin or ymax <= ymin:
                continue

            obj = SubElement(annotation, "object")
            category_id = int(ann["category_id"])
            SubElement(obj, "name").text = categories.get(category_id, str(category_id))
            SubElement(obj, "pose").text = "Unspecified"
            SubElement(obj, "truncated").text = "0"
            SubElement(obj, "difficult").text = "0"
            bndbox = SubElement(obj, "bndbox")
            SubElement(bndbox, "xmin").text = str(xmin)
            SubElement(bndbox, "ymin").text = str(ymin)
            SubElement(bndbox, "xmax").text = str(xmax)
            SubElement(bndbox, "ymax").text = str(ymax)
            objects_total += 1
            image_objects += 1

        if image_objects == 0:
            continue

        out_path = output_dir / f"{Path(file_name).stem}.xml"
        out_path.write_text(_pretty_xml(annotation), encoding="utf-8")
        files_written += 1

    return {
        "dir": str(output_dir),
        "files_written": files_written,
        "objects_written": objects_total,
    }
