"""Draw YOLO label files on their images so the export can be checked by eye.

Looks for images under ``<dataset>/images`` and labels under
``<dataset>/labels/yolo_txt``. A line with five numbers is a box
(class cx cy width height). A longer line is a polygon
(class x1 y1 x2 y2 ...). Values are 0..1.

Writes ``<dataset>/preview/<same name>.jpg`` and prints how many objects
each image has.

Example:
  backend\\.venv\\Scripts\\python.exe scripts\\preview_labels.py "C:\\path\\to\\dataset"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
_SKIP_LABELS = {"class_index.txt", "classes_yolo.txt", "classes.txt"}
_COLORS = (
    (40, 180, 60),
    (40, 90, 220),
    (0, 180, 220),
    (180, 60, 200),
    (0, 140, 255),
    (180, 180, 40),
)


def _dataset_dirs(root: Path) -> tuple[Path, Path]:
    images = root / "images"
    labels = root / "labels" / "yolo_txt"
    if not images.is_dir():
        images = root
    if not labels.is_dir():
        flat = root / "labels"
        labels = flat if flat.is_dir() else images
    return images, labels


def _parse_line(line: str) -> tuple[int, list[float]] | None:
    parts = line.split()
    if len(parts) < 5:
        return None
    try:
        class_id = int(float(parts[0]))
        values = [float(value) for value in parts[1:]]
    except ValueError:
        return None
    if len(values) == 4 or len(values) >= 6:
        return class_id, values
    return None


def _draw(image: np.ndarray, class_id: int, values: list[float]) -> None:
    height, width = image.shape[:2]
    color = _COLORS[class_id % len(_COLORS)]
    if len(values) == 4:
        cx, cy, bw, bh = values
        x1 = int(round((cx - bw / 2) * width))
        y1 = int(round((cy - bh / 2) * height))
        x2 = int(round((cx + bw / 2) * width))
        y2 = int(round((cy + bh / 2) * height))
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)
        return

    points = []
    for index in range(0, len(values) - 1, 2):
        points.append(
            [
                int(round(values[index] * width)),
                int(round(values[index + 1] * height)),
            ]
        )
    if len(points) < 3:
        return
    polygon = np.asarray(points, dtype=np.int32)
    overlay = image.copy()
    cv2.fillPoly(overlay, [polygon], color)
    cv2.addWeighted(overlay, 0.35, image, 0.65, 0, image)
    cv2.polylines(image, [polygon], True, color, 2)


def preview(root: Path) -> int:
    images_dir, labels_dir = _dataset_dirs(root)
    if not images_dir.is_dir():
        print(f"No images folder at {images_dir}", file=sys.stderr)
        return 1

    out_dir = root / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for image_path in sorted(images_dir.iterdir()):
        if not image_path.is_file() or image_path.suffix.lower() not in _IMAGE_SUFFIXES:
            continue
        label_path = labels_dir / f"{image_path.stem}.txt"
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            print(f"Could not read {image_path.name}")
            continue
        count = 0
        if label_path.is_file() and label_path.name.lower() not in _SKIP_LABELS:
            for line in label_path.read_text(encoding="utf-8").splitlines():
                parsed = _parse_line(line.strip())
                if parsed is None:
                    continue
                _draw(image, parsed[0], parsed[1])
                count += 1
        dest = out_dir / f"{image_path.stem}.jpg"
        cv2.imwrite(str(dest), image)
        written += 1
        print(f"{image_path.name}: {count} labels")

    print(f"Wrote {written} images to {out_dir}")
    return 0 if written else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dataset",
        type=Path,
        help="Folder with images/ and labels/yolo_txt/",
    )
    args = parser.parse_args()
    return preview(args.dataset)


if __name__ == "__main__":
    raise SystemExit(main())
