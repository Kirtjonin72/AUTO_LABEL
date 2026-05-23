from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CocoBuilder:
    def __init__(self, categories: list[dict[str, Any]]) -> None:
        self._next_image_id = 1
        self._next_ann_id = 1
        self.data: dict[str, Any] = {
            "images": [],
            "annotations": [],
            "categories": categories,
        }

    def add_image(self, file_name: str, width: int, height: int) -> int:
        image_id = self._next_image_id
        self._next_image_id += 1
        self.data["images"].append(
            {
                "id": image_id,
                "file_name": file_name,
                "width": width,
                "height": height,
            }
        )
        return image_id

    def add_annotation(
        self,
        *,
        image_id: int,
        category_id: int,
        bbox: list[float],
        segmentation: list[list[float]] | None = None,
        area: float | None = None,
    ) -> int:
        ann_id = self._next_ann_id
        self._next_ann_id += 1
        seg = segmentation if segmentation is not None else []
        ann_area = area if area is not None else float(bbox[2] * bbox[3])
        self.data["annotations"].append(
            {
                "id": ann_id,
                "image_id": image_id,
                "category_id": category_id,
                "segmentation": seg,
                "area": ann_area,
                "bbox": bbox,
                "iscrowd": 0,
            }
        )
        return ann_id

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def merge(self, other: "CocoBuilder") -> None:
        image_id_map: dict[int, int] = {}
        for image in other.data["images"]:
            old_id = int(image["id"])
            new_id = self.add_image(
                str(image["file_name"]),
                int(image["width"]),
                int(image["height"]),
            )
            image_id_map[old_id] = new_id

        for ann in other.data["annotations"]:
            old_image_id = int(ann["image_id"])
            if old_image_id not in image_id_map:
                continue
            self.add_annotation(
                image_id=image_id_map[old_image_id],
                category_id=int(ann["category_id"]),
                bbox=list(ann["bbox"]),
                segmentation=list(ann.get("segmentation") or []),
                area=float(ann.get("area", 0.0)),
            )
