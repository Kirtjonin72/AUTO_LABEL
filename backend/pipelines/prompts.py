from __future__ import annotations

import re

from backend.services.types import PipelineRequest


def normalize_class_name(name: str) -> str:
    """Case-insensitive key for matching prompt tokens to category names."""
    return name.strip().lower()


def split_prompt_classes(text: str) -> list[str]:
    parts = re.split(r"[,;]+", text)
    return [part.strip() for part in parts if part.strip()]


def prompts_for_request(request: PipelineRequest) -> list[str]:
    parts = split_prompt_classes(request.prompt)
    if parts:
        return parts
    stripped = request.prompt.strip()
    if stripped:
        return [stripped]
    if request.classes:
        return [str(category["name"]) for category in request.classes]
    return []

