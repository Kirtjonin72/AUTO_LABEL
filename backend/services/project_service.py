from __future__ import annotations

import json
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import PROJECTS_DIR
from backend.services.annotation_mode import set_annotation_mode
from backend.services.dataset_layout import infer_dataset_layout
from backend.services.dataset_index import DatasetIndex, index_db_path
from backend.services.dataset_paths import DatasetPaths
from backend.services.project_storage import migrate_stray_annotations
from backend.export.registry import DEFAULT_FORMATS_BY_PIPELINE_MODE
from backend.services.pipeline_mode import (
    annotation_mode_for_pipeline,
    normalize_pipeline_mode,
)
from backend.services.panoptic_categories import initial_panoptic_annotations_info
from backend.utils.image_io import list_images_for_dataset
from backend.utils.path_safety import (
    safe_join_under_root,
    validate_file_name,
    validate_project_id,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class ProjectService:
    def __init__(self) -> None:
        PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

    def _project_dir(self, project_id: str) -> Path:
        validated_id = validate_project_id(project_id)
        return safe_join_under_root(PROJECTS_DIR, validated_id)

    def _project_file(self, project_id: str) -> Path:
        return self._project_dir(project_id) / "project.json"

    def _read_project(self, project_id: str) -> dict[str, Any]:
        path = self._project_file(project_id)
        if not path.is_file():
            raise FileNotFoundError(f"Project not found: {project_id}")
        return json.loads(path.read_text(encoding="utf-8"))

    def _write_project(self, project: dict[str, Any]) -> None:
        project_id = str(project["id"])
        project_dir = self._project_dir(project_id)
        project_dir.mkdir(parents=True, exist_ok=True)
        project["updated_at"] = _utc_now()
        self._project_file(project_id).write_text(
            json.dumps(project, indent=2),
            encoding="utf-8",
        )

    def _resolve_images_dir(self, project: dict[str, Any]) -> Path | None:
        raw = str(project.get("images_dir") or "").strip()
        if not raw:
            return None
        # Legacy folder mode permits arbitrary user-selected locations. Resolve
        # them canonically without restricting them to project storage.
        return Path(raw).resolve(strict=False)

    def _resolve_export_dir(self, project: dict[str, Any], project_dir: Path) -> Path:
        raw = str(project.get("export_dir") or "").strip()
        if raw:
            export_dir = Path(raw).resolve(strict=False)
        else:
            export_dir = safe_join_under_root(project_dir, "exports")
        export_dir.mkdir(parents=True, exist_ok=True)
        return export_dir

    def _ensure_annotations(
        self,
        project_dir: Path,
        *,
        annotation_mode: str = "bbox",
        pipeline_mode: str = "detection",
    ) -> None:
        annotations_path = project_dir / "annotations.json"
        if annotations_path.is_file():
            return
        default_formats = list(
            DEFAULT_FORMATS_BY_PIPELINE_MODE.get(pipeline_mode, [])
        )
        payload = {
            "images": [],
            "annotations": [],
            "categories": [],
            "info": {
                "export_formats": default_formats,
                "annotation_mode": annotation_mode,
            },
        }
        if pipeline_mode == "panoptic":
            payload["info"] = initial_panoptic_annotations_info(
                export_formats=default_formats,
                annotation_mode=annotation_mode,
            )
        set_annotation_mode(payload, annotation_mode)
        annotations_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _suggest_name(self) -> str:
        existing = {
            str(project.get("name") or "")
            for project in self._iter_projects()
        }
        index = 1
        while True:
            candidate = f"New Project #{index}"
            if candidate not in existing:
                return candidate
            index += 1

    def _iter_projects(self) -> list[dict[str, Any]]:
        projects: list[dict[str, Any]] = []
        if not PROJECTS_DIR.is_dir():
            return projects
        for entry in PROJECTS_DIR.iterdir():
            if not entry.is_dir():
                continue
            project_file = entry / "project.json"
            if not project_file.is_file():
                continue
            try:
                projects.append(json.loads(project_file.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
        return projects

    def dataset_paths(self, project_id: str) -> DatasetPaths:
        project = self._read_project(project_id)
        project_dir = self._project_dir(project_id)
        images_dir = self._resolve_images_dir(project)
        export_dir = self._resolve_export_dir(project, project_dir)
        return DatasetPaths(
            images_dir=images_dir,
            annotations_path=project_dir / "annotations.json",
            export_dir=export_dir,
            project_id=project_id,
        )

    def _make_cover(self, images_dir: Path, project_dir: Path) -> str | None:
        images = list_images_for_dataset(images_dir)
        if not images:
            return None
        return self._set_cover_from_file(images[0], project_dir)

    def _set_cover_from_file(self, source: Path, project_dir: Path) -> str | None:
        if not source.is_file():
            return None

        bgr = self._read_bgr_image(source)
        if bgr is None:
            raise ValueError(f"Could not read image for cover: {source}")

        height, width = bgr.shape[:2]
        max_side = 480
        scale = min(1.0, max_side / max(height, width))
        if scale < 1.0:
            bgr = cv2.resize(
                bgr,
                (int(width * scale), int(height * scale)),
                interpolation=cv2.INTER_AREA,
            )

        cover_name = "cover.jpg"
        cover_path = project_dir / cover_name
        if not cv2.imwrite(str(cover_path), bgr):
            raise ValueError(f"Could not write cover image to {cover_path}")
        return cover_name

    @staticmethod
    def _read_bgr_image(source: Path) -> np.ndarray | None:
        bgr = cv2.imread(str(source), cv2.IMREAD_COLOR)
        if bgr is not None:
            return bgr
        try:
            payload = np.fromfile(str(source), dtype=np.uint8)
        except OSError:
            return None
        if payload.size == 0:
            return None
        return cv2.imdecode(payload, cv2.IMREAD_COLOR)

    def create_project(
        self,
        *,
        name: str,
        images_dir: str | None = None,
        export_dir: str | None = None,
        dataset_dir: str | None = None,
        pipeline_mode: str | None = None,
        annotation_mode: str | None = None,
    ) -> dict[str, Any]:
        inferred_name = ""
        images_path: Path | None = None
        export_resolved: str | None = None
        if dataset_dir and str(dataset_dir).strip():
            images_path, export_path, inferred_name = infer_dataset_layout(dataset_dir)
            export_resolved = str(export_path)

        normalized_name = name.strip() or inferred_name or self._suggest_name()
        normalized_pipeline = normalize_pipeline_mode(
            pipeline_mode,
            annotation_mode=annotation_mode,
        )
        normalized_mode = annotation_mode_for_pipeline(normalized_pipeline)

        if images_dir and images_dir.strip():
            images_path = Path(images_dir.strip())
            if not images_path.is_dir():
                raise FileNotFoundError(f"Images folder not found: {images_path}")

        project_id = uuid.uuid4().hex[:12]
        project_dir = self._project_dir(project_id)
        project_dir.mkdir(parents=True, exist_ok=True)

        if export_dir and export_dir.strip():
            export_path = Path(export_dir.strip())
            export_path.mkdir(parents=True, exist_ok=True)
            export_resolved = str(export_path.resolve())
        elif export_resolved is None:
            export_resolved = str((project_dir / "exports").resolve())
            (project_dir / "exports").mkdir(parents=True, exist_ok=True)

        cover_name = self._make_cover(images_path, project_dir) if images_path else None
        now = _utc_now()
        project = {
            "id": project_id,
            "name": normalized_name,
            "images_dir": str(images_path.resolve()) if images_path else "",
            "export_dir": export_resolved,
            "pipeline_mode": normalized_pipeline,
            "annotation_mode": normalized_mode,
            "cover_file": cover_name,
            "created_at": now,
            "updated_at": now,
        }
        self._write_project(project)
        self._ensure_annotations(
            project_dir,
            annotation_mode=normalized_mode,
            pipeline_mode=normalized_pipeline,
        )
        self._adopt_existing_annotations(project_dir, Path(export_resolved))

        return {"type": "project_created", "project": self._public_view(project)}

    @staticmethod
    def _adopt_existing_annotations(project_dir: Path, export_dir: Path) -> None:
        source = export_dir / "annotations.json"
        dest = project_dir / "annotations.json"
        if not source.is_file():
            return
        try:
            if source.resolve() == dest.resolve():
                return
            payload = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(payload, dict) or not payload.get("annotations"):
            return
        dest.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def update_project(
        self,
        project_id: str,
        *,
        name: str | None = None,
        images_dir: str | None = None,
        export_dir: str | None = None,
        cover_image_path: str | None = None,
        reset_cover: bool | None = None,
    ) -> dict[str, Any]:
        project = self._read_project(project_id)
        project_dir = self._project_dir(project_id)

        if name is not None:
            normalized_name = name.strip()
            if not normalized_name:
                raise ValueError("Project name cannot be empty")
            project["name"] = normalized_name

        if images_dir is not None:
            raw = images_dir.strip()
            if raw:
                images_path = Path(raw)
                if not images_path.is_dir():
                    raise FileNotFoundError(f"Images folder not found: {images_path}")
                project["images_dir"] = str(images_path.resolve())
                if not project.get("cover_custom"):
                    cover_name = self._make_cover(images_path, project_dir)
                    project["cover_file"] = cover_name
            else:
                project["images_dir"] = ""
                project["cover_file"] = None
                project["cover_custom"] = False
                cover_path = project_dir / "cover.jpg"
                if cover_path.is_file():
                    cover_path.unlink()

        if export_dir is not None:
            raw = export_dir.strip()
            if not raw:
                raise ValueError("Export folder cannot be empty")
            export_path = Path(raw)
            export_path.mkdir(parents=True, exist_ok=True)
            project["export_dir"] = str(export_path.resolve())

        if reset_cover:
            project["cover_custom"] = False
            images_path = self._resolve_images_dir(project)
            if images_path is not None and images_path.is_dir():
                project["cover_file"] = self._make_cover(images_path, project_dir)
            else:
                project["cover_file"] = None
                cover_path = project_dir / "cover.jpg"
                if cover_path.is_file():
                    cover_path.unlink()

        if cover_image_path is not None:
            raw = cover_image_path.strip()
            if not raw:
                raise ValueError("Cover image path cannot be empty")
            source = Path(raw)
            if not source.is_file():
                raise FileNotFoundError(f"Cover image not found: {source}")
            project["cover_file"] = self._set_cover_from_file(source, project_dir)
            project["cover_custom"] = True

        self._write_project(project)
        if images_dir is not None or export_dir is not None:
            migrate_stray_annotations(self.dataset_paths(project_id))
        return {"type": "project_updated", "project": self._public_view(project)}

    def list_projects(self) -> dict[str, Any]:
        projects: list[dict[str, Any]] = []
        if not PROJECTS_DIR.is_dir():
            return {"type": "projects_list", "projects": projects}

        entries = sorted(
            PROJECTS_DIR.iterdir(),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        for entry in entries:
            if not entry.is_dir():
                continue
            project_file = entry / "project.json"
            if not project_file.is_file():
                continue
            try:
                project = json.loads(project_file.read_text(encoding="utf-8"))
                projects.append(self._public_view(project))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue

        return {"type": "projects_list", "projects": projects}

    def _path_is_under(self, path: Path, root: Path) -> bool:
        try:
            path.resolve(strict=False).relative_to(root.resolve(strict=False))
        except ValueError:
            return False
        return True

    def _images_dir_shared_with_other_project(
        self,
        project_id: str,
        images_dir: Path,
    ) -> bool:
        target = images_dir.resolve(strict=False)
        for project in self._iter_projects():
            if str(project.get("id") or "") == project_id:
                continue
            other = self._resolve_images_dir(project)
            if other is not None and other.resolve(strict=False) == target:
                return True
        return False

    def _external_images_dir(self, project: dict[str, Any], project_dir: Path) -> Path | None:
        """Image folder to remove when it lives outside the project directory."""
        images_dir = self._resolve_images_dir(project)
        if images_dir is None or not images_dir.is_dir() or images_dir.is_symlink():
            return None
        resolved = images_dir.resolve(strict=False)
        if resolved == project_dir or self._path_is_under(resolved, project_dir):
            return None
        if self._path_is_under(project_dir, resolved):
            return None
        if len(resolved.parts) < 3:
            return None
        home = Path.home().resolve(strict=False)
        projects_root = PROJECTS_DIR.resolve(strict=False)
        protected = {home, projects_root, projects_root.parent}
        if resolved in protected:
            return None
        project_id = str(project.get("id") or project_dir.name)
        if self._images_dir_shared_with_other_project(project_id, resolved):
            return None
        return resolved

    def delete_project(
        self,
        project_id: str,
        *,
        delete_images: bool = False,
    ) -> dict[str, Any]:
        project_dir = self._project_dir(project_id)
        if not project_dir.is_dir():
            raise FileNotFoundError(f"Project not found: {project_id}")

        project: dict[str, Any] = {}
        project_file = project_dir / "project.json"
        if project_file.is_file():
            try:
                loaded = json.loads(project_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                loaded = None
            if isinstance(loaded, dict):
                project = loaded

        images_deleted = False
        if delete_images:
            external_images = self._external_images_dir(project, project_dir)
            if external_images is not None:
                self._rmtree_retry(external_images)
                images_deleted = True

        db_path = index_db_path(project_dir)
        if db_path.is_file():
            probe = DatasetIndex(db_path)
            probe.close(checkpoint=True)

        self._rmtree_retry(project_dir)
        return {
            "type": "project_deleted",
            "project_id": project_id,
            "images_deleted": images_deleted,
        }

    @staticmethod
    def _rmtree_retry(path: Path) -> None:
        last_error: OSError | None = None
        for attempt in range(5):
            try:
                shutil.rmtree(path)
                return
            except OSError as exc:
                last_error = exc
                if attempt < 4:
                    time.sleep(0.1 * (attempt + 1))
        raise OSError(
            "Could not delete project files (close the project in the editor and retry): "
            f"{last_error}"
        ) from last_error

    def update_cached_stats(
        self,
        project_id: str,
        *,
        image_count: int | None = None,
        has_labels: bool | None = None,
    ) -> None:
        try:
            project = self._read_project(project_id)
        except FileNotFoundError:
            return

        changed = False
        if image_count is not None and project.get("image_count") != image_count:
            project["image_count"] = image_count
            changed = True
        if has_labels is not None and project.get("has_labels") != has_labels:
            project["has_labels"] = has_labels
            changed = True
        if changed:
            self._write_project(project)

    @staticmethod
    def _dataset_index_stats(project_dir: Path) -> tuple[int | None, bool | None]:
        db_path = index_db_path(project_dir)
        if not db_path.is_file():
            return None, None
        index = DatasetIndex(db_path)
        try:
            total = index.total_count()
            if total <= 0:
                return None, None
            return total, index.labeled_count() > 0
        finally:
            index.close()

    @staticmethod
    def _annotations_has_labels(annotations_path: Path) -> bool:
        if not annotations_path.is_file():
            return False
        try:
            payload = json.loads(annotations_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        annotations = payload.get("annotations")
        return isinstance(annotations, list) and bool(annotations)

    def _public_view(self, project: dict[str, Any]) -> dict[str, Any]:
        project_id = str(project["id"])
        project_dir = self._project_dir(project_id)
        images_dir = self._resolve_images_dir(project)
        export_dir = self._resolve_export_dir(project, project_dir)
        has_images_dir = images_dir is not None and images_dir.is_dir()

        cover_file = project.get("cover_file")
        cover_path = None
        cover_revision = None
        if cover_file:
            candidate = safe_join_under_root(
                project_dir,
                validate_file_name(str(cover_file)),
            )
            if candidate.is_file():
                cover_path = str(candidate)
                cover_revision = int(candidate.stat().st_mtime * 1000)

        index_total, index_has_labels = self._dataset_index_stats(project_dir)

        image_count = project.get("image_count")
        if index_total is not None:
            resolved_image_count = index_total
        elif has_images_dir and isinstance(image_count, int) and image_count >= 0:
            resolved_image_count = image_count
        else:
            resolved_image_count = (
                len(list_images_for_dataset(images_dir)) if has_images_dir else 0
            )

        annotations_path = project_dir / "annotations.json"
        cached_has_labels = project.get("has_labels")
        if index_has_labels is not None:
            has_labels = index_has_labels
        elif isinstance(cached_has_labels, bool):
            has_labels = cached_has_labels
        else:
            has_labels = self._annotations_has_labels(annotations_path)

        return {
            "id": project_id,
            "name": str(project.get("name") or project_id),
            "images_dir": str(images_dir) if images_dir else "",
            "export_dir": str(export_dir),
            "annotations_dir": str(project_dir),
            "annotation_mode": str(
                project.get("annotation_mode")
                or annotation_mode_for_pipeline(
                    normalize_pipeline_mode(
                        project.get("pipeline_mode"),
                        annotation_mode=project.get("annotation_mode"),
                    )
                )
            ),
            "pipeline_mode": normalize_pipeline_mode(
                project.get("pipeline_mode"),
                annotation_mode=project.get("annotation_mode"),
            ),
            "cover_path": cover_path,
            "cover_revision": cover_revision,
            "image_count": resolved_image_count,
            "has_labels": has_labels,
            "has_images_dir": has_images_dir,
            "created_at": project.get("created_at"),
            "updated_at": project.get("updated_at"),
        }
