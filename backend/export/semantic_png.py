from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.export.raster import build_category_train_index, build_semantic_class_map

# BGR preview colors: index 0 = background, 1..N = classes.
PREVIEW_COLORS: list[tuple[int, int, int]] = [
    (0, 0, 0),
    (255, 255, 0),   # cyan-ish in BGR for class 1
    (0, 0, 255),
    (0, 255, 0),
    (255, 0, 255),
    (0, 165, 255),
    (203, 192, 255),
    (0, 255, 255),
]


def _semantic_preview(class_map: np.ndarray) -> np.ndarray:
    preview = np.zeros((class_map.shape[0], class_map.shape[1], 3), dtype=np.uint8)
    max_index = int(class_map.max(initial=0))
    for train_index in range(max_index + 1):
        color = PREVIEW_COLORS[train_index % len(PREVIEW_COLORS)]
        preview[class_map == train_index] = color
    return preview


def export_coco_to_semantic_png(
    coco: dict[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    categories = sorted(coco.get("categories") or [], key=lambda c: int(c["id"]))
    id_to_train = build_category_train_index(categories)

    files_written = 0
    preview_written = 0
    labeled_pixels = 0
    for image in coco.get("images") or []:
        image_id = int(image["id"])
        file_name = str(image.get("file_name", ""))
        if not file_name:
            continue
        width = int(image["width"])
        height = int(image["height"])
        if width <= 0 or height <= 0:
            continue

        class_map = build_semantic_class_map(coco, image_id, height, width)
        labeled_pixels += int(np.count_nonzero(class_map))
        stem = Path(file_name).stem

        ids_path = output_dir / f"{stem}.png"
        if class_map.max(initial=0) <= 255:
            cv2.imwrite(str(ids_path), class_map.astype(np.uint8))
        else:
            cv2.imwrite(str(ids_path), class_map.astype(np.uint16))
        files_written += 1

        preview_path = output_dir / f"{stem}_preview.png"
        cv2.imwrite(str(preview_path), _semantic_preview(class_map))
        preview_written += 1

    palette_path = output_dir / "class_index.txt"
    lines = [
        "# train_index  category_id  class_name",
        "0  0  __background__",
    ]
    for category in categories:
        category_id = int(category["id"])
        train_index = id_to_train.get(category_id, category_id)
        name = str(category.get("name", category_id))
        lines.append(f"{train_index}  {category_id}  {name}")
    lines.append("")
    lines.append("# Open *_preview.png to inspect masks visually.")
    lines.append("# *.png (without _preview) stores train indices for ML (0=background).")
    palette_path.write_text("\n".join(lines), encoding="utf-8")

    return {
        "dir": str(output_dir),
        "files_written": files_written,
        "preview_files_written": preview_written,
        "labeled_pixels": labeled_pixels,
        "class_index": str(palette_path),
    }
