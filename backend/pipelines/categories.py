from __future__ import annotations

import copy
from typing import Any

from backend.pipelines.prompts import normalize_class_name, prompts_for_request, split_prompt_classes
from backend.services.category_colors import ensure_category_color
from backend.services.panoptic_categories import register_category_kind, sync_panoptic_metadata
from backend.services.types import PipelineRequest


def find_category_by_name(
    categories: list[dict[str, Any]],
    name: str,
) -> dict[str, Any] | None:
    normalized = normalize_class_name(name)
    if not normalized:
        return None
    for category in categories:
        if normalize_class_name(str(category.get("name") or "")) == normalized:
            return category
    return None


def find_category_id(categories: list[dict[str, Any]], label: str) -> int | None:
    found = find_category_by_name(categories, label)
    if found is not None:
        return int(found["id"])
    normalized = normalize_class_name(label)
    if not normalized:
        return None
    for category in categories:
        name = normalize_class_name(str(category.get("name") or ""))
        if normalized in name:
            return int(category["id"])
    return None


def category_id_for_label(categories: list[dict[str, Any]], label: str) -> int:
    category_id = find_category_id(categories, label)
    if category_id is not None:
        return category_id
    return int(categories[0]["id"])


def _next_category_id(categories: list[dict[str, Any]]) -> int:
    ids = [int(category["id"]) for category in categories]
    return (max(ids) if ids else 0) + 1


def _copy_categories(categories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [copy.deepcopy(category) for category in categories]


def _ensure_prompt_category(
    categories: list[dict[str, Any]],
    name: str,
    *,
    is_thing: bool | None = None,
) -> dict[str, Any]:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Category name cannot be empty")

    existing = find_category_by_name(categories, cleaned)
    if existing is not None:
        if is_thing is not None:
            existing["isthing"] = 1 if is_thing else 0
        ensure_category_color(existing, categories)
        return existing

    normalized = normalize_class_name(cleaned)
    category: dict[str, Any] = {
        "id": _next_category_id(categories),
        "name": normalized,
    }
    if is_thing is not None:
        category["isthing"] = 1 if is_thing else 0
    ensure_category_color(category, categories)
    categories.append(category)
    return category


def merge_prompt_categories(
    existing: list[dict[str, Any]],
    prompt_names: list[str],
) -> list[dict[str, Any]]:
    """Keep all existing classes; add any prompt names that are not already present."""
    merged = _copy_categories(existing)
    for name in prompt_names:
        cleaned = name.strip()
        if not cleaned:
            continue
        _ensure_prompt_category(merged, cleaned)
    for category in merged:
        ensure_category_color(category, merged)
    return merged


def _panoptic_prompt_groups(request: PipelineRequest) -> tuple[list[str], list[str]]:
    things = split_prompt_classes(request.things_prompt)
    stuff = split_prompt_classes(request.stuff_prompt)
    if not things and not stuff and request.prompt.strip():
        things = split_prompt_classes(request.prompt)
    return things, stuff


def prepare_panoptic_categories(
    request: PipelineRequest,
    existing: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    things_names, stuff_names = _panoptic_prompt_groups(request)
    if not things_names and not stuff_names:
        raise ValueError(
            "Panoptic segmentation requires things_prompt and stuff_prompt "
            "(comma-separated class names)"
        )

    merged = _copy_categories(existing)
    things_categories = [
        _ensure_prompt_category(merged, name, is_thing=True) for name in things_names
    ]
    stuff_categories = [
        _ensure_prompt_category(merged, name, is_thing=False) for name in stuff_names
    ]

    builder_data: dict[str, Any] = {"categories": merged, "info": {}}
    for category in things_categories:
        register_category_kind(builder_data, int(category["id"]), is_thing=True)
    for category in stuff_categories:
        register_category_kind(builder_data, int(category["id"]), is_thing=False)
    sync_panoptic_metadata(builder_data)

    for category in merged:
        ensure_category_color(category, merged)

    return merged, things_categories, stuff_categories


def prepare_pipeline_categories(
    request: PipelineRequest,
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if request.pipeline_mode == "panoptic":
        categories, _, _ = prepare_panoptic_categories(request, existing)
        return categories
    prompt_names = prompts_for_request(request)
    if not prompt_names:
        raise ValueError("Provide at least one class or a prompt")
    return merge_prompt_categories(existing, prompt_names)


def panoptic_info_for_request(
    request: PipelineRequest,
    categories: list[dict[str, Any]],
) -> dict[str, Any]:
    things_names, stuff_names = _panoptic_prompt_groups(request)
    things_ids = [
        int(find_category_by_name(categories, name)["id"])  # type: ignore[index]
        for name in things_names
    ]
    stuff_ids = [
        int(find_category_by_name(categories, name)["id"])  # type: ignore[index]
        for name in stuff_names
    ]
    return {
        "things_category_ids": things_ids,
        "stuff_category_ids": stuff_ids,
    }


def resolve_panoptic_categories_for_request(
    request: PipelineRequest,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if not request.classes:
        return prepare_panoptic_categories(request, [])

    categories = [copy.deepcopy(category) for category in request.classes]
    things_names, stuff_names = _panoptic_prompt_groups(request)
    things_categories = [
        find_category_by_name(categories, name) or {"id": 0, "name": name}
        for name in things_names
    ]
    stuff_categories = [
        find_category_by_name(categories, name) or {"id": 0, "name": name}
        for name in stuff_names
    ]
    return categories, things_categories, stuff_categories
