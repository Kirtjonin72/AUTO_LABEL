from __future__ import annotations

import re
from typing import Any

from backend.services.types import PipelineRequest


def split_prompt_classes(text: str) -> list[str]:
    parts = re.split(r"[,;]+", text)
    return [part.strip() for part in parts if part.strip()]


def prompts_for_request(request: PipelineRequest) -> list[str]:
    if request.classes:
        return [str(category["name"]) for category in request.classes]
    parts = split_prompt_classes(request.prompt)
    if parts:
        return parts
    if request.prompt.strip():
        return [request.prompt.strip()]
    return []


def resolve_panoptic_categories(
    request: PipelineRequest,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    things = split_prompt_classes(request.things_prompt)
    stuff = split_prompt_classes(request.stuff_prompt)

    if not things and not stuff and request.prompt.strip():
        things = split_prompt_classes(request.prompt)

    if not things and not stuff:
        raise ValueError(
            "Panoptic segmentation requires things_prompt and stuff_prompt "
            "(comma-separated class names)"
        )

    all_categories: list[dict[str, Any]] = []
    things_categories: list[dict[str, Any]] = []
    stuff_categories: list[dict[str, Any]] = []
    category_id = 1

    for name in things:
        category = {"id": category_id, "name": name}
        all_categories.append(category)
        things_categories.append(category)
        category_id += 1

    for name in stuff:
        category = {"id": category_id, "name": name}
        all_categories.append(category)
        stuff_categories.append(category)
        category_id += 1

    return all_categories, things_categories, stuff_categories
