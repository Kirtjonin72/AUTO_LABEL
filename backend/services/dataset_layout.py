"""Recognize an existing dataset folder when creating a project."""

from __future__ import annotations

import json
from pathlib import Path

from backend.utils.image_io import list_sorted_images

_LABEL_SKIP = {"class_index.txt", "classes_yolo.txt", "classes.txt"}


def infer_dataset_layout(folder: str | Path) -> tuple[Path, Path, str]:
    """Return ``(images_dir, export_dir, suggested_name)`` for an existing dataset.

    Accepts a dataset root whose photos and labels live in subfolders of any
    name. A single image folder is used directly. When photos are split across
    several folders, the root is returned so each photo keeps its relative path.
    """
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise FileNotFoundError(f"Dataset folder not found: {root}")
    root = root.resolve()

    recorded = _from_project_json(root)
    if recorded is not None:
        return recorded

    images_dir = _images_dir(root)
    if images_dir is None:
        raise FileNotFoundError(
            "No images found. Choose the dataset folder or its images folder."
        )
    export_dir = _export_dir(root, images_dir)
    return images_dir, export_dir, _suggested_name(root, images_dir)


def _from_project_json(root: Path) -> tuple[Path, Path, str] | None:
    path = root / "project.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    images_raw = str(payload.get("images_dir") or "").strip()
    export_raw = str(payload.get("export_dir") or "").strip()
    images_dir = Path(images_raw).expanduser() if images_raw else None
    if images_dir is None or not images_dir.is_dir() or not list_sorted_images(images_dir):
        images_dir = _images_dir(root)
    if images_dir is None:
        return None
    export_dir = Path(export_raw).expanduser() if export_raw else _export_dir(root, images_dir)
    if not export_dir.is_dir():
        export_dir = _export_dir(root, images_dir)
    name = str(payload.get("name") or "").strip() or _suggested_name(root, images_dir)
    return images_dir.resolve(), export_dir.resolve(), name


def _images_dir(root: Path) -> Path | None:
    holders = [
        (candidate.resolve(), len(list_sorted_images(candidate)))
        for candidate in _directories(root)
        if candidate.is_dir() and list_sorted_images(candidate)
    ]
    if not holders:
        return None
    if len(holders) == 1:
        return holders[0][0]
    return root.resolve()


def _directories(root: Path) -> list[Path]:
    directories = [root]
    for path in root.rglob("*"):
        if path.is_dir():
            directories.append(path)
    return directories


def _export_dir(root: Path, images_dir: Path) -> Path:
    candidates: list[Path] = []
    if images_dir.name.lower() == "images":
        candidates.append(images_dir.parent)
        candidates.append(images_dir.parent / "exports")
    candidates.extend([root, root / "exports", images_dir])
    seen: set[Path] = set()
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if _has_label_files(resolved):
            return resolved
    if images_dir.name.lower() == "images":
        return images_dir.parent.resolve()
    return images_dir.resolve()


def _has_label_files(folder: Path) -> bool:
    for labels in (folder / "labels" / "yolo_txt", folder / "labels"):
        if labels.is_dir() and any(
            _is_yolo_file(path) for path in labels.rglob("*") if path.is_file()
        ):
            return True
    for voc in (folder / "labels" / "xml", folder / "voc"):
        if voc.is_dir() and any(
            path.is_file() and path.suffix.lower() == ".xml" for path in voc.rglob("*")
        ):
            return True
    annotations = folder / "annotations.json"
    if not annotations.is_file():
        return False
    try:
        payload = json.loads(annotations.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(payload, dict) and bool(payload.get("annotations"))


def _is_yolo_file(path: Path) -> bool:
    return (
        path.is_file()
        and path.suffix.lower() == ".txt"
        and path.name.lower() not in _LABEL_SKIP
    )


def _suggested_name(root: Path, images_dir: Path) -> str:
    if root.name.lower() == "images":
        return root.parent.name or root.name
    if images_dir != root and root.name:
        return root.name
    return images_dir.parent.name if images_dir.name.lower() == "images" else images_dir.name
