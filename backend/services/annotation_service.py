from __future__ import annotations

import time
from dataclasses import dataclass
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
    allowed_formats,
    remove_export_format_files,
    remove_export_artifacts_for_image,
    yolo_export_dir,
)
from backend.export.yolo_import import _read_class_names, import_yolo_label_file
from backend.services.disk_labels import absorb_disk_labels
from backend.utils.coords import (
    bbox_xywh_pixels_from_xyxy_norm,
    bbox_xyxy_norm_from_xywh_pixels,
    denormalize_flat_coords,
    polygon_area,
)
from backend.services.annotation_mode import infer_annotation_mode, set_annotation_mode
from backend.services.dataset_paths import DatasetPaths, resolve_dataset_paths
from backend.services.image_paths import resolve_images_dir
from backend.services.project_storage import migrate_stray_annotations, purge_stray_annotations
from backend.services.project_service import ProjectService
from backend.services.category_colors import (
    assert_color_available,
    ensure_category_color,
    normalize_color_hex,
)
from backend.services.panoptic_categories import (
    is_panoptic_context,
    parse_category_kind,
    public_categories,
    register_category_kind,
    resolve_pipeline_mode,
    unregister_category,
)
from backend.services.dataset_index import DatasetIndex, index_db_path
from backend.services.annotation_store import AnnotationStore
from backend.utils.image_io import images_dir_stats, list_sorted_images, read_image_size
from backend.utils.path_safety import safe_join_under_root, validate_file_name

_MAX_BRUSH_MASK_DIMENSION = 32_768
_MAX_BRUSH_MASK_PIXELS = 100_000_000


def _validate_brush_mask_dimensions(width: int, height: int) -> None:
    """Reject corrupt or unreasonable image dimensions before mask allocation."""
    if width <= 0 or height <= 0:
        raise ValueError("Brush mask dimensions must be positive")
    if width > _MAX_BRUSH_MASK_DIMENSION or height > _MAX_BRUSH_MASK_DIMENSION:
        raise ValueError("Brush mask dimensions exceed the supported limit")
    if width * height > _MAX_BRUSH_MASK_PIXELS:
        raise ValueError("Brush mask pixel count exceeds the supported limit")


# --- Image path and manifest helpers for annotation datasets ---


def resolve_image_path(images_dir: Path, file_name: str) -> Path:
    """Resolve a safe image basename beneath an image root."""
    return safe_join_under_root(images_dir, validate_file_name(file_name))


def resolve_existing_image_path(
    images_dir: Path,
    fallback_dir: Path | None,
    file_name: str,
) -> Path:
    """Prefer the active image folder, then a configured fallback folder."""
    candidate = resolve_image_path(images_dir, file_name)
    if not candidate.is_file() and fallback_dir is not None:
        fallback = resolve_image_path(fallback_dir, file_name)
        if fallback.is_file():
            return fallback
    return candidate


def reconcile_single_image(
    builder: CocoBuilder,
    images_dir: Path,
    file_name: str,
) -> None:
    """Refresh one manifest image's dimensions when the file is available."""
    try:
        image = builder.find_image_by_name(file_name)
        path = resolve_image_path(images_dir, file_name)
    except (KeyError, ValueError):
        return
    if not path.is_file():
        return

    size = read_image_size(path)
    if size is None:
        return

    actual_width, actual_height = size
    if (
        int(image.get("width") or 0) != actual_width
        or int(image.get("height") or 0) != actual_height
    ):
        image["width"] = actual_width
        image["height"] = actual_height


def drop_unused_default_object(builder: CocoBuilder) -> bool:
    """Remove the placeholder class created for empty projects.

    Leaves a class named object alone once something uses it, or once the
    project has any other class.
    """
    categories = list(builder.data.get("categories") or [])
    if len(categories) != 1:
        return False
    category = categories[0]
    if str(category.get("name") or "").strip().lower() != "object":
        return False
    category_id = int(category.get("id") or 0)
    used = any(
        int(ann.get("category_id") or -1) == category_id
        for ann in builder.data.get("annotations") or []
    )
    if used:
        return False
    builder.data["categories"] = []
    return True


def sync_images(builder: CocoBuilder, images_dir: Path) -> None:
    """Synchronize a COCO image manifest with image files on disk."""
    on_disk_names = {path.name for path in list_sorted_images(images_dir)}
    seen_names: set[str] = set()
    kept_images: list[dict] = []
    kept_ids: set[int] = set()

    for image in builder.data.get("images") or []:
        file_name = str(image["file_name"])
        if file_name not in on_disk_names or file_name in seen_names:
            continue
        seen_names.add(file_name)
        kept_images.append(image)
        kept_ids.add(int(image["id"]))

    builder.data["images"] = kept_images
    builder.data["annotations"] = [
        annotation
        for annotation in builder.data.get("annotations") or []
        if int(annotation["image_id"]) in kept_ids
    ]

    for path in list_sorted_images(images_dir):
        if path.name in seen_names:
            continue
        size = read_image_size(path)
        if size is None:
            continue
        width, height = size
        builder.add_image(path.name, width, height)


def reconcile_image_dimensions(builder: CocoBuilder, images_dir: Path) -> bool:
    """Reconcile stored dimensions once and report whether any changed."""
    info = builder.data.setdefault("info", {})
    if info.get("dimensions_reconciled"):
        return False

    changed = False
    for image in builder.data.get("images") or []:
        file_name = str(image.get("file_name") or "")
        if not file_name:
            continue
        try:
            path = resolve_image_path(images_dir, file_name)
        except ValueError:
            continue
        if not path.is_file():
            continue
        size = read_image_size(path)
        if size is None:
            continue
        actual_width, actual_height = size
        if (
            int(image.get("width") or 0) != actual_width
            or int(image.get("height") or 0) != actual_height
        ):
            image["width"] = actual_width
            image["height"] = actual_height
            changed = True

    if changed or builder.data.get("images"):
        info["dimensions_reconciled"] = True
    return changed


@dataclass
class _DatasetSession:
    builder: CocoBuilder
    images_dir: Path
    coco_mtime_ns: int
    image_count: int
    images_max_mtime_ns: int
    raw_by_image_id: dict[int, list[dict[str, Any]]] | None = None
    image_by_name: dict[str, dict[str, Any]] | None = None
    categories_by_id: dict[int, str] | None = None
    category_masks: dict[tuple[int, int], np.ndarray] | None = None
    dataset_index: DatasetIndex | None = None


