from __future__ import annotations


def denormalize_flat_coords(coords: list[float], width: int, height: int) -> list[float]:
    if len(coords) < 2:
        return []
    out: list[float] = []
    for index, value in enumerate(coords):
        scale = width if index % 2 == 0 else height
        out.append(round(float(value) * scale, 2))
    return out


def polygon_area(flat: list[float]) -> float:
    if len(flat) < 6:
        return 0.0
    xs = flat[0::2]
    ys = flat[1::2]
    total = 0.0
    count = len(xs)
    for index in range(count):
        next_index = (index + 1) % count
        total += xs[index] * ys[next_index] - xs[next_index] * ys[index]
    return abs(total) / 2.0


def bbox_xywh_from_flat(flat: list[float]) -> list[float]:
    if len(flat) < 4:
        return [0.0, 0.0, 0.0, 0.0]
    xs = flat[0::2]
    ys = flat[1::2]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    return [x0, y0, max(0.0, x1 - x0), max(0.0, y1 - y0)]


def bbox_xyxy_norm_from_xywh_pixels(
    bbox: list[float],
    width: int,
    height: int,
) -> list[float]:
    x, y, bw, bh = bbox
    return [
        round(x / max(width, 1), 6),
        round(y / max(height, 1), 6),
        round((x + bw) / max(width, 1), 6),
        round((y + bh) / max(height, 1), 6),
    ]


def bbox_xywh_pixels_from_xyxy_norm(
    bbox_norm: list[float],
    width: int,
    height: int,
) -> list[float]:
    if len(bbox_norm) < 4:
        return [0.0, 0.0, 0.0, 0.0]
    x1 = float(bbox_norm[0]) * width
    y1 = float(bbox_norm[1]) * height
    x2 = float(bbox_norm[2]) * width
    y2 = float(bbox_norm[3]) * height
    return [x1, y1, max(0.0, x2 - x1), max(0.0, y2 - y1)]
