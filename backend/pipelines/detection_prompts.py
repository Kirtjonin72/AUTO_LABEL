from __future__ import annotations

import re

_DESCRIPTOR_WORDS = frozenset(
    {
        "red",
        "blue",
        "green",
        "black",
        "white",
        "yellow",
        "orange",
        "brown",
        "grey",
        "gray",
        "pink",
        "purple",
        "silver",
        "dark",
        "light",
        "small",
        "large",
        "big",
        "tiny",
    }
)


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def detection_prompt_variants(prompt: str) -> list[str]:
    cleaned = " ".join(prompt.strip().split())
    if not cleaned:
        return []

    lowered = cleaned.lower()
    tokens = [token for token in lowered.split() if token]
    object_tokens = [token for token in tokens if token not in _DESCRIPTOR_WORDS]
    object_phrase = " ".join(object_tokens)

    variants = [cleaned, lowered]
    if object_phrase and object_phrase not in variants:
        variants.append(object_phrase)

    compact = _compact(lowered)
    object_compact = _compact(object_phrase)
    for alias, replacement in (
        ("sportscar", "sports car"),
        ("sportcar", "sports car"),
    ):
        if alias in compact:
            spaced = replacement
            if spaced not in variants:
                variants.append(spaced)

    if object_compact and object_compact != compact:
        variants.append(object_compact.replace("sportscar", "sports car"))

    seen: set[str] = set()
    unique: list[str] = []
    for item in variants:
        normalized = item.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique.append(normalized)
    return unique
