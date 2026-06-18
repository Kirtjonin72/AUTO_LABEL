from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.config import PROJECTS_DIR

PIPELINE_MODES = frozenset({"detection", "instance", "semantic", "panoptic"})


def normalize_pipeline_mode(
    pipeline_mode: str | None = None,
    *,
    annotation_mode: str | None = None,
) -> str:
    normalized = str(pipeline_mode or "").strip().lower()
    if normalized in PIPELINE_MODES:
        return normalized
    legacy = str(annotation_mode or "").strip().lower()
    if legacy == "segmentation":
        return "instance"
    return "detection"


def resolve_pipeline_mode(
    payload: dict[str, Any],
    *,
    project_id: str | None = None,
) -> str | None:
    raw = str(payload.get("pipeline_mode") or "").strip().lower()
    if raw:
        return normalize_pipeline_mode(raw)
    if not project_id:
        return None
    project_file = PROJECTS_DIR / project_id / "project.json"
    if not project_file.is_file():
        return None
    try:
        project = json.loads(project_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return normalize_pipeline_mode(
        project.get("pipeline_mode"),
        annotation_mode=project.get("annotation_mode"),
    )


def is_panoptic_context(payload: dict[str, Any], *, project_id: str | None = None) -> bool:
    return resolve_pipeline_mode(payload, project_id=project_id) == "panoptic"


def ensure_panoptic_info(builder_data: dict[str, Any]) -> dict[str, Any]:
    info = builder_data.setdefault("info", {})
    panoptic = info.setdefault(
        "panoptic",
        {
            "things_category_ids": [],
            "stuff_category_ids": [],
        },
    )
    panoptic.setdefault("things_category_ids", [])
    panoptic.setdefault("stuff_category_ids", [])
    return panoptic


def _thing_id_set(builder_data: dict[str, Any]) -> set[int]:
    panoptic = (builder_data.get("info") or {}).get("panoptic") or {}
    return {int(value) for value in panoptic.get("things_category_ids") or []}


def _stuff_id_set(builder_data: dict[str, Any]) -> set[int]:
    panoptic = (builder_data.get("info") or {}).get("panoptic") or {}
    return {int(value) for value in panoptic.get("stuff_category_ids") or []}


def category_is_thing(builder_data: dict[str, Any], category_id: int) -> bool:
    stuff_ids = _stuff_id_set(builder_data)
    if category_id in stuff_ids:
        return False
    thing_ids = _thing_id_set(builder_data)
    if category_id in thing_ids:
        return True
    for category in builder_data.get("categories") or []:
        if int(category["id"]) != category_id:
            continue
        isthing = category.get("isthing")
        if isthing is not None:
            return int(isthing) != 0
    return True


def sync_panoptic_metadata(builder_data: dict[str, Any]) -> None:
    panoptic = ensure_panoptic_info(builder_data)
    thing_ids = _thing_id_set(builder_data)
    stuff_ids = _stuff_id_set(builder_data)
    for category in builder_data.get("categories") or []:
        category_id = int(category["id"])
        if category_id in stuff_ids:
            category["isthing"] = 0
        elif category_id in thing_ids:
            category["isthing"] = 1
        elif "isthing" not in category:
            category["isthing"] = 1
            thing_ids.add(category_id)
    panoptic["things_category_ids"] = sorted(thing_ids)
    panoptic["stuff_category_ids"] = sorted(stuff_ids - thing_ids)


def register_category_kind(
    builder_data: dict[str, Any],
    category_id: int,
    *,
    is_thing: bool,
) -> None:
    panoptic = ensure_panoptic_info(builder_data)
    thing_ids = _thing_id_set(builder_data)
    stuff_ids = _stuff_id_set(builder_data)
    category_id = int(category_id)
    thing_ids.discard(category_id)
    stuff_ids.discard(category_id)
    if is_thing:
        thing_ids.add(category_id)
    else:
        stuff_ids.add(category_id)
    panoptic["things_category_ids"] = sorted(thing_ids)
    panoptic["stuff_category_ids"] = sorted(stuff_ids)
    sync_panoptic_metadata(builder_data)


def unregister_category(builder_data: dict[str, Any], category_id: int) -> None:
    panoptic = ensure_panoptic_info(builder_data)
    category_id = int(category_id)
    panoptic["things_category_ids"] = [
        int(value)
        for value in panoptic.get("things_category_ids") or []
        if int(value) != category_id
    ]
    panoptic["stuff_category_ids"] = [
        int(value)
        for value in panoptic.get("stuff_category_ids") or []
        if int(value) != category_id
    ]


def parse_category_kind(payload: dict[str, Any]) -> bool:
    raw = payload.get("category_kind")
    if raw is None:
        raw = payload.get("isthing")
    if isinstance(raw, bool):
        return raw
    normalized = str(raw or "thing").strip().lower()
    if normalized in {"stuff", "background", "0", "false"}:
        return False
    return True


def public_categories(builder_data: dict[str, Any]) -> list[dict[str, Any]]:
    sync_panoptic_metadata(builder_data)
    categories = list(builder_data.get("categories") or [])
    things = [
        category
        for category in categories
        if category_is_thing(builder_data, int(category["id"]))
    ]
    stuff = [
        category
        for category in categories
        if not category_is_thing(builder_data, int(category["id"]))
    ]
    return things + stuff


def initial_panoptic_annotations_info(
    *,
    export_formats: list[str],
    annotation_mode: str,
) -> dict[str, Any]:
    return {
        "export_formats": export_formats,
        "annotation_mode": annotation_mode,
        "panoptic": {
            "things_category_ids": [1],
            "stuff_category_ids": [],
        },
    }