class AnnotationService:
    _MAX_SAM_SIDE = 1536

    # How long a resolved images dir + fingerprint stays valid without
    # rescanning. Keeps bursts of edits (brush/eraser strokes) from paying a
    # full directory listing + per-file stat on every command, while external
    # changes are still noticed at most this many seconds later.
    _IMAGES_SCAN_TTL_SECONDS = 2.0

    def __init__(self) -> None:
        self._sessions: dict[str, _DatasetSession] = {}
        self._annotation_store = AnnotationStore()
        # images root -> (resolved dir, image count, max mtime ns, scanned at)
        self._images_scan_cache: dict[str, tuple[Path, int, int, float]] = {}

    @staticmethod
    def _session_key(paths: DatasetPaths) -> str:
        return str(paths.annotations_path.resolve())

    @staticmethod
    def _export_format_scope(
        payload: dict[str, Any],
        paths: DatasetPaths,
        builder_data: dict[str, Any],
    ) -> dict[str, str]:
        pipeline_mode = resolve_pipeline_mode(payload, project_id=paths.project_id)
        if pipeline_mode:
            return {"pipeline_mode": pipeline_mode}
        return {"editor_mode": infer_annotation_mode(builder_data)}

    @staticmethod
    def _dataset_export_formats(
        payload: dict[str, Any],
        paths: DatasetPaths,
        builder: CocoBuilder,
        *,
        requested: list[str] | None = None,
    ) -> list[str]:
        scope = AnnotationService._export_format_scope(payload, paths, builder.data)
        stored = list((builder.data.get("info") or {}).get("export_formats") or [])
        source = requested if requested is not None else stored
        return normalize_export_formats(source, **scope)

    def _ensure_all_category_colors(
        self,
        paths: DatasetPaths,
        builder: CocoBuilder,
        *,
        persist: bool = False,
    ) -> None:
        categories = builder.data.get("categories") or []
        changed = False
        for category in categories:
            before = category.get("color")
            ensure_category_color(category, categories)
            if category.get("color") != before:
                changed = True
        if changed and persist:
            self._annotation_store.schedule_save(paths, builder)

    @staticmethod
    def _images_dir_fingerprint(images_dir: Path) -> tuple[int, int]:
        return images_dir_stats(images_dir)

    def _scan_images_root(
        self,
        root: Path,
        *,
        force: bool = False,
    ) -> tuple[Path, int, int]:
        """Resolve the effective images dir and fingerprint it, cached briefly.

        Scanning thousands of files per command made every brush stroke commit
        pay hundreds of ms on Windows. Mutating commands that touch image
        files must call _invalidate_images_scan.
        """
        key = str(root)
        now = time.monotonic()
        if not force:
            cached = self._images_scan_cache.get(key)
            if (
                cached is not None
                and now - cached[3] <= self._IMAGES_SCAN_TTL_SECONDS
            ):
                return cached[0], cached[1], cached[2]
        images_dir = resolve_images_dir(root)
        count, max_mtime = images_dir_stats(images_dir)
        self._images_scan_cache[key] = (images_dir, count, max_mtime, now)
        return images_dir, count, max_mtime

    def _invalidate_images_scan(self, root: Path | None) -> None:
        if root is not None:
            self._images_scan_cache.pop(str(root), None)

    def _touch_session(
        self,
        paths: DatasetPaths,
        builder: CocoBuilder,
        images_dir: Path,
        *,
        image_count: int | None = None,
        images_max_mtime_ns: int | None = None,
        preserve_caches: bool = True,
    ) -> None:
        coco_path = paths.annotations_path
        if image_count is None or images_max_mtime_ns is None:
            image_count, images_max_mtime_ns = self._images_dir_fingerprint(images_dir)
        coco_mtime = int(coco_path.stat().st_mtime_ns) if coco_path.is_file() else 0
        key = self._session_key(paths)
        existing = self._sessions.get(key)
        keep = preserve_caches and existing is not None
        self._sessions[key] = _DatasetSession(
            builder=builder,
            images_dir=images_dir,
            coco_mtime_ns=coco_mtime,
            image_count=image_count,
            images_max_mtime_ns=images_max_mtime_ns,
            raw_by_image_id=existing.raw_by_image_id if keep else None,
            image_by_name=existing.image_by_name if keep else None,
            categories_by_id=existing.categories_by_id if keep else None,
            category_masks=existing.category_masks if keep else None,
            dataset_index=existing.dataset_index if existing else None,
        )

    def _open_index(self, paths: DatasetPaths) -> DatasetIndex:
        return DatasetIndex(index_db_path(paths.annotations_path.parent))

    def release_project(self, project_id: str, project_service: ProjectService) -> None:
        project_dir: Path | None = None
        try:
            paths = project_service.dataset_paths(project_id)
            project_dir = paths.annotations_path.parent.resolve()
            self._annotation_store.discard(paths)
        except FileNotFoundError:
            candidate = project_service._project_dir(project_id)
            if candidate.is_dir():
                project_dir = candidate

        if project_dir is None:
            return

        for key in list(self._sessions.keys()):
            try:
                if Path(key).parent.resolve() != project_dir:
                    continue
            except OSError:
                continue
            session = self._sessions.pop(key, None)
            if session is not None and session.dataset_index is not None:
                session.dataset_index.close()

    def _rebuild_dataset_index(
        self,
        paths: DatasetPaths,
        builder: CocoBuilder,
        images_dir: Path,
        session: _DatasetSession,
        *,
        image_count: int | None = None,
        images_max_mtime_ns: int | None = None,
        coco_mtime_ns: int | None = None,
    ) -> DatasetIndex:
        index = session.dataset_index or self._open_index(paths)
        self._ensure_session_indexes(session, builder)
        labeled_ids = {
            int(ann["image_id"])
            for ann in builder.data.get("annotations") or []
        }
        entries: list[dict[str, Any]] = []
        for image in builder.data.get("images") or []:
            file_name = str(image.get("file_name") or "")
            if not file_name:
                continue
            try:
                image_path = resolve_existing_image_path(
                    images_dir,
                    paths.images_dir,
                    file_name,
                )
            except ValueError:
                # Ignore unsafe names from a hand-edited or imported manifest.
                continue
            if not image_path.is_file():
                continue
            image_id = int(image["id"])
            entries.append(
                {
                    "image_id": image_id,
                    "file_name": file_name,
                    "width": int(image["width"]),
                    "height": int(image["height"]),
                    "image_path": str(image_path),
                    "labeled": image_id in labeled_ids,
                }
            )
        if image_count is None or images_max_mtime_ns is None:
            image_count, images_max_mtime_ns = self._images_dir_fingerprint(images_dir)
        if coco_mtime_ns is None:
            coco_mtime_ns = (
                int(paths.annotations_path.stat().st_mtime_ns)
                if paths.annotations_path.is_file()
                else 0
            )
        index.rebuild(
            entries,
            image_count=image_count,
            images_max_mtime_ns=images_max_mtime_ns,
            coco_mtime_ns=coco_mtime_ns,
        )
        session.dataset_index = index
        return index

    @staticmethod
    def _labeled_by_file_name(builder: CocoBuilder) -> dict[str, bool]:
        labeled_ids = {
            int(ann["image_id"])
            for ann in builder.data.get("annotations") or []
        }
        labeled: dict[str, bool] = {}
        for image in builder.data.get("images") or []:
            file_name = str(image.get("file_name") or "")
            if not file_name:
                continue
            labeled[file_name] = int(image["id"]) in labeled_ids
        return labeled

    def _refresh_index_labels(
        self,
        index: DatasetIndex,
        builder: CocoBuilder,
        coco_mtime_ns: int,
    ) -> bool:
        """Update labeled flags without restatting or rewriting the manifest."""
        return index.update_labeled(
            self._labeled_by_file_name(builder),
            coco_mtime_ns=coco_mtime_ns,
        )

    def _dataset_index_for_session(
        self,
        paths: DatasetPaths,
        builder: CocoBuilder,
        images_dir: Path,
        session: _DatasetSession,
        *,
        rebuild: bool = False,
    ) -> DatasetIndex:
        count = session.image_count
        max_mtime = session.images_max_mtime_ns
        if count <= 0 and max_mtime <= 0:
            count, max_mtime = self._images_dir_fingerprint(images_dir)
        coco_mtime = (
            int(paths.annotations_path.stat().st_mtime_ns)
            if paths.annotations_path.is_file()
            else 0
        )
        index = session.dataset_index or self._open_index(paths)
        session.dataset_index = index
        images_match = index.images_match(
            image_count=count,
            images_max_mtime_ns=max_mtime,
        )
        if rebuild or not images_match:
            index = self._rebuild_dataset_index(
                paths,
                builder,
                images_dir,
                session,
                image_count=count,
                images_max_mtime_ns=max_mtime,
                coco_mtime_ns=coco_mtime,
            )
        elif index.get_meta("coco_mtime_ns") != str(coco_mtime):
            if not self._refresh_index_labels(index, builder, coco_mtime):
                index = self._rebuild_dataset_index(
                    paths,
                    builder,
                    images_dir,
                    session,
                    image_count=count,
                    images_max_mtime_ns=max_mtime,
                    coco_mtime_ns=coco_mtime,
                )
        return index

    def load_dataset(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        paths.export_dir.mkdir(parents=True, exist_ok=True)
        paths.annotations_path.parent.mkdir(parents=True, exist_ok=True)
        migrated = migrate_stray_annotations(paths)

        has_images_dir = paths.images_dir is not None and paths.images_dir.is_dir()
        if not has_images_dir:
            builder = self._load_or_create_builder(paths)
            self._ensure_all_category_colors(paths, builder, persist=True)
            mode = infer_annotation_mode(builder.data)
            annotation_count = len(builder.data.get("annotations") or [])
            export_scope = self._export_format_scope(payload, paths, builder.data)
            stored_formats = self._dataset_export_formats(payload, paths, builder)
            allowed = list(allowed_formats(**export_scope))
            existing_formats = list_existing_export_formats(
                paths.export_dir,
                allowed,
            )
            response = {
                "type": "dataset_loaded",
                "output_dir": str(paths.export_dir),
                "images_dir": str(paths.images_dir) if paths.images_dir else "",
                "annotations_dir": str(paths.annotations_path.parent),
                "export_dir": str(paths.export_dir),
                "images": [],
                "total_images": 0,
                "offset": 0,
                "limit": 0,
                "categories": (
                    public_categories(builder.data)
                    if is_panoptic_context(payload, project_id=paths.project_id)
                    else builder.data.get("categories") or []
                ),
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

        offset = max(0, int(payload.get("offset") or 0))
        builder, images_dir, imported_yolo = self._ensure_dataset(
            paths,
            sync=offset == 0,
        )
        self._ensure_all_category_colors(paths, builder, persist=offset == 0)
        session = self._sessions[self._session_key(paths)]
        index = self._dataset_index_for_session(
            paths,
            builder,
            images_dir,
            session,
        )
        limit_raw = payload.get("limit")
        if limit_raw is None:
            limit = min(500, index.total_count())
            offset = 0
        else:
            limit = min(500, max(1, int(limit_raw)))
        page_images = index.fetch_page(offset, limit)
        total_images = index.total_count()
        labeled_count = index.labeled_count()
        mode = infer_annotation_mode(builder.data)
        annotation_count = len(builder.data.get("annotations") or [])
        export_scope = self._export_format_scope(payload, paths, builder.data)
        stored_formats = self._dataset_export_formats(payload, paths, builder)
        allowed = list(allowed_formats(**export_scope))
        existing_formats = list_existing_export_formats(paths.export_dir, allowed)

        response = {
            "type": "dataset_loaded",
            "output_dir": str(paths.export_dir),
            "images_dir": str(paths.images_dir),
            "annotations_dir": str(paths.annotations_path.parent),
            "export_dir": str(paths.export_dir),
            "images": page_images,
            "total_images": total_images,
            "labeled_count": labeled_count,
            "offset": offset,
            "limit": limit,
            "categories": (
                public_categories(builder.data)
                if is_panoptic_context(payload, project_id=paths.project_id)
                else builder.data.get("categories") or []
            ),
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
        initial_file_name = str(payload.get("initial_file_name") or "").strip()
        if initial_file_name:
            initial_index = index.sort_index_for_file_name(initial_file_name)
            if initial_index is not None:
                response["initial_index"] = initial_index
        return response

    def get_image_annotations(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        builder, images_dir, _ = self._ensure_dataset(
            paths,
            file_name=file_name,
        )
        session = self._sessions[self._session_key(paths)]
        self._ensure_session_indexes(session, builder)
        categories = session.categories_by_id or {}
        image = (session.image_by_name or {}).get(file_name)
        if image is None:
            image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        image_id = int(image["id"])

        raw_list = (session.raw_by_image_id or {}).get(image_id, [])
        annotations = self._annotations_for_image(
            builder,
            image_id=image_id,
            width=width,
            height=height,
            categories=categories,
            raw_annotations=raw_list,
        )

        image_path = resolve_existing_image_path(
            images_dir,
            paths.images_dir,
            file_name,
        )

        return {
            "type": "image_annotations",
            "file_name": file_name,
            "width": width,
            "height": height,
            "image_path": str(image_path),
            "annotations": annotations,
        }

    def get_image_annotations_batch(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_names = [
            str(name)
            for name in (payload.get("file_names") or [])[:12]
            if str(name).strip()
        ]
        if not file_names:
            return {"type": "image_annotations_batch", "images": []}

        builder, images_dir, _ = self._ensure_dataset(paths)
        session = self._sessions[self._session_key(paths)]
        self._ensure_session_indexes(session, builder)
        categories = session.categories_by_id or {}

        images: list[dict[str, Any]] = []
        for file_name in file_names:
            try:
                image = (session.image_by_name or {}).get(file_name)
                if image is None:
                    image = builder.find_image_by_name(file_name)
                width = int(image["width"])
                height = int(image["height"])
                image_id = int(image["id"])
                raw_list = (session.raw_by_image_id or {}).get(image_id, [])
                annotations = self._annotations_for_image(
                    builder,
                    image_id=image_id,
                    width=width,
                    height=height,
                    categories=categories,
                    raw_annotations=raw_list,
                )
                image_path = resolve_existing_image_path(
                    images_dir,
                    paths.images_dir,
                    file_name,
                )
                images.append(
                    {
                        "type": "image_annotations",
                        "file_name": file_name,
                        "width": width,
                        "height": height,
                        "image_path": str(image_path),
                        "annotations": annotations,
                    }
                )
            except (KeyError, ValueError):
                continue

        return {"type": "image_annotations_batch", "images": images}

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
        self._save_edits(paths, builder, file_name=str(payload["file_name"]))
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
        session = self._sessions[self._session_key(paths)]
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        _validate_brush_mask_dimensions(width, height)
        image_id = int(image["id"])
        resolved_category_id = self._resolve_category_id(builder, label, category_id)

        mask = np.zeros((height, width), dtype=np.uint8)
        self._rasterize_brush_strokes(mask, strokes, brush_radius)

        set_annotation_mode(builder.data, "segmentation")
        merged = self._upsert_category_mask(
            builder,
            image_id=image_id,
            category_id=resolved_category_id,
            label=label,
            new_mask=mask,
            width=width,
            height=height,
            session=session,
        )
        self._save_edits(paths, builder, file_name=file_name)
        return {"type": "brush_masks_created", "annotations": [merged]}

    def erase_brush_mask(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        strokes = [list(stroke) for stroke in payload.get("strokes") or []]
        brush_radius = int(payload.get("brush_radius") or 18)
        builder, _, _ = self._ensure_dataset(paths)
        session = self._sessions[self._session_key(paths)]
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        _validate_brush_mask_dimensions(width, height)
        image_id = int(image["id"])
        categories = {
            int(category["id"]): str(category["name"])
            for category in builder.data.get("categories") or []
        }

        erase_mask = np.zeros((height, width), dtype=np.uint8)
        self._rasterize_brush_strokes(erase_mask, strokes, brush_radius)
        erase_mask = ((erase_mask > 0).astype(np.uint8)) * 255

        if erase_mask.max() == 0:
            self._ensure_session_indexes(session, builder)
            raw_list = (session.raw_by_image_id or {}).get(image_id, [])
            return {
                "type": "eraser_masks_updated",
                "applied": False,
                "annotations": self._annotations_for_image(
                    builder,
                    image_id=image_id,
                    width=width,
                    height=height,
                    categories=categories,
                    raw_annotations=raw_list,
                ),
            }

        stroke_bounds = self._stroke_bounds(strokes, brush_radius, width, height)
        category_ids: set[int] = set()
        for ann in builder.data.get("annotations") or []:
            if int(ann["image_id"]) != image_id:
                continue
            if not self._bbox_intersects_bounds(
                list(ann.get("bbox") or []),
                stroke_bounds,
            ):
                continue
            category_ids.add(int(ann["category_id"]))

        changed = False
        for category_id in category_ids:
            combined = self._get_category_mask(
                session,
                builder,
                image_id=image_id,
                category_id=category_id,
                width=width,
                height=height,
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
                session=session,
            )
            changed = True

        if changed:
            set_annotation_mode(builder.data, "segmentation")
            self._save_edits(paths, builder, file_name=file_name)
        self._ensure_session_indexes(session, builder)
        raw_list = (session.raw_by_image_id or {}).get(image_id, [])
        return {
            "type": "eraser_masks_updated",
            "applied": changed,
            "annotations": self._annotations_for_image(
                builder,
                image_id=image_id,
                width=width,
                height=height,
                categories=categories,
                raw_annotations=raw_list,
            ),
        }

    def create_sam_point_mask(self, payload: dict[str, Any], *, factory: Any) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        label = str(payload.get("label") or "object")
        x = float(payload["x"])
        y = float(payload["y"])
        category_id = int(payload["category_id"]) if payload.get("category_id") is not None else None
        builder, images_dir, _ = self._ensure_dataset(paths, file_name=file_name)
        image = builder.find_image_by_name(file_name)
        width = int(image["width"])
        height = int(image["height"])
        resolved_category_id = self._resolve_category_id(builder, label, category_id)

        image_path = resolve_existing_image_path(
            images_dir,
            paths.images_dir,
            file_name,
        )
        bgr = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if bgr is None:
            raise FileNotFoundError(f"Could not read image: {image_path}")

        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        actual_h, actual_w = rgb.shape[:2]
        if actual_w != width or actual_h != height:
            image["width"] = actual_w
            image["height"] = actual_h
            width, height = actual_w, actual_h

        px = float(x)
        py = float(y)
        if 0.0 <= px <= 1.0 and 0.0 <= py <= 1.0:
            px *= width
            py *= height

        sam_rgb = rgb
        sam_px, sam_py = px, py
        max_side = max(width, height)
        if max_side > self._MAX_SAM_SIDE:
            scale = self._MAX_SAM_SIDE / max_side
            sam_w = max(1, int(round(width * scale)))
            sam_h = max(1, int(round(height * scale)))
            sam_rgb = cv2.resize(rgb, (sam_w, sam_h), interpolation=cv2.INTER_AREA)
            sam_px = px * scale
            sam_py = py * scale

        from backend.ai.segmentation_tasks import segment_points

        mask, warning = segment_points(factory, sam_rgb, [(sam_px, sam_py)], [1])
        if mask.shape[0] != height or mask.shape[1] != width:
            mask = cv2.resize(
                mask,
                (width, height),
                interpolation=cv2.INTER_NEAREST,
            )

        set_annotation_mode(builder.data, "segmentation")
        session = self._sessions[self._session_key(paths)]
        merged = self._upsert_category_mask(
            builder,
            image_id=int(image["id"]),
            category_id=resolved_category_id,
            label=label,
            new_mask=mask,
            width=width,
            height=height,
            session=session,
        )
        self._save_edits(paths, builder, file_name=file_name)
        response: dict[str, Any] = {"type": "sam_masks_created", "annotations": [merged]}
        if warning:
            response["warning"] = warning
        return response

    def delete_annotation(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        annotation_id = int(payload["annotation_id"])
        builder, _, _ = self._ensure_dataset(paths)
        file_name: str | None = None
        category_id: int | None = None
        image_id: int | None = None
        try:
            ann = builder.find_annotation(annotation_id)
            image = builder.find_image(int(ann["image_id"]))
            file_name = str(image["file_name"])
            image_id = int(image["id"])
            category_id = int(ann["category_id"])
        except KeyError:
            pass
        builder.data["annotations"] = [
            ann for ann in builder.data.get("annotations") or []
            if int(ann["id"]) != annotation_id
        ]
        session = self._sessions.get(self._session_key(paths))
        if session is not None and image_id is not None and category_id is not None:
            self._drop_category_mask(
                session,
                image_id=image_id,
                category_id=category_id,
            )
        self._save_edits(paths, builder, file_name=file_name)
        return {
            "type": "annotation_deleted",
            "annotation_id": annotation_id,
            "annotation_count": len(builder.data.get("annotations") or []),
        }

    def clear_image_annotations(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        builder, _, _ = self._ensure_dataset(paths)
        image = builder.find_image_by_name(file_name)
        image_id = int(image["id"])
        before = len(builder.data.get("annotations") or [])
        builder.data["annotations"] = [
            ann
            for ann in builder.data.get("annotations") or []
            if int(ann["image_id"]) != image_id
        ]
        removed = before - len(builder.data.get("annotations") or [])
        session = self._sessions.get(self._session_key(paths))
        if session is not None:
            self._drop_category_masks_for_image(session, image_id)
        self._save_edits(paths, builder, file_name=file_name)
        return {
            "type": "image_annotations_cleared",
            "file_name": file_name,
            "removed_count": removed,
            "annotation_count": len(builder.data.get("annotations") or []),
            "annotations": [],
        }

    def restore_image_annotations(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Replace all annotations for one image atomically (used by editor undo/redo)."""
        paths = resolve_dataset_paths(payload)
        file_name = str(payload["file_name"])
        raw_targets = list(payload.get("annotations") or [])
        builder, _, _ = self._ensure_dataset(paths)
        image = builder.find_image_by_name(file_name)
        image_id = int(image["id"])
        width = int(image["width"])
        height = int(image["height"])

        session = self._sessions.get(self._session_key(paths))
        if session is not None:
            self._drop_category_masks_for_image(session, image_id)

        categories = {
            int(category["id"]): str(category["name"])
            for category in builder.data.get("categories") or []
        }
        coco_annotations: list[dict[str, Any]] = []
        has_segmentation = False
        max_ann_id = builder._next_ann_id - 1

        for raw in raw_targets:
            ann_id = int(raw["id"])
            category_id = int(raw["category_id"])
            bbox_norm = [float(v) for v in raw.get("bbox_norm") or [0.0, 0.0, 0.0, 0.0]]
            polygon_norm = (
                [float(v) for v in raw["polygon_norm"]]
                if raw.get("polygon_norm")
                else None
            )
            polygon_parts = (
                [[float(v) for v in part] for part in raw.get("polygon_parts") or []]
                if raw.get("polygon_parts")
                else None
            )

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
                has_segmentation = True
            else:
                bbox = bbox_xywh_pixels_from_xyxy_norm(bbox_norm, width, height)
                bw, bh = bbox[2], bbox[3]
                segmentation = []
                area = float(bw * bh)

            coco_annotations.append(
                {
                    "id": ann_id,
                    "image_id": image_id,
                    "category_id": category_id,
                    "segmentation": segmentation,
                    "bbox": bbox,
                    "area": area,
                    "iscrowd": 0,
                }
            )
            max_ann_id = max(max_ann_id, ann_id)

        if has_segmentation:
            set_annotation_mode(builder.data, "segmentation")

        builder.data["annotations"] = [
            ann
            for ann in builder.data.get("annotations") or []
            if int(ann["image_id"]) != image_id
        ]
        builder.data["annotations"].extend(coco_annotations)
        builder._next_ann_id = max(builder._next_ann_id, max_ann_id + 1)

        self._save_edits(paths, builder, file_name=file_name)
        restored = self._annotations_for_image(
            builder,
            image_id=image_id,
            width=width,
            height=height,
            categories=categories,
            raw_annotations=coco_annotations,
        )
        return {
            "type": "image_annotations_restored",
            "file_name": file_name,
            "annotation_count": len(builder.data.get("annotations") or []),
            "annotations": restored,
        }

    def delete_dataset_image(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        file_name = validate_file_name(str(payload["file_name"]))
        key = self._session_key(paths)
        session = self._sessions.get(key)
        if session is not None:
            builder = session.builder
            images_dir = session.images_dir
        else:
            builder, images_dir, _ = self._ensure_dataset(paths, file_name=file_name)

        image = builder.find_image_by_name(file_name)
        image_id = int(image["id"])

        image_path = resolve_existing_image_path(
            images_dir,
            paths.images_dir,
            file_name,
        )

        annotations = builder.data.get("annotations") or []
        removed_annotations = sum(
            1 for ann in annotations if int(ann["image_id"]) == image_id
        )
        was_labeled = removed_annotations > 0

        deleted_mtime_ns = 0
        if image_path.is_file():
            deleted_mtime_ns = int(image_path.stat().st_mtime_ns)
            image_path.unlink()
            self._invalidate_images_scan(paths.images_dir)
        sidecar = (
            paths.annotations_path.parent
            / "sources"
            / f"{Path(file_name).stem}.source.json"
        )
        sidecar.unlink(missing_ok=True)

        builder.data["images"] = [
            entry
            for entry in builder.data.get("images") or []
            if int(entry["id"]) != image_id
        ]
        builder.data["annotations"] = [
            ann for ann in annotations if int(ann["image_id"]) != image_id
        ]

        remove_export_artifacts_for_image(paths.export_dir, file_name)

        self._annotation_store.flush(paths, builder)
        if paths.project_id:
            purge_stray_annotations(paths)

        coco_mtime = (
            int(paths.annotations_path.stat().st_mtime_ns)
            if paths.annotations_path.is_file()
            else 0
        )

        if session is not None:
            session.builder = builder
            next_image_count = max(0, session.image_count - 1)
            if deleted_mtime_ns >= session.images_max_mtime_ns:
                next_image_count, next_max_mtime = self._images_dir_fingerprint(
                    images_dir
                )
            else:
                next_max_mtime = session.images_max_mtime_ns

            index = session.dataset_index or self._open_index(paths)
            session.dataset_index = index
            if index.total_count() > 0:
                removed_from_index = index.remove_image_by_file_name(
                    file_name,
                    image_count=next_image_count,
                    images_max_mtime_ns=next_max_mtime,
                    coco_mtime_ns=coco_mtime,
                )
                if not removed_from_index:
                    index = self._rebuild_dataset_index(
                        paths,
                        builder,
                        images_dir,
                        session,
                        image_count=next_image_count,
                        images_max_mtime_ns=next_max_mtime,
                        coco_mtime_ns=coco_mtime,
                    )
            session.coco_mtime_ns = coco_mtime
            session.image_count = next_image_count
            session.images_max_mtime_ns = next_max_mtime
            self._remove_image_from_session_indexes(
                session,
                file_name=file_name,
                image_id=image_id,
            )
            total_images = index.total_count() if index.total_count() > 0 else next_image_count
            if index.total_count() > 0:
                labeled_count = index.labeled_count()
            else:
                labeled_count = sum(
                    1
                    for entry in builder.data.get("images") or []
                    if any(
                        int(ann["image_id"]) == int(entry["id"])
                        for ann in builder.data.get("annotations") or []
                    )
                )
        else:
            total_images, _ = self._images_dir_fingerprint(images_dir)
            labeled_count = sum(
                1
                for entry in builder.data.get("images") or []
                if any(
                    int(ann["image_id"]) == int(entry["id"])
                    for ann in builder.data.get("annotations") or []
                )
            )

        return {
            "type": "dataset_image_deleted",
            "file_name": file_name,
            "removed_annotation_count": removed_annotations,
            "was_labeled": was_labeled,
            "total_images": total_images,
            "labeled_count": labeled_count,
            "annotation_count": len(builder.data.get("annotations") or []),
        }

    def _ensure_dataset(
        self,
        paths: DatasetPaths,
        *,
        sync: bool = False,
        file_name: str | None = None,
    ) -> tuple[CocoBuilder, Path, bool]:
        if paths.images_dir is None or not paths.images_dir.is_dir():
            raise FileNotFoundError("Images folder is not configured for this project")

        images_dir, image_count, images_max_mtime = self._scan_images_root(
            paths.images_dir,
            force=sync,
        )
        coco_path = paths.annotations_path
        coco_path.parent.mkdir(parents=True, exist_ok=True)
        paths.export_dir.mkdir(parents=True, exist_ok=True)
        imported_yolo = False

        key = self._session_key(paths)
        coco_mtime = int(coco_path.stat().st_mtime_ns) if coco_path.is_file() else 0
        session = self._sessions.get(key)
        needs_sync = sync or session is None
        if session is not None and not needs_sync:
            if session.coco_mtime_ns != coco_mtime:
                if self._annotation_store.last_saved_mtime_ns(paths) == coco_mtime:
                    # The mtime change came from our own debounced save; the
                    # in-memory builder is authoritative, so adopt the new
                    # mtime instead of paying a full JSON reload + cache wipe
                    # (which made the first brush stroke after a save slow).
                    session.coco_mtime_ns = coco_mtime
                else:
                    needs_sync = True
            if not needs_sync and (
                session.image_count != image_count
                or session.images_max_mtime_ns != images_max_mtime
            ):
                needs_sync = True

        if session is not None and not needs_sync:
            if file_name:
                reconcile_single_image(session.builder, images_dir, file_name)
            return session.builder, session.images_dir, False

        if coco_path.is_file():
            index = self._open_index(paths)
            if needs_sync and index.is_fresh(
                image_count=image_count,
                images_max_mtime_ns=images_max_mtime,
                coco_mtime_ns=coco_mtime,
            ):
                builder = CocoBuilder.from_file(coco_path)
                if absorb_disk_labels(builder, images_dir, paths.export_dir):
                    builder.save(coco_path)
                    imported_yolo = bool(builder.data.get("annotations"))
                    coco_mtime = int(coco_path.stat().st_mtime_ns)
                if drop_unused_default_object(builder):
                    builder.save(coco_path)
                    coco_mtime = int(coco_path.stat().st_mtime_ns)
                self._touch_session(
                    paths,
                    builder,
                    images_dir,
                    image_count=image_count,
                    images_max_mtime_ns=images_max_mtime,
                    preserve_caches=False,
                )
                if file_name:
                    reconcile_single_image(builder, images_dir, file_name)
                index.close()
                return builder, images_dir, imported_yolo

            builder = CocoBuilder.from_file(coco_path)
            if needs_sync:
                stored_mtime = index.get_meta("images_max_mtime_ns")
                images_manifest_stale = (
                    image_count != len(builder.data.get("images") or [])
                    or stored_mtime != str(images_max_mtime)
                )
                if images_manifest_stale:
                    sync_images(builder, images_dir)
                if absorb_disk_labels(builder, images_dir, paths.export_dir):
                    imported_yolo = bool(builder.data.get("annotations"))
                    builder.save(coco_path)
                    coco_mtime = int(coco_path.stat().st_mtime_ns)
                if reconcile_image_dimensions(builder, images_dir):
                    builder.data.setdefault("info", {})["dimensions_reconciled"] = True
                    builder.save(coco_path)
                    coco_mtime = int(coco_path.stat().st_mtime_ns)
                if drop_unused_default_object(builder):
                    builder.save(coco_path)
                    coco_mtime = int(coco_path.stat().st_mtime_ns)
            self._touch_session(
                paths,
                builder,
                images_dir,
                image_count=image_count,
                images_max_mtime_ns=images_max_mtime,
                preserve_caches=False,
            )
            if file_name:
                reconcile_single_image(builder, images_dir, file_name)
            index.close()
            return builder, images_dir, imported_yolo

        labels_dir = yolo_export_dir(paths.export_dir)
        if not (labels_dir / "classes_yolo.txt").is_file():
            labels_dir = paths.export_dir / "labels"
        class_names = _read_class_names(labels_dir)
        categories = [
            {"id": index + 1, "name": name}
            for index, name in enumerate(class_names)
        ]
        builder = CocoBuilder(categories)

        for path in list_sorted_images(images_dir):
            size = read_image_size(path)
            if size is None:
                continue
            width, height = size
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
        self._touch_session(paths, builder, images_dir, preserve_caches=False)
        return builder, images_dir, imported_yolo

    def _ensure_session_indexes(
        self,
        session: _DatasetSession,
        builder: CocoBuilder,
    ) -> None:
        if session.raw_by_image_id is not None:
            return
        session.categories_by_id = {
            int(category["id"]): str(category["name"])
            for category in builder.data.get("categories") or []
        }
        session.image_by_name = {
            str(image["file_name"]): image
            for image in builder.data.get("images") or []
            if image.get("file_name")
        }
        grouped: dict[int, list[dict[str, Any]]] = {}
        for ann in builder.data.get("annotations") or []:
            image_id = int(ann["image_id"])
            grouped.setdefault(image_id, []).append(ann)
        session.raw_by_image_id = grouped

    def _invalidate_session_indexes(self, session: _DatasetSession) -> None:
        session.raw_by_image_id = None
        session.image_by_name = None
        session.categories_by_id = None
        session.category_masks = None

    def _drop_category_masks_for_image(
        self,
        session: _DatasetSession,
        image_id: int,
    ) -> None:
        if not session.category_masks:
            return
        session.category_masks = {
            key: mask
            for key, mask in session.category_masks.items()
            if key[0] != image_id
        }

    def _get_category_mask(
        self,
        session: _DatasetSession,
        builder: CocoBuilder,
        *,
        image_id: int,
        category_id: int,
        width: int,
        height: int,
    ) -> np.ndarray:
        if session.category_masks is None:
            session.category_masks = {}
        key = (image_id, category_id)
        cached = session.category_masks.get(key)
        if cached is not None and cached.shape == (height, width):
            return cached
        mask = self._category_mask_from_annotations(
            builder,
            image_id,
            category_id,
            width,
            height,
        )
        session.category_masks[key] = mask
        return mask

    def _store_category_mask(
        self,
        session: _DatasetSession,
        *,
        image_id: int,
        category_id: int,
        mask: np.ndarray,
    ) -> None:
        if session.category_masks is None:
            session.category_masks = {}
        session.category_masks[(image_id, category_id)] = mask

    def _drop_category_mask(
        self,
        session: _DatasetSession,
        *,
        image_id: int,
        category_id: int,
    ) -> None:
        if session.category_masks:
            session.category_masks.pop((image_id, category_id), None)

    @staticmethod
    def _stroke_bounds(
        strokes: list[list[float]],
        brush_radius: int,
        width: int,
        height: int,
    ) -> tuple[int, int, int, int]:
        radius = max(1, int(brush_radius))
        min_x = width
        min_y = height
        max_x = 0
        max_y = 0
        found = False
        for stroke in strokes:
            if len(stroke) < 2:
                continue
            points = np.round(
                np.array(stroke, dtype=np.float32).reshape(-1, 2),
            ).astype(np.int32)
            if points.size == 0:
                continue
            found = True
            min_x = min(min_x, int(points[:, 0].min()) - radius)
            min_y = min(min_y, int(points[:, 1].min()) - radius)
            max_x = max(max_x, int(points[:, 0].max()) + radius)
            max_y = max(max_y, int(points[:, 1].max()) + radius)
        if not found:
            return 0, 0, 0, 0
        return (
            max(0, min_x),
            max(0, min_y),
            min(width - 1, max_x),
            min(height - 1, max_y),
        )

    @staticmethod
    def _bbox_intersects_bounds(
        bbox_xywh: list[Any],
        bounds: tuple[int, int, int, int],
    ) -> bool:
        if len(bbox_xywh) < 4:
            return True
        x, y, w, h = (float(bbox_xywh[0]), float(bbox_xywh[1]), float(bbox_xywh[2]), float(bbox_xywh[3]))
        if w <= 0 or h <= 0:
            return False
        min_x, min_y, max_x, max_y = bounds
        return not (
            x + w < min_x
            or x > max_x
            or y + h < min_y
            or y > max_y
        )

    def _sync_session_categories(
        self,
        session: _DatasetSession,
        builder: CocoBuilder,
    ) -> None:
        self._ensure_session_indexes(session, builder)
        session.categories_by_id = {
            int(category["id"]): str(category["name"])
            for category in builder.data.get("categories") or []
        }

    def _sync_session_indexes_for_image(
        self,
        session: _DatasetSession,
        builder: CocoBuilder,
        *,
        file_name: str,
    ) -> None:
        self._ensure_session_indexes(session, builder)
        if session.raw_by_image_id is None:
            return
        image = (session.image_by_name or {}).get(file_name)
        if image is None:
            try:
                image = builder.find_image_by_name(file_name)
            except KeyError:
                return
            if session.image_by_name is not None:
                session.image_by_name[file_name] = image
        image_id = int(image["id"])
        session.raw_by_image_id[image_id] = [
            ann
            for ann in builder.data.get("annotations") or []
            if int(ann["image_id"]) == image_id
        ]

    def _remove_image_from_session_indexes(
        self,
        session: _DatasetSession,
        *,
        file_name: str,
        image_id: int,
    ) -> None:
        if session.image_by_name is not None:
            session.image_by_name.pop(file_name, None)
        if session.raw_by_image_id is not None:
            session.raw_by_image_id.pop(image_id, None)

    def sync_manifest_from_disk(self, paths: DatasetPaths) -> CocoBuilder:
        if paths.images_dir is None or not paths.images_dir.is_dir():
            raise FileNotFoundError("Images folder is not configured for this project")

        images_dir = resolve_images_dir(paths.images_dir)
        coco_path = paths.annotations_path
        if coco_path.is_file():
            builder = CocoBuilder.from_file(coco_path)
        else:
            builder = CocoBuilder([])

        sync_images(builder, images_dir)

        builder.save(coco_path)
        return builder

    def _load_or_create_builder(self, paths: DatasetPaths) -> CocoBuilder:
        coco_path = paths.annotations_path
        if coco_path.is_file():
            return CocoBuilder.from_file(coco_path)

        builder = CocoBuilder([])
        builder.save(coco_path)
        return builder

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
        export_scope = self._export_format_scope(payload, paths, builder.data)
        requested = list(export_formats) if export_formats else None
        formats = self._dataset_export_formats(payload, paths, builder, requested=requested)
        builder.data.setdefault("info", {})["export_formats"] = formats
        self._annotation_store.flush(paths, builder)
        export_summary = export_dataset(
            builder.data,
            paths.export_dir,
            formats,
            **export_scope,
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

    def remove_export_format(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        fmt = str(payload.get("format") or "").strip().lower()
        if not fmt:
            return {"type": "error", "message": "Export format is required"}

        builder, _, _ = self._ensure_dataset(paths)
        export_scope = self._export_format_scope(payload, paths, builder.data)
        allowed = normalize_export_formats(
            list((builder.data.get("info") or {}).get("export_formats") or []),
            **export_scope,
        )
        mode_allowed = allowed_formats(**export_scope)
        if fmt not in mode_allowed:
            return {"type": "error", "message": f"Unknown export format: {fmt}"}

        if not remove_export_format_files(paths.export_dir, fmt):
            return {
                "type": "error",
                "message": f"No exported files found for {fmt}",
            }

        stored = [
            item
            for item in list((builder.data.get("info") or {}).get("export_formats") or allowed)
            if item != fmt
        ]
        if stored:
            builder.data.setdefault("info", {})["export_formats"] = stored
        elif "export_formats" in (builder.data.get("info") or {}):
            builder.data.setdefault("info", {})["export_formats"] = []
        self._annotation_store.schedule_save(paths, builder)

        remaining_allowed = normalize_export_formats(stored or None, **export_scope)
        existing = list_existing_export_formats(paths.export_dir, remaining_allowed)
        return {
            "type": "export_format_removed",
            "format": fmt,
            "export_dir": str(paths.export_dir),
            "export_formats": remaining_allowed,
            "existing_export_formats": existing,
            "has_exports": bool(existing),
        }

    def _save_edits(
        self,
        paths: DatasetPaths,
        builder: CocoBuilder,
        *,
        file_name: str | None = None,
        flush: bool = False,
    ) -> None:
        """Persist edits with debounced full COCO save and index labeled flags."""
        if file_name:
            try:
                image = builder.find_image_by_name(file_name)
                image_id = int(image["id"])
                has_labels = any(
                    int(ann["image_id"]) == image_id
                    for ann in builder.data.get("annotations") or []
                )
                session = self._sessions.get(self._session_key(paths))
                if session is not None:
                    index = session.dataset_index or self._open_index(paths)
                    session.dataset_index = index
                    index.set_labeled_for_file_name(file_name, has_labels)
            except (KeyError, ValueError):
                pass

        if flush:
            self._annotation_store.flush(paths, builder)
        else:
            self._annotation_store.schedule_save(paths, builder)

        if paths.project_id:
            purge_stray_annotations(paths)
        if paths.images_dir is not None:
            # Reuse the session's resolved dir + fingerprint: _ensure_dataset
            # validated them at the start of this command and edits only touch
            # annotations, so rescanning the images folder here (hundreds of
            # ms on large datasets) would be wasted I/O per brush stroke.
            existing = self._sessions.get(self._session_key(paths))
            if existing is not None:
                self._touch_session(
                    paths,
                    builder,
                    existing.images_dir,
                    image_count=existing.image_count,
                    images_max_mtime_ns=existing.images_max_mtime_ns,
                )
            else:
                images_dir, image_count, images_max_mtime = self._scan_images_root(
                    paths.images_dir,
                )
                self._touch_session(
                    paths,
                    builder,
                    images_dir,
                    image_count=image_count,
                    images_max_mtime_ns=images_max_mtime,
                )
            session = self._sessions[self._session_key(paths)]
            if file_name:
                self._sync_session_indexes_for_image(
                    session,
                    builder,
                    file_name=file_name,
                )
            elif flush:
                self._sync_session_categories(session, builder)
            else:
                self._invalidate_session_indexes(session)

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
        is_thing = (
            parse_category_kind(payload)
            if is_panoptic_context(payload, project_id=paths.project_id)
            else True
        )
        category = {"id": next_id, "name": normalized}
        if is_panoptic_context(payload, project_id=paths.project_id):
            category["isthing"] = 1 if is_thing else 0
        categories = builder.data.setdefault("categories", [])
        categories.append(category)
        ensure_category_color(category, categories)
        if is_panoptic_context(payload, project_id=paths.project_id):
            register_category_kind(builder.data, next_id, is_thing=is_thing)
        self._save_edits(paths, builder, flush=True)

        return {
            "type": "category_added",
            "category": category,
            "categories": (
                public_categories(builder.data)
                if is_panoptic_context(payload, project_id=paths.project_id)
                else builder.data.get("categories") or []
            ),
        }

    def rename_category(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        category_id = int(payload["category_id"])
        normalized = str(payload.get("name") or "").strip()
        if not normalized:
            raise ValueError("Category name cannot be empty")

        builder, _, _ = self._ensure_dataset(paths)
        categories = builder.data.get("categories") or []
        if not any(int(category["id"]) == category_id for category in categories):
            raise ValueError(f"Category not found: {category_id}")

        for category in categories:
            if (
                int(category["id"]) != category_id
                and str(category["name"]).strip().lower() == normalized.lower()
            ):
                raise ValueError(f"Category already exists: {normalized}")

        for category in categories:
            if int(category["id"]) == category_id:
                category["name"] = normalized
                break

        self._save_edits(paths, builder, flush=True)
        return {
            "type": "category_renamed",
            "category": {"id": category_id, "name": normalized},
            "categories": (
                public_categories(builder.data)
                if is_panoptic_context(payload, project_id=paths.project_id)
                else builder.data.get("categories") or []
            ),
        }

    def set_category_color(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        category_id = int(payload["category_id"])
        color_hex = normalize_color_hex(str(payload.get("color") or ""))
        if color_hex is None:
            raise ValueError("Color is required (#RRGGBB)")

        builder, _, _ = self._ensure_dataset(paths)
        categories = builder.data.get("categories") or []
        target = next(
            (category for category in categories if int(category["id"]) == category_id),
            None,
        )
        if target is None:
            raise ValueError(f"Category not found: {category_id}")

        assert_color_available(categories, color_hex, category_id=category_id)
        target["color"] = color_hex
        self._save_edits(paths, builder, flush=True)

        return {
            "type": "category_color_updated",
            "category": {
                "id": category_id,
                "name": str(target.get("name") or ""),
                "color": color_hex,
            },
            "categories": (
                public_categories(builder.data)
                if is_panoptic_context(payload, project_id=paths.project_id)
                else builder.data.get("categories") or []
            ),
        }

    def delete_category(self, payload: dict[str, Any]) -> dict[str, Any]:
        paths = resolve_dataset_paths(payload)
        category_id = int(payload["category_id"])
        builder, images_dir, _ = self._ensure_dataset(paths)
        categories = builder.data.get("categories") or []
        if not any(int(category["id"]) == category_id for category in categories):
            raise ValueError(f"Category not found: {category_id}")

        before = len(builder.data.get("annotations") or [])
        builder.data["annotations"] = [
            ann
            for ann in builder.data.get("annotations") or []
            if int(ann["category_id"]) != category_id
        ]
        removed_annotations = before - len(builder.data.get("annotations") or [])
        builder.data["categories"] = [
            category
            for category in categories
            if int(category["id"]) != category_id
        ]
        if is_panoptic_context(payload, project_id=paths.project_id):
            unregister_category(builder.data, category_id)
        self._save_edits(paths, builder, flush=True)
        if paths.project_id:
            purge_stray_annotations(paths)

        key = self._session_key(paths)
        session = self._sessions.get(key)
        if session is not None and images_dir is not None:
            self._touch_session(
                paths,
                builder,
                images_dir,
                preserve_caches=False,
            )
            session = self._sessions[key]
            coco_mtime = (
                int(paths.annotations_path.stat().st_mtime_ns)
                if paths.annotations_path.is_file()
                else 0
            )
            index = session.dataset_index or self._open_index(paths)
            session.dataset_index = index
            if not self._refresh_index_labels(index, builder, coco_mtime):
                self._rebuild_dataset_index(paths, builder, images_dir, session)
            self._invalidate_session_indexes(session)
            labeled_count = session.dataset_index.labeled_count() if session.dataset_index else 0
        else:
            labeled_count = sum(
                1
                for entry in builder.data.get("images") or []
                if any(
                    int(ann["image_id"]) == int(entry["id"])
                    for ann in builder.data.get("annotations") or []
                )
            )

        return {
            "type": "category_deleted",
            "category_id": category_id,
            "categories": (
                public_categories(builder.data)
                if is_panoptic_context(payload, project_id=paths.project_id)
                else builder.data.get("categories") or []
            ),
            "annotation_count": len(builder.data.get("annotations") or []),
            "removed_annotation_count": removed_annotations,
            "labeled_count": labeled_count,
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
        session: _DatasetSession | None = None,
    ) -> dict[str, Any]:
        if session is not None:
            combined = self._get_category_mask(
                session,
                builder,
                image_id=image_id,
                category_id=category_id,
                width=width,
                height=height,
            )
        else:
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
            session=session,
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
        session: _DatasetSession | None = None,
    ) -> dict[str, Any] | None:
        from backend.ai.masks import mask_to_polygons

        self._remove_category_annotations(builder, image_id, category_id)
        if mask.max() == 0:
            if session is not None:
                self._drop_category_mask(
                    session,
                    image_id=image_id,
                    category_id=category_id,
                )
            return None

        if session is not None:
            self._store_category_mask(
                session,
                image_id=image_id,
                category_id=category_id,
                mask=mask.copy(),
            )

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
        raw_annotations: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        if raw_annotations is None:
            raw_annotations = [
                ann
                for ann in builder.data.get("annotations") or []
                if int(ann["image_id"]) == image_id
            ]
        annotations: list[dict[str, Any]] = []
        for ann in raw_annotations:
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
