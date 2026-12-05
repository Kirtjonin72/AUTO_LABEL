from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.ai.masks import SIMPLIFY_EPSILON_RATIO
from backend.export.coco_helpers import iter_labeled_images

# Same floor as mask extraction: a speck is not a labeled object.
_MIN_OBJECT_AREA_FRACTION = 0.0015


def _bbox_from_segmentation(seg: list[Any]) -> tuple[float, float, float, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    if not seg:
        return None
    polys = [seg] if isinstance(seg[0], (int, float)) else seg
    for poly in polys:
        if not poly:
            continue
        flat = list(poly)
        for i in range(0, len(flat), 2):
            xs.append(float(flat[i]))
            ys.append(float(flat[i + 1]))
    if not xs:
        return None
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    w = max(0.0, x1 - x0)
    h = max(0.0, y1 - y0)
    if w < 1e-6 or h < 1e-6:
        return None
    return (x0, y0, w, h)


def _coco_bbox_to_yolo_line(bbox: list[float], img_w: int, img_h: int, class_idx: int) -> str:
    x, y, w, h = bbox
    x_c = max(0.0, min(1.0, (x + w / 2.0) / float(img_w)))
    y_c = max(0.0, min(1.0, (y + h / 2.0) / float(img_h)))
    nw = max(0.0, min(1.0, w / float(img_w)))
    nh = max(0.0, min(1.0, h / float(img_h)))
    return f"{class_idx} {x_c:.6f} {y_c:.6f} {nw:.6f} {nh:.6f}"


def _annotation_area_fraction(
    ann: dict[str, Any],
    img_w: int,
    img_h: int,
) -> float:
    area = ann.get("area")
    if area is None:
        bbox = ann.get("bbox") or []
        if len(bbox) >= 4:
            area = float(bbox[2]) * float(bbox[3])
    if not area:
        return 1.0
    return float(area) / float(max(img_w * img_h, 1))


def _simplify_flat_polygon(flat: list[float]) -> list[float]:
    if len(flat) < 8:
        return flat
    points = np.asarray(flat, dtype=np.float32).reshape(-1, 1, 2)
    perimeter = float(cv2.arcLength(points, True))
    epsilon = max(1.0, SIMPLIFY_EPSILON_RATIO * perimeter)
    simplified = cv2.approxPolyDP(points, epsilon, True)
    if simplified is None or len(simplified) < 3:
        return flat
    return simplified.reshape(-1).astype(float).tolist()


def _segmentation_to_yolo_line(
    seg: list[Any],
    img_w: int,
    img_h: int,
    class_idx: int,
) -> str | None:
    if not seg:
        return None
    polys = [seg] if isinstance(seg[0], (int, float)) else seg
    flat: list[float] = []
    for poly in polys:
        if not poly:
            continue
        flat.extend(float(v) for v in poly)
    flat = _simplify_flat_polygon(flat)
    if len(flat) < 6:
        return None
    parts = [str(class_idx)]
    for index in range(0, len(flat) - 1, 2):
        x = max(0.0, min(1.0, flat[index] / float(img_w)))
        y = max(0.0, min(1.0, flat[index + 1] / float(img_h)))
        parts.append(f"{x:.6f}")
        parts.append(f"{y:.6f}")
    return " ".join(parts)


def export_coco_to_yolo_labels(
    coco: dict[str, Any],
    labels_dir: Path,
    *,
    boxes_only: bool = False,
) -> tuple[int, int, list[str]]:
    for key in ("images", "annotations", "categories"):
        if key not in coco:
            raise ValueError(f"Incomplete COCO JSON: missing {key!r}")

    cats = sorted(coco["categories"], key=lambda c: int(c["id"]))
    id_to_idx = {int(c["id"]): i for i, c in enumerate(cats)}
    class_names = [str(c.get("name", f"class_{c['id']}")) for c in cats]

    by_image: dict[int, list[dict[str, Any]]] = {}
    for ann in coco["annotations"]:
        iid = int(ann["image_id"])
        by_image.setdefault(iid, []).append(ann)

    labels_dir.mkdir(parents=True, exist_ok=True)
    for old_label in labels_dir.glob("*.txt"):
        old_label.unlink(missing_ok=True)

    lines_total = 0
    files_written = 0

    for im in iter_labeled_images(coco):
        iid = int(im["id"])
        fn = str(im.get("file_name", ""))
        if not fn:
            continue
        img_w = int(im.get("width", 0))
        img_h = int(im.get("height", 0))
        if img_w <= 0 or img_h <= 0:
            raise ValueError(f"Image {fn!r} has invalid width/height")

        rows: list[str] = []
        for ann in by_image.get(iid, []):
            cid = int(ann["category_id"])
            if cid not in id_to_idx:
                continue
            if _annotation_area_fraction(ann, img_w, img_h) < _MIN_OBJECT_AREA_FRACTION:
                continue
            seg = None if boxes_only else ann.get("segmentation")
            seg_line = _segmentation_to_yolo_line(seg, img_w, img_h, id_to_idx[cid]) if seg else None
            if seg_line:
                rows.append(seg_line)
                lines_total += 1
                continue
            bbox = ann.get("bbox")
            if not bbox or len(bbox) < 4:
                if seg:
                    bb = _bbox_from_segmentation(seg)
                    if bb is None:
                        continue
                    bbox = [bb[0], bb[1], bb[2], bb[3]]
                else:
                    continue
            rows.append(_coco_bbox_to_yolo_line(bbox, img_w, img_h, id_to_idx[cid]))
            lines_total += 1

        if not rows:
            continue

        out_path = labels_dir / f"{Path(fn).stem}.txt"
        out_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        files_written += 1

    (labels_dir / "classes_yolo.txt").write_text(
        "\n".join(class_names) + "\n",
        encoding="utf-8",
    )
    return files_written, lines_total, class_names
