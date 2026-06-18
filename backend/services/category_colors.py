from __future__ import annotations

import re
from typing import Any

# Keep in sync with frontend CategoryColors.presetHexValues.
DEFAULT_PALETTE: tuple[str, ...] = (
    "#00FFFF",
    "#FF4444",
    "#00FF00",
    "#FFA500",
    "#FF00FF",
    "#FFFF00",
    "#4488FF",
    "#AA66FF",
    "#FF88AA",
    "#34D399",
    "#FBBF24",
    "#818CF8",
    "#F472B6",
    "#2DD4BF",
    "#FB923C",
    "#A3E635",
    "#E879F9",
    "#38BDF8",
    "#F87171",
    "#4ADE80",
)

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def normalize_color_hex(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    match = _HEX_RE.match(text)
    if not match:
        raise ValueError(f"Invalid color hex: {raw!r} (expected #RRGGBB)")
    return f"#{match.group(1).upper()}"


def category_color_hex(category: dict[str, Any]) -> str | None:
    return normalize_color_hex(category.get("color")) if category.get("color") else None


def used_color_hexes(
    categories: list[dict[str, Any]],
    *,
    exclude_category_id: int | None = None,
) -> set[str]:
    used: set[str] = set()
    for category in categories:
        category_id = int(category["id"])
        if exclude_category_id is not None and category_id == exclude_category_id:
            continue
        normalized = category_color_hex(category)
        if normalized:
            used.add(normalized)
    return used


def default_color_for_category(
    categories: list[dict[str, Any]],
    *,
    category_id: int,
) -> str:
    used = used_color_hexes(categories, exclude_category_id=category_id)
    for candidate in DEFAULT_PALETTE:
        if candidate not in used:
            return candidate
    # Deterministic fallback when palette is exhausted.
    index = max(0, int(category_id) - 1)
    hue = (index * 137) % 360
    return _hsl_to_hex(hue / 360.0, 0.72, 0.58)


def _hsl_to_hex(h: float, s: float, lightness: float) -> str:
    import colorsys

    red, green, blue = colorsys.hls_to_rgb(h, lightness, s)
    return "#{:02X}{:02X}{:02X}".format(
        int(red * 255),
        int(green * 255),
        int(blue * 255),
    )


def ensure_category_color(
    category: dict[str, Any],
    categories: list[dict[str, Any]],
) -> str:
    existing = category_color_hex(category)
    if existing:
        return existing
    assigned = default_color_for_category(
        categories,
        category_id=int(category["id"]),
    )
    category["color"] = assigned
    return assigned


def assert_color_available(
    categories: list[dict[str, Any]],
    color_hex: str,
    *,
    category_id: int,
) -> None:
    normalized = normalize_color_hex(color_hex)
    if normalized is None:
        raise ValueError("Color is required")
    used = used_color_hexes(categories, exclude_category_id=category_id)
    if normalized in used:
        raise ValueError("That color is already used by another class")
