from __future__ import annotations

import shutil
from pathlib import Path

from backend.services.dataset_paths import DatasetPaths


def _same_file(left: Path, right: Path) -> bool:
    try:
        return left.resolve() == right.resolve()
    except OSError:
        return False


def purge_stray_annotations(paths: DatasetPaths) -> list[str]:
    """Remove annotations.json from user-facing folders when using project storage."""
    if not paths.project_id:
        return []

    master = paths.annotations_path
    removed: list[str] = []
    candidates: list[Path] = [paths.export_dir / "annotations.json"]
    if paths.images_dir is not None:
        candidates.append(paths.images_dir / "annotations.json")

    for candidate in candidates:
        if not candidate.is_file():
            continue
        if _same_file(candidate, master):
            continue
        try:
            candidate.unlink()
            removed.append(str(candidate))
        except OSError:
            continue
    return removed


def migrate_stray_annotations(paths: DatasetPaths) -> bool:
    """Move a legacy annotations.json from export/images folders into project storage."""
    if not paths.project_id:
        return False

    master = paths.annotations_path
    master.parent.mkdir(parents=True, exist_ok=True)

    if master.is_file():
        purge_stray_annotations(paths)
        return False

    for folder in (paths.export_dir, paths.images_dir):
        if folder is None:
            continue
        candidate = folder / "annotations.json"
        if not candidate.is_file():
            continue
        if _same_file(candidate, master):
            continue
        shutil.copy2(candidate, master)
        candidate.unlink()
        purge_stray_annotations(paths)
        return True

    purge_stray_annotations(paths)
    return False
