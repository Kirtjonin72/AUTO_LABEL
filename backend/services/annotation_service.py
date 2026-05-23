from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.ai.masks import normalize_flat_coords
from backend.export.coco_builder import CocoBuilder
from backend.export.yolo import export_coco_to_yolo_labels
from backend.export.yolo_import import _read_class_names, import_yolo_label_file
from backend.utils.coords import (
    bbox_xywh_from_flat,
    bbox_xywh_pixels_from_xyxy_norm,
    bbox_xyxy_norm_from_xywh_pixels,
    denormalize_flat_coords,
    polygon_area,
)
from backend.services.annotation_mode import infer_annotation_mode, set_annotation_mode
from backend.utils.image_io import list_sorted_images


class AnnotationService:
    def load_dataset(self, output_dir: str) -> dict[str, Any]:
        root = Path(output_dir)
        if not root.is_dir():
            raise FileNotFoundError(f"Dataset folder not found: {root}")

        builder, images_dir, imported_yolo = self._ensure_dataset(root)
        images = self._list_images(root, images_dir, builder)
        mode = infer_annotation_mode(builder.data)

        return {
            "type": "dataset_loaded",
            "output_dir": str(root),
            "images": images,
            "categories": builder.data.get("categories") or [],
            "has_labels": bool(builder.data.get("annotations")),
            "imported_yolo": imported_yolo,
            "annotation_mode": mode,
        }

    def get_image_annotations(self, output_dir: str, file_name: str) -> dict[str, Any]:
        root = Path(output_dir)
        builder, images_dir, _ = self._ensure_dataset(root)
        categories = {
            int(category["id"]): str(category["name"])
            for category in builder.data.get("categories") or []
        }
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        image_id = int(image["id"])

        annotations = self._annotations_for_image(
            builder,
            image_id=image_id,
            width=width,
            height=height,
            categories=categories,
        )

        image_path = images_dir / file_name
        if not image_path.is_file():
            image_path = root / file_name

        return {
            "type": "image_annotations",
            "file_name": file_name,
            "width": width,
            "height": height,
            "image_path": str(image_path),
            "annotations": annotations,
        }

    def create_annotation(
        self,
        output_dir: str,
        file_name: str,
        *,
        label: str,
        bbox_norm: list[float],
        category_id: int | None = None,
        polygon_norm: list[float] | None = None,
        polygon_parts: list[list[float]] | None = None,
        export_formats: list[str] | None = None,
    ) -> dict[str, Any]:
        root = Path(output_dir)
        builder, _, _ = self._ensure_dataset(root)
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])

        resolved_category_id = self._resolve_category_id(builder, label, category_id)

        normalized_parts: list[list[float]] = []
        if polygon_parts:
            for part in polygon_parts:
                flat = denormalize_flat_coords(part, width, height)
                if len(flat) >= 6:
                    normalized_parts.append(normalize_flat_coords(flat, width, height))
        elif polygon_norm:
            flat = denormalize_flat_coords(polygon_norm, width, height)
            if len(flat) >= 6:
                normalized_parts.append(normalize_flat_coords(flat, width, height))

        if normalized_parts:
            segmentation = [
                denormalize_flat_coords(part, width, height) for part in normalized_parts
            ]
            x0 = min(min(part[i] for i in range(0, len(part), 2)) for part in segmentation)
            y0 = min(min(part[i + 1] for i in range(0, len(part), 2)) for part in segmentation)
            x1 = max(max(part[i] for i in range(0, len(part), 2)) for part in segmentation)
            y1 = max(max(part[i + 1] for i in range(0, len(part), 2)) for part in segmentation)
            bbox = [x0, y0, x1 - x0, y1 - y0]
            area = float(sum(polygon_area(part) for part in segmentation))
            set_annotation_mode(builder.data, "segmentation")
        else:
            bbox = bbox_xywh_pixels_from_xyxy_norm(bbox_norm, width, height)
            bw, bh = bbox[2], bbox[3]
            segmentation = []
            area = float(bw * bh)
            set_annotation_mode(builder.data, "bbox")

        ann_id = builder.add_annotation(
            image_id=int(image["id"]),
            category_id=resolved_category_id,
            bbox=bbox,
            segmentation=segmentation,
            area=area,
        )
        self._save_exports(root, builder, export_formats)

        return {
            "type": "annotation_created",
            "annotation": {
                "id": ann_id,
                "category_id": resolved_category_id,
                "label": label,
                "bbox_norm": bbox_xyxy_norm_from_xywh_pixels(bbox, width, height),
                "polygon_norm": normalized_parts[0] if normalized_parts else [],
                "polygon_parts": normalized_parts,
            },
        }

    def create_brush_mask(
        self,
        output_dir: str,
        file_name: str,
        *,
        label: str,
        strokes: list[list[float]],
        brush_radius: int,
        category_id: int | None = None,
        export_formats: list[str] | None = None,
    ) -> dict[str, Any]:
        root = Path(output_dir)
        builder, _, _ = self._ensure_dataset(root)
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        resolved_category_id = self._resolve_category_id(builder, label, category_id)

        import numpy as np

        mask = np.zeros((height, width), dtype=np.uint8)
        self._rasterize_brush_strokes(mask, strokes, brush_radius)

        set_annotation_mode(builder.data, "segmentation")
        merged = self._upsert_category_mask(
            builder,
            image_id=int(image["id"]),
            category_id=resolved_category_id,
            label=label,
            new_mask=mask,
            width=width,
            height=height,
        )
        self._save_exports(root, builder, export_formats)
        return {"type": "brush_masks_created", "annotations": [merged]}

    def erase_brush_mask(
        self,
        output_dir: str,
        file_name: str,
        *,
        strokes: list[list[float]],
        brush_radius: int,
        export_formats: list[str] | None = None,
    ) -> dict[str, Any]:
        root = Path(output_dir)
        builder, _, _ = self._ensure_dataset(root)
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        image_id = int(image["id"])
        categories = {
            int(category["id"]): str(category["name"])
            for category in builder.data.get("categories") or []
        }

        erase_mask = np.zeros((height, width), dtype=np.uint8)
        self._rasterize_brush_strokes(erase_mask, strokes, brush_radius)
        erase_mask = ((erase_mask > 0).astype(np.uint8)) * 255

        if erase_mask.max() == 0:
            return {
                "type": "eraser_masks_updated",
                "applied": False,
                "annotations": self._annotations_for_image(
                    builder,
                    image_id=image_id,
                    width=width,
                    height=height,
                    categories=categories,
                ),
            }

        category_ids = {
            int(ann["category_id"])
            for ann in builder.data.get("annotations") or []
            if int(ann["image_id"]) == image_id
        }

        changed = False
        for category_id in category_ids:
            combined = self._category_mask_from_annotations(
                builder,
                image_id,
                category_id,
                width,
                height,
            )
            if not np.any(cv2.bitwise_and(combined, erase_mask)):
                continue
            combined = cv2.bitwise_and(combined, cv2.bitwise_not(erase_mask))
            label = categories.get(category_id, "object")
            self._commit_category_mask(
                builder,
                image_id=image_id,
                category_id=category_id,
                label=label,
                mask=combined,
                width=width,
                height=height,
            )
            changed = True

        if changed:
            set_annotation_mode(builder.data, "segmentation")
            self._save_exports(root, builder, export_formats)

        return {
            "type": "eraser_masks_updated",
            "applied": changed,
            "annotations": self._annotations_for_image(
                builder,
                image_id=image_id,
                width=width,
                height=height,
                categories=categories,
            ),
        }

    def create_sam_point_mask(
        self,
        output_dir: str,
        file_name: str,
        *,
        sam_handle: Any,
        x: float,
        y: float,
        label: str,
        category_id: int | None = None,
        export_formats: list[str] | None = None,
    ) -> dict[str, Any]:
        root = Path(output_dir)
        builder, images_dir, _ = self._ensure_dataset(root)
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        resolved_category_id = self._resolve_category_id(builder, label, category_id)

        image_path = images_dir / file_name
        if not image_path.is_file():
            image_path = root / file_name
        bgr = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if bgr is None:
            raise FileNotFoundError(f"Could not read image: {image_path}")

        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        px = float(x)
        py = float(y)
        if 0.0 <= px <= 1.0 and 0.0 <= py <= 1.0:
            px *= width
            py *= height

        from backend.ai.sam2_tasks import segment_from_points

        mask = segment_from_points(sam_handle, rgb, [(px, py)], [1])

        set_annotation_mode(builder.data, "segmentation")
        merged = self._upsert_category_mask(
            builder,
            image_id=int(image["id"]),
            category_id=resolved_category_id,
            label=label,
            new_mask=mask,
            width=width,
            height=height,
        )
        self._save_exports(root, builder, export_formats)
        return {"type": "sam_masks_created", "annotations": [merged]}

    def update_annotation(
        self,
        output_dir: str,
        annotation_id: int,
        *,
        polygon_norm: list[float] | None = None,
        polygon_parts: list[list[float]] | None = None,
        bbox_norm: list[float] | None = None,
        export_formats: list[str] | None = None,
    ) -> dict[str, Any]:
        root = Path(output_dir)
        coco_path = self._coco_path(root)
        builder = CocoBuilder.from_file(coco_path)
        ann = builder.find_annotation(annotation_id)
        image = builder.find_image(int(ann["image_id"]))
        width = int(image["width"])
        height = int(image["height"])

        normalized_parts: list[list[float]] = []
        if polygon_parts:
            for part in polygon_parts:
                flat = denormalize_flat_coords(part, width, height)
                if len(flat) >= 6:
                    normalized_parts.append(normalize_flat_coords(flat, width, height))
        elif polygon_norm:
            flat = denormalize_flat_coords(polygon_norm, width, height)
            if len(flat) >= 6:
                normalized_parts.append(normalize_flat_coords(flat, width, height))

        if normalized_parts:
            segmentation = [
                denormalize_flat_coords(part, width, height) for part in normalized_parts
            ]
            x0 = min(min(part[i] for i in range(0, len(part), 2)) for part in segmentation)
            y0 = min(min(part[i + 1] for i in range(0, len(part), 2)) for part in segmentation)
            x1 = max(max(part[i] for i in range(0, len(part), 2)) for part in segmentation)
            y1 = max(max(part[i + 1] for i in range(0, len(part), 2)) for part in segmentation)
            bbox = [x0, y0, x1 - x0, y1 - y0]
            area = float(sum(polygon_area(part) for part in segmentation))
        elif bbox_norm:
            bbox = bbox_xywh_pixels_from_xyxy_norm(bbox_norm, width, height)
            bw, bh = bbox[2], bbox[3]
            segmentation = []
            area = float(bw * bh)
        else:
            raise ValueError("polygon_norm, polygon_parts, or bbox_norm is required")

        builder.update_annotation_geometry(
            annotation_id,
            segmentation=segmentation,
            bbox=bbox,
            area=area,
        )
        self._save_exports(root, builder, export_formats)

        return {
            "type": "annotation_updated",
            "annotation": {
                "id": annotation_id,
                "bbox_norm": bbox_xyxy_norm_from_xywh_pixels(bbox, width, height),
                "polygon_norm": normalized_parts[0] if normalized_parts else [],
                "polygon_parts": normalized_parts,
            },
        }

    def delete_annotation(
        self,
        output_dir: str,
        annotation_id: int,
        *,
        export_formats: list[str] | None = None,
    ) -> dict[str, Any]:
        root = Path(output_dir)
        builder = CocoBuilder.from_file(self._coco_path(root))
        builder.data["annotations"] = [
            ann for ann in builder.data.get("annotations") or []
            if int(ann["id"]) != annotation_id
        ]
        self._save_exports(root, builder, export_formats)
        return {"type": "annotation_deleted", "annotation_id": annotation_id}

    def _ensure_dataset(self, root: Path) -> tuple[CocoBuilder, Path, bool]:
        images_dir = self._resolve_images_dir(root)
        coco_path = self._coco_path(root)
        imported_yolo = False

        if coco_path.is_file():
            builder = CocoBuilder.from_file(coco_path)
            self._sync_images(builder, root, images_dir)
            builder.save(coco_path)
            return builder, images_dir, imported_yolo

        class_names = _read_class_names(root / "labels")
        categories = [
            {"id": index + 1, "name": name}
            for index, name in enumerate(class_names)
        ]
        builder = CocoBuilder(categories)
        labels_dir = root / "labels"

        for path in list_sorted_images(images_dir):
            bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if bgr is None:
                continue
            height, width = bgr.shape[:2]
            file_name = path.name
            image_id = builder.add_image(file_name, width, height)

            yolo_path = labels_dir / f"{path.stem}.txt"
            imported = import_yolo_label_file(yolo_path, width, height, class_names)
            if imported:
                imported_yolo = True
            for item in imported:
                builder.add_annotation(
                    image_id=image_id,
                    category_id=int(item["category_id"]),
                    bbox=list(item["bbox"]),
                    segmentation=list(item["segmentation"]),
                    area=float(item["area"]),
                )

        builder.save(coco_path)
        return builder, images_dir, imported_yolo

    def _sync_images(self, builder: CocoBuilder, root: Path, images_dir: Path) -> None:
        known = {str(image["file_name"]) for image in builder.data.get("images") or []}
        for path in list_sorted_images(images_dir):
            if path.name in known:
                continue
            bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if bgr is None:
                continue
            height, width = bgr.shape[:2]
            builder.add_image(path.name, width, height)

    def _list_images(
        self,
        root: Path,
        images_dir: Path,
        builder: CocoBuilder,
    ) -> list[dict[str, Any]]:
        images: list[dict[str, Any]] = []
        for image in builder.data.get("images") or []:
            file_name = str(image["file_name"])
            image_path = images_dir / file_name
            if not image_path.is_file():
                image_path = root / file_name
            images.append(
                {
                    "file_name": file_name,
                    "width": int(image["width"]),
                    "height": int(image["height"]),
                    "image_path": str(image_path),
                }
            )
        return images

    def _resolve_images_dir(self, root: Path) -> Path:
        nested = root / "images"
        if nested.is_dir() and list_sorted_images(nested):
            return nested
        if list_sorted_images(root):
            return root
        nested.mkdir(parents=True, exist_ok=True)
        return nested

    def _resolve_category_id(
        self,
        builder: CocoBuilder,
        label: str,
        category_id: int | None,
    ) -> int:
        if category_id is not None:
            return category_id
        normalized = label.strip().lower()
        for category in builder.data.get("categories") or []:
            if str(category["name"]).strip().lower() == normalized:
                return int(category["id"])
        next_id = max(
            [int(category["id"]) for category in builder.data.get("categories") or []] or [0]
        ) + 1
        builder.data.setdefault("categories", []).append({"id": next_id, "name": label.strip()})
        return next_id

    def _save_exports(
        self,
        root: Path,
        builder: CocoBuilder,
        export_formats: list[str] | None,
    ) -> None:
        coco_path = self._coco_path(root)
        builder.save(coco_path)
        if "yolo" in (export_formats or ["yolo"]):
            export_coco_to_yolo_labels(builder.data, root / "labels")

    def set_dataset_mode(self, output_dir: str, mode: str) -> dict[str, Any]:
        root = Path(output_dir)
        builder, _, _ = self._ensure_dataset(root)
        set_annotation_mode(builder.data, mode)
        builder.save(self._coco_path(root))
        return {
            "type": "annotation_mode_updated",
            "annotation_mode": infer_annotation_mode(builder.data),
        }

    def add_category(self, output_dir: str, name: str) -> dict[str, Any]:
        root = Path(output_dir)
        builder, _, _ = self._ensure_dataset(root)
        normalized = name.strip()
        if not normalized:
            raise ValueError("Category name cannot be empty")

        for category in builder.data.get("categories") or []:
            if str(category["name"]).strip().lower() == normalized.lower():
                raise ValueError(f"Category already exists: {normalized}")

        next_id = max(
            [int(category["id"]) for category in builder.data.get("categories") or []] or [0]
        ) + 1
        category = {"id": next_id, "name": normalized}
        builder.data.setdefault("categories", []).append(category)
        self._save_exports(root, builder, ["yolo"])

        return {
            "type": "category_added",
            "category": category,
            "categories": builder.data.get("categories") or [],
        }

    @staticmethod
    def _densify_polyline(points: np.ndarray, step: float) -> np.ndarray:
        if len(points) < 2:
            return points
        output: list[np.ndarray] = [points[0]]
        for index in range(1, len(points)):
            start = points[index - 1]
            end = points[index]
            distance = float(np.linalg.norm(end - start))
            if distance <= step:
                output.append(end)
                continue
            segments = max(1, int(np.ceil(distance / step)))
            for part in range(1, segments + 1):
                output.append(start + (end - start) * (part / segments))
        return np.array(output, dtype=np.float32)

    @staticmethod
    def _bresenham_line(x0: int, y0: int, x1: int, y1: int):
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        while True:
            yield x0, y0
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    @staticmethod
    def _stamp_circle(mask: np.ndarray, cx: int, cy: int, radius: int) -> None:
        cv2.circle(
            mask,
            (cx, cy),
            radius,
            255,
            -1,
            lineType=cv2.LINE_AA,
        )

    @staticmethod
    def _rasterize_brush_strokes(
        mask: np.ndarray,
        strokes: list[list[float]],
        brush_radius: int,
    ) -> None:
        radius = max(1, int(brush_radius))

        for stroke in strokes:
            if len(stroke) < 2:
                continue
            points = np.round(
                np.array(stroke, dtype=np.float32).reshape(-1, 2),
            ).astype(np.int32)
            if len(points) == 1:
                AnnotationService._stamp_circle(
                    mask,
                    int(points[0][0]),
                    int(points[0][1]),
                    radius,
                )
                continue
            for index in range(len(points) - 1):
                x0, y0 = int(points[index][0]), int(points[index][1])
                x1, y1 = int(points[index + 1][0]), int(points[index + 1][1])
                for bx, by in AnnotationService._bresenham_line(x0, y0, x1, y1):
                    AnnotationService._stamp_circle(mask, bx, by, radius)

    @staticmethod
    def _rasterize_segmentation(
        mask: np.ndarray,
        segmentation: list[Any],
    ) -> None:
        if not segmentation:
            return
        polys = segmentation if isinstance(segmentation[0], list) else [segmentation]
        for poly in polys:
            if not poly or len(poly) < 6:
                continue
            points = np.array(poly, dtype=np.float32).reshape(-1, 2).astype(np.int32)
            temp = np.zeros_like(mask)
            cv2.fillPoly(temp, [points], 255)
            signed_area = cv2.contourArea(points, oriented=True)
            if signed_area >= 0:
                cv2.bitwise_or(mask, temp, dst=mask)
            else:
                cv2.bitwise_and(mask, cv2.bitwise_not(temp), dst=mask)

    def _category_mask_from_annotations(
        self,
        builder: CocoBuilder,
        image_id: int,
        category_id: int,
        width: int,
        height: int,
    ) -> np.ndarray:
        mask = np.zeros((height, width), dtype=np.uint8)
        for ann in builder.data.get("annotations") or []:
            if int(ann["image_id"]) != image_id or int(ann["category_id"]) != category_id:
                continue
            self._rasterize_segmentation(mask, list(ann.get("segmentation") or []))
        return mask

    @staticmethod
    def _remove_category_annotations(
        builder: CocoBuilder,
        image_id: int,
        category_id: int,
    ) -> None:
        builder.data["annotations"] = [
            ann
            for ann in builder.data.get("annotations") or []
            if not (
                int(ann["image_id"]) == image_id
                and int(ann["category_id"]) == category_id
            )
        ]

    def _upsert_category_mask(
        self,
        builder: CocoBuilder,
        *,
        image_id: int,
        category_id: int,
        label: str,
        new_mask: np.ndarray,
        width: int,
        height: int,
    ) -> dict[str, Any]:
        combined = self._category_mask_from_annotations(
            builder,
            image_id,
            category_id,
            width,
            height,
        )
        combined = cv2.bitwise_or(combined, (new_mask > 0).astype(np.uint8) * 255)
        result = self._commit_category_mask(
            builder,
            image_id=image_id,
            category_id=category_id,
            label=label,
            mask=combined,
            width=width,
            height=height,
        )
        if result is None:
            raise ValueError("Mask too small")
        return result

    def _commit_category_mask(
        self,
        builder: CocoBuilder,
        *,
        image_id: int,
        category_id: int,
        label: str,
        mask: np.ndarray,
        width: int,
        height: int,
    ) -> dict[str, Any] | None:
        from backend.ai.masks import mask_to_polygons

        self._remove_category_annotations(builder, image_id, category_id)
        if mask.max() == 0:
            return None

        polygons = mask_to_polygons(mask)
        if not polygons:
            return None

        seg_list = [poly.segmentation for poly in polygons]
        x0 = min(poly.bbox[0] for poly in polygons)
        y0 = min(poly.bbox[1] for poly in polygons)
        x1 = max(poly.bbox[0] + poly.bbox[2] for poly in polygons)
        y1 = max(poly.bbox[1] + poly.bbox[3] for poly in polygons)
        bbox = [x0, y0, x1 - x0, y1 - y0]
        area = float(sum(poly.area for poly in polygons))

        ann_id = builder.add_annotation(
            image_id=image_id,
            category_id=category_id,
            bbox=bbox,
            segmentation=seg_list,
            area=area,
        )
        polygon_parts = [
            normalize_flat_coords(segment, width, height) for segment in seg_list
        ]
        return {
            "id": ann_id,
            "category_id": category_id,
            "label": label,
            "bbox_norm": bbox_xyxy_norm_from_xywh_pixels(bbox, width, height),
            "polygon_norm": polygon_parts[0] if polygon_parts else [],
            "polygon_parts": polygon_parts,
        }

    @staticmethod
    def _annotations_for_image(
        builder: CocoBuilder,
        *,
        image_id: int,
        width: int,
        height: int,
        categories: dict[int, str],
    ) -> list[dict[str, Any]]:
        annotations: list[dict[str, Any]] = []
        for ann in builder.data.get("annotations") or []:
            if int(ann["image_id"]) != image_id:
                continue
            segments = list(ann.get("segmentation") or [])
            polygon_parts: list[list[float]] = []
            for segment in segments:
                flat_segment = list(segment) if isinstance(segment, list) else []
                if len(flat_segment) >= 6:
                    polygon_parts.append(
                        normalize_flat_coords(flat_segment, width, height)
                    )
            flat = polygon_parts[0] if polygon_parts else []
            bbox = list(ann.get("bbox") or [0.0, 0.0, 0.0, 0.0])
            annotations.append(
                {
                    "id": int(ann["id"]),
                    "category_id": int(ann["category_id"]),
                    "label": categories.get(int(ann["category_id"]), "object"),
                    "bbox_norm": bbox_xyxy_norm_from_xywh_pixels(bbox, width, height),
                    "polygon_norm": flat,
                    "polygon_parts": polygon_parts,
                }
            )
        return annotations

    def _coco_path(self, root: Path) -> Path:
        return root / "annotations.json"
