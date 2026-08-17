from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DatasetPaths:
    images_dir: Path | None
    annotations_path: Path
    export_dir: Path
    project_id: str | None = None

    def to_payload(self) -> dict[str, str]:
        payload = {
            "annotations_dir": str(self.annotations_path.parent),
            "export_dir": str(self.export_dir),
            "output_dir": str(self.export_dir),
        }
        if self.images_dir is not None:
            payload["images_dir"] = str(self.images_dir)
        if self.project_id:
            payload["project_id"] = self.project_id
        return payload


def resolve_dataset_paths(payload: dict[str, Any]) -> DatasetPaths:
    project_id = payload.get("project_id")
    if project_id:
        from backend.services.project_service import ProjectService

        return ProjectService().dataset_paths(str(project_id))

    # Legacy folder mode intentionally accepts arbitrary user-selected paths.
    # Canonicalizing them removes ambiguous ``.``/``..`` components while
    # preserving that unrestricted behavior.
    output_dir = Path(
        str(payload.get("output_dir") or payload.get("export_dir") or ".")
    ).resolve(strict=False)
    images_dir = (
        Path(str(payload["images_dir"])).resolve(strict=False)
        if payload.get("images_dir")
        else output_dir
    )
    export_dir = (
        Path(str(payload["export_dir"])).resolve(strict=False)
        if payload.get("export_dir")
        else output_dir
    )

    if payload.get("annotations_path"):
        annotations_path = Path(str(payload["annotations_path"])).resolve(strict=False)
    elif payload.get("annotations_dir"):
        annotations_path = (
            Path(str(payload["annotations_dir"])).resolve(strict=False)
            / "annotations.json"
        )
    else:
        annotations_path = output_dir / "annotations.json"

    return DatasetPaths(
        images_dir=images_dir,
        annotations_path=annotations_path,
        export_dir=export_dir,
        project_id=None,
    )
