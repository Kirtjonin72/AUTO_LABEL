from __future__ import annotations

from backend.pipelines.prompts import normalize_class_name

_HUMAN_HINTS = (
    "person",
    "people",
    "human",
    "pedestrian",
    "man",
    "woman",
    "child",
    "driver",
    "rider",
)

_VEHICLE_HINTS = (
    "car",
    "truck",
    "bus",
    "van",
    "vehicle",
    "motorcycle",
    "motorbike",
    "automobile",
    "bike",
    "bicycle",
)

_SKY_HINTS = (
    "sky",
    "clouds",
    "cloud",
)


def is_sky_class(name: str) -> bool:
    normalized = normalize_class_name(name)
    if not normalized:
        return False
    return any(hint in normalized for hint in _SKY_HINTS)


def sky_query_aliases(class_name: str) -> list[str]:
    normalized = normalize_class_name(class_name)
    if not is_sky_class(class_name):
        return []
    aliases = ["blue sky", "sky above horizon", "open sky"]
    return [alias for alias in aliases if alias != normalized]


def ordered_stuff_categories(categories: list[dict]) -> list[dict]:
    """Paint sky before ground stuff so road/grass can overwrite at the horizon."""
    sky: list[dict] = []
    ground: list[dict] = []
    for category in categories:
        if is_sky_class(str(category.get("name") or "")):
            sky.append(category)
        else:
            ground.append(category)
    return sky + ground


def is_human_class(name: str) -> bool:
    normalized = normalize_class_name(name)
    if not normalized:
        return False
    return any(hint in normalized for hint in _HUMAN_HINTS)


def is_vehicle_class(name: str) -> bool:
    normalized = normalize_class_name(name)
    if not normalized:
        return False
    return any(hint in normalized for hint in _VEHICLE_HINTS)


def max_box_area_ratio(class_name: str, *, default: float = 0.95) -> float:
    if is_human_class(class_name):
        return 0.22
    return default


def vehicle_query_aliases(class_name: str) -> list[str]:
    """Extra Florence queries so vehicles are found before people are run."""
    normalized = normalize_class_name(class_name)
    aliases: list[str] = []
    if not is_vehicle_class(class_name):
        return aliases
    for candidate in ("vehicle", "automobile", "sports car"):
        if candidate != normalized:
            aliases.append(candidate)
    if normalized == "car":
        aliases.append("motor vehicle")
    return aliases


def primary_vehicle_category(categories: list[dict]) -> dict | None:
    if not categories:
        return None
    for category in categories:
        if normalize_class_name(str(category.get("name") or "")) == "car":
            return category
    return categories[0]


def looks_like_vehicle_bbox(
    bbox_xyxy: tuple[float, float, float, float],
    image_w: int,
    image_h: int,
) -> bool:
    """Heuristic: large / wide boxes are unlikely to be a single person."""
    x1, y1, x2, y2 = bbox_xyxy
    width = max(0.0, x2 - x1)
    height = max(0.0, y2 - y1)
    if width <= 0 or height <= 0:
        return False

    area_ratio = (width * height) / max(1, image_w * image_h)
    if area_ratio < 0.045:
        return False

    aspect = max(width / height, height / width)
    if area_ratio >= 0.06 and aspect >= 1.08:
        return True
    if area_ratio >= 0.075:
        return True
    return False


def ordered_thing_categories(
    categories: list[dict],
) -> tuple[list[dict], list[dict], list[dict]]:
    vehicles: list[dict] = []
    humans: list[dict] = []
    other: list[dict] = []
    for category in categories:
        name = str(category.get("name") or "")
        if is_vehicle_class(name):
            vehicles.append(category)
        elif is_human_class(name):
            humans.append(category)
        else:
            other.append(category)
    return vehicles, other, humans

