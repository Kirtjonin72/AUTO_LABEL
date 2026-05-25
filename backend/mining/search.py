from __future__ import annotations

from backend.retrieval.registry import available_source_names, missing_sources_message


def available_search_backends() -> list[str]:
    return available_source_names()


def missing_backends_message() -> str:
    return missing_sources_message()
