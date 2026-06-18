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

    @classmethod
    def from_file(cls, path: Path) -> "CocoBuilder":
        payload = json.loads(path.read_text(encoding="utf-8"))
        categories = list(payload.get("categories") or [])
        builder = cls(categories)
        builder.data = payload
        image_ids = [int(image["id"]) for image in payload.get("images") or []]
        ann_ids = [int(ann["id"]) for ann in payload.get("annotations") or []]
        builder._next_image_id = (max(image_ids) if image_ids else 0) + 1
        builder._next_ann_id = (max(ann_ids) if ann_ids else 0) + 1
        if not builder.data.get("categories"):
            builder.data["categories"] = categories
        return builder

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

    def find_annotation(self, annotation_id: int) -> dict[str, Any]:
        for ann in self.data["annotations"]:
            if int(ann["id"]) == annotation_id:
                return ann
        raise KeyError(f"Annotation {annotation_id} not found")

    def find_image(self, image_id: int) -> dict[str, Any]:
        for image in self.data["images"]:
            if int(image["id"]) == image_id:
                return image
        raise KeyError(f"Image {image_id} not found")

    def find_image_by_name(self, file_name: str) -> dict[str, Any]:
        for image in self.data["images"]:
            if str(image["file_name"]) == file_name:
                return image
        raise KeyError(f"Image {file_name!r} not found")

    def update_annotation_geometry(
        self,
        annotation_id: int,
        *,
        segmentation: list[list[float]],
        bbox: list[float],
        area: float,
    ) -> dict[str, Any]:
        ann = self.find_annotation(annotation_id)
        ann["segmentation"] = segmentation
        ann["bbox"] = bbox
        ann["area"] = area
        return ann

    def save(self, path: Path, *, pretty: bool = False) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if pretty:
            payload = json.dumps(self.data, indent=2, ensure_ascii=False)
        else:
            payload = json.dumps(
                self.data,
                ensure_ascii=False,
                separators=(",", ":"),
            )
        path.write_text(payload, encoding="utf-8")

    def merge(self, other: "CocoBuilder") -> None:
        image_id_map: dict[int, int] = {}
        replaced_image_ids: set[int] = set()
        for image in other.data["images"]:
            old_id = int(image["id"])
            file_name = str(image["file_name"])
            width = int(image["width"])
            height = int(image["height"])
            try:
                existing = self.find_image_by_name(file_name)
                new_id = int(existing["id"])
                existing["width"] = width
                existing["height"] = height
            except KeyError:
                new_id = self.add_image(file_name, width, height)
            image_id_map[old_id] = new_id
            replaced_image_ids.add(new_id)

        if replaced_image_ids:
            self.data["annotations"] = [
                ann
                for ann in self.data.get("annotations") or []
                if int(ann["image_id"]) not in replaced_image_ids
            ]

        for ann in other.data["annotations"]:
            if not isinstance(ann, dict):
                continue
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
