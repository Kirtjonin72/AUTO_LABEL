from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.ai.masks import normalize_flat_coords
from backend.export.coco_builder import CocoBuilder
from backend.export.dispatcher import export_dataset
from backend.export.registry import (
    has_existing_exports,
    list_existing_export_formats,
    normalize_export_formats,
)
from backend.export.yolo_import import _read_class_names, import_yolo_label_file
from backend.utils.coords import (
    bbox_xywh_pixels_from_xyxy_norm,
    bbox_xyxy_norm_from_xywh_pixels,
    denormalize_flat_coords,
    polygon_area,
)
from backend.services.annotation_mode import infer_annotation_mode, set_annotation_mode
from backend.services.dataset_paths import DatasetPaths, resolve_dataset_paths
from backend.services.project_storage import migrate_stray_annotations, purge_stray_annotations
from backend.utils.image_io import list_sorted_images


class AnnotationService:
    def load_dataset(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        paths.export_dir.mkdir(parents=True, exist_ok=True)
        paths.annotations_path.parent.mkdir(parents=True, exist_ok=True)
        migrated = migrate_stray_annotations(paths)

        has_images_dir = paths.images_dir is not None and paths.images_dir.is_dir()
        if not has_images_dir:
            builder = self._load_or_create_builder(paths)
            mode = infer_annotation_mode(builder.data)
            annotation_count = len(builder.data.get("annotations") or [])
            stored_formats = list((builder.data.get("info") or {}).get("export_formats") or ["yolo"])
            allowed_formats = list(
                normalize_export_formats(stored_formats, editor_mode=mode)
            )
            existing_formats = list_existing_export_formats(
                paths.export_dir,
                allowed_formats,
            )
            response = {
                "type": "dataset_loaded",
                "output_dir": str(paths.export_dir),
                "images_dir": str(paths.images_dir) if paths.images_dir else "",
                "annotations_dir": str(paths.annotations_path.parent),
                "export_dir": str(paths.export_dir),
                "images": [],
                "categories": builder.data.get("categories") or [],
                "has_labels": annotation_count > 0,
                "annotation_count": annotation_count,
                "imported_yolo": False,
                "annotation_mode": mode,
                "export_formats": stored_formats,
                "existing_export_formats": existing_formats,
                "needs_images_dir": True,
                "has_exports": annotation_count > 0 and has_existing_exports(
                    paths.export_dir,
                    stored_formats,
                ),
            }
            if paths.project_id:
                response["project_id"] = paths.project_id
            if migrated:
                response["migrated_annotations"] = True
            return response

        builder, images_dir, imported_yolo = self._ensure_dataset(paths)
        images = self._list_images(paths, images_dir, builder)
        mode = infer_annotation_mode(builder.data)
        annotation_count = len(builder.data.get("annotations") or [])
        stored_formats = list((builder.data.get("info") or {}).get("export_formats") or ["yolo"])
        allowed_formats = list(normalize_export_formats(stored_formats, editor_mode=mode))
        existing_formats = list_existing_export_formats(paths.export_dir, allowed_formats)

        response = {
            "type": "dataset_loaded",
            "output_dir": str(paths.export_dir),
            "images_dir": str(paths.images_dir),
            "annotations_dir": str(paths.annotations_path.parent),
            "export_dir": str(paths.export_dir),
            "images": images,
            "categories": builder.data.get("categories") or [],
            "has_labels": annotation_count > 0,
            "annotation_count": annotation_count,
            "imported_yolo": imported_yolo,
            "annotation_mode": mode,
            "export_formats": stored_formats,
            "existing_export_formats": existing_formats,
            "needs_images_dir": False,
            "has_exports": annotation_count > 0 and has_existing_exports(
                paths.export_dir,
                stored_formats,
            ),
        }
        if paths.project_id:
            response["project_id"] = paths.project_id
        if migrated:
            response["migrated_annotations"] = True
        return response

    def get_image_annotations(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        builder, images_dir, _ = self._ensure_dataset(paths)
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
        if not image_path.is_file() and paths.images_dir is not None:
            image_path = paths.images_dir / file_name

        return {
            "type": "image_annotations",
            "file_name": file_name,
            "width": width,
            "height": height,
            "image_path": str(image_path),
            "annotations": annotations,
        }

    def load_all_annotations(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        builder, _, _ = self._ensure_dataset(paths)
        categories = {
            int(category["id"]): str(category["name"])
            for category in builder.data.get("categories") or []
        }
        annotations_by_file: dict[str, list[dict[str, Any]]] = {}
        total = 0
        for image in builder.data.get("images") or []:
            file_name = str(image.get("file_name") or "")
            if not file_name:
                continue
            width = int(image["width"])
            height = int(image["height"])
            image_id = int(image["id"])
            items = self._annotations_for_image(
                builder,
                image_id=image_id,
                width=width,
                height=height,
                categories=categories,
            )
            annotations_by_file[file_name] = items
            total += len(items)

        return {
            "type": "all_annotations_loaded",
            "annotations_by_file": annotations_by_file,
            "annotation_count": total,
        }

    def create_annotation(
        self,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        label = str(payload.get("label") or "object")
        bbox_norm = [float(v) for v in payload["bbox_norm"]]
        category_id = int(payload["category_id"]) if payload.get("category_id") is not None else None
        polygon_norm = [float(v) for v in payload["polygon_norm"]] if payload.get("polygon_norm") else None
        polygon_parts = (
            [[float(v) for v in part] for part in payload.get("polygon_parts") or []]
            if payload.get("polygon_parts")
            else None
        )
        builder, _, _ = self._ensure_dataset(paths)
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
        self._save_edits(paths, builder)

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
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        label = str(payload.get("label") or "object")
        strokes = [list(stroke) for stroke in payload.get("strokes") or []]
        brush_radius = int(payload.get("brush_radius") or 18)
        category_id = int(payload["category_id"]) if payload.get("category_id") is not None else None
        builder, _, _ = self._ensure_dataset(paths)
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        resolved_category_id = self._resolve_category_id(builder, label, category_id)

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
        self._save_edits(paths, builder)
        return {"type": "brush_masks_created", "annotations": [merged]}

    def erase_brush_mask(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        strokes = [list(stroke) for stroke in payload.get("strokes") or []]
        brush_radius = int(payload.get("brush_radius") or 18)
        builder, _, _ = self._ensure_dataset(paths)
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
            self._save_edits(paths, builder)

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

    def create_sam_point_mask(self, payload: dict[str, Any], *, factory: Any) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        label = str(payload.get("label") or "object")
        x = float(payload["x"])
        y = float(payload["y"])
        category_id = int(payload["category_id"]) if payload.get("category_id") is not None else None
        builder, images_dir, _ = self._ensure_dataset(paths)
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        resolved_category_id = self._resolve_category_id(builder, label, category_id)

        image_path = images_dir / file_name
        if not image_path.is_file() and paths.images_dir is not None:
            image_path = paths.images_dir / file_name
        bgr = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if bgr is None:
            raise FileNotFoundError(f"Could not read image: {image_path}")

        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        px = float(x)
        py = float(y)
        if 0.0 <= px <= 1.0 and 0.0 <= py <= 1.0:
            px *= width
            py *= height

        from backend.ai.segmentation_tasks import segment_points

        mask, warning = segment_points(factory, rgb, [(px, py)], [1])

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
        self._save_edits(paths, builder)
        response: dict[str, Any] = {"type": "sam_masks_created", "annotations": [merged]}
        if warning:
            response["warning"] = warning
        return response

    def update_annotation(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        annotation_id = int(payload["annotation_id"])
        polygon_norm = [float(v) for v in payload["polygon_norm"]] if payload.get("polygon_norm") else None
        polygon_parts = (
            [[float(v) for v in part] for part in payload.get("polygon_parts") or []]
            if payload.get("polygon_parts")
            else None
        )
        bbox_norm = [float(v) for v in payload["bbox_norm"]] if payload.get("bbox_norm") else None
        builder, _, _ = self._ensure_dataset(paths)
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
        self._save_edits(paths, builder)

        return {
            "type": "annotation_updated",
            "annotation": {
                "id": annotation_id,
                "bbox_norm": bbox_xyxy_norm_from_xywh_pixels(bbox, width, height),
                "polygon_norm": normalized_parts[0] if normalized_parts else [],
                "polygon_parts": normalized_parts,
            },
        }

    def delete_annotation(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        annotation_id = int(payload["annotation_id"])
        builder, _, _ = self._ensure_dataset(paths)
        builder.data["annotations"] = [
            ann for ann in builder.data.get("annotations") or []
            if int(ann["id"]) != annotation_id
        ]
        self._save_edits(paths, builder)
        return {
            "type": "annotation_deleted",
            "annotation_id": annotation_id,
            "annotation_count": len(builder.data.get("annotations") or []),
        }

    def _ensure_dataset(self, paths: DatasetPaths) -> tuple[CocoBuilder, Path, bool]:
        if paths.images_dir is None or not paths.images_dir.is_dir():
            raise FileNotFoundError("Images folder is not configured for this project")

        images_dir = self._resolve_images_dir(paths.images_dir)
        coco_path = paths.annotations_path
        coco_path.parent.mkdir(parents=True, exist_ok=True)
        paths.export_dir.mkdir(parents=True, exist_ok=True)
        imported_yolo = False

        if coco_path.is_file():
            builder = CocoBuilder.from_file(coco_path)
            self._sync_images(builder, images_dir)
            builder.save(coco_path)
            return builder, images_dir, imported_yolo

        class_names = _read_class_names(paths.export_dir / "labels")
        categories = [
            {"id": index + 1, "name": name}
            for index, name in enumerate(class_names)
        ]
        builder = CocoBuilder(categories)
        labels_dir = paths.export_dir / "labels"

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

    def _sync_images(self, builder: CocoBuilder, images_dir: Path) -> None:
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
        paths: DatasetPaths,
        images_dir: Path,
        builder: CocoBuilder,
    ) -> list[dict[str, Any]]:
        images: list[dict[str, Any]] = []
        for image in builder.data.get("images") or []:
            file_name = str(image["file_name"])
            image_path = images_dir / file_name
            if not image_path.is_file() and paths.images_dir is not None:
                image_path = paths.images_dir / file_name
            images.append(
                {
                    "file_name": file_name,
                    "width": int(image["width"]),
                    "height": int(image["height"]),
                    "image_path": str(image_path),
                }
            )
        return images

    def _load_or_create_builder(self, paths: DatasetPaths) -> CocoBuilder:
        coco_path = paths.annotations_path
        if coco_path.is_file():
            return CocoBuilder.from_file(coco_path)

        builder = CocoBuilder([{"id": 1, "name": "object"}])
        builder.save(coco_path)
        return builder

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

    def sync_exports(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        export_formats = payload.get("export_formats")
        builder, _, _ = self._ensure_dataset(paths)
        annotation_count = len(builder.data.get("annotations") or [])
        if annotation_count == 0:
            return {
                "type": "error",
                "message": "No labels to export. Create annotations in the editor first.",
            }

        editor_mode = infer_annotation_mode(builder.data)
        stored = list((builder.data.get("info") or {}).get("export_formats") or [])
        formats = normalize_export_formats(
            list(export_formats) if export_formats else stored,
            editor_mode=editor_mode,
        )
        builder.data.setdefault("info", {})["export_formats"] = formats
        builder.save(paths.annotations_path)
        export_summary = export_dataset(
            builder.data,
            paths.export_dir,
            formats,
            editor_mode=editor_mode,
        )
        removed: list[str] = []
        if paths.project_id:
            removed = purge_stray_annotations(paths)
        return {
            "type": "exports_synced",
            "export_dir": str(paths.export_dir),
            "export_formats": formats,
            "existing_export_formats": list_existing_export_formats(
                paths.export_dir,
                formats,
            ),
            "export": export_summary,
            "annotation_count": annotation_count,
            "has_exports": has_existing_exports(paths.export_dir, formats),
            "removed_stray_annotations": removed,
        }

    def _save_edits(
        self,
        paths: DatasetPaths,
        builder: CocoBuilder,
    ) -> None:
        """Persist interactive edits to annotations.json only (no training export)."""
        paths.annotations_path.parent.mkdir(parents=True, exist_ok=True)
        builder.save(paths.annotations_path)
        if paths.project_id:
            purge_stray_annotations(paths)

    def add_category(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        name = str(payload.get("name") or "")
        builder, _, _ = self._ensure_dataset(paths)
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
        self._save_edits(paths, builder)

        return {
            "type": "category_added",
            "category": category,
            "categories": builder.data.get("categories") or [],
        }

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
            lineType=cv2.LINE_8,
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
        # fillPoly + bitwise_or: polygon winding must not affect mask rebuild
        # (required for brush merge and eraser intersection tests).
        if not segmentation:
            return
        polys = segmentation if isinstance(segmentation[0], list) else [segmentation]
        contours: list[np.ndarray] = []
        height, width = mask.shape[:2]
        for poly in polys:
            if not poly or len(poly) < 6:
                continue
            points = np.round(
                np.array(poly, dtype=np.float32).reshape(-1, 2),
            ).astype(np.int32)
            points[:, 0] = np.clip(points[:, 0], 0, max(0, width - 1))
            points[:, 1] = np.clip(points[:, 1], 0, max(0, height - 1))
            if len(points) >= 3:
                contours.append(points)
        if not contours:
            return
        layer = np.zeros_like(mask)
        cv2.fillPoly(layer, contours, 255, lineType=cv2.LINE_8)
        cv2.bitwise_or(mask, layer, dst=mask)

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
