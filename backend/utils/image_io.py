from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"})


def list_sorted_images(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    files = [
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in _IMAGE_EXTENSIONS
    ]
    return sorted(files, key=lambda p: p.name.lower())


def list_images_for_dataset(folder: Path) -> list[Path]:
    """Images directly in ``folder``, or in its subfolders when the top is empty."""
    direct = list_sorted_images(folder)
    if direct or not folder.is_dir():
        return direct
    nested = [
        path
        for path in folder.rglob("*")
        if path.is_file() and path.suffix.lower() in _IMAGE_EXTENSIONS
    ]
    return sorted(nested, key=lambda path: path.relative_to(folder).as_posix().lower())


def dataset_image_name(folder: Path, path: Path) -> str:
    """Basename for a file in ``folder``, or a relative path when it is nested."""
    relative = path.resolve().relative_to(folder.resolve())
    if len(relative.parts) == 1:
        return relative.name
    return relative.as_posix()


def images_dir_stats(folder: Path) -> tuple[int, int]:
    """Return (image_count, max_mtime_ns) without sorting filenames."""
    if not folder.is_dir():
        return 0, 0
    count = 0
    max_mtime_ns = 0
    direct = True
    paths = list(folder.iterdir())
    if not any(path.is_file() and path.suffix.lower() in _IMAGE_EXTENSIONS for path in paths):
        paths = [
            path
            for path in folder.rglob("*")
            if path.is_file() and path.suffix.lower() in _IMAGE_EXTENSIONS
        ]
        direct = False
    for path in paths:
        if direct and (not path.is_file() or path.suffix.lower() not in _IMAGE_EXTENSIONS):
            continue
        count += 1
        max_mtime_ns = max(max_mtime_ns, int(path.stat().st_mtime_ns))
    return count, max_mtime_ns


def extract_video_frames(video_path: Path, frame_stride: int = 1) -> list[tuple[str, np.ndarray]]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open video: {video_path}")

    stride = max(1, frame_stride)
    frames: list[tuple[str, np.ndarray]] = []
    index = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if index % stride == 0:
            name = f"frame_{index:06d}.jpg"
            frames.append((name, frame))
        index += 1

    cap.release()
    return frames


def numbered_image_name(index: int) -> str:
    return f"{index:04d}.jpg"


def next_numbered_image_index(folder: Path) -> int:
    """Highest existing numbered index in folder (0 when empty)."""
    max_num = 0
    count = 0
    for path in list_sorted_images(folder):
        count += 1
        if path.stem.isdigit():
            max_num = max(max_num, int(path.stem))
    return max(max_num, count)


def with_numbered_names(
    items: list[tuple[str, Path | None, np.ndarray | None]],
) -> list[tuple[str, Path | None, np.ndarray | None]]:
    return [
        (numbered_image_name(index), path, bgr)
        for index, (_, path, bgr) in enumerate(items, start=1)
    ]


def collect_image_paths(
    *,
    image_paths: list[str] | None = None,
    folder_path: str | None = None,
    video_path: str | None = None,
    frame_stride: int = 1,
) -> list[tuple[str, Path | None, np.ndarray | None]]:
    """
    Returns tuples of (file_name, source_path, preloaded_bgr_or_none).
    Video frames are preloaded; file paths defer loading.
    """
    if video_path:
        loaded = extract_video_frames(Path(video_path), frame_stride)
        return [(name, None, bgr) for name, bgr in loaded]

    paths: list[Path] = []
    if folder_path:
        paths.extend(list_sorted_images(Path(folder_path)))
    if image_paths:
        paths.extend(Path(p) for p in image_paths)

    seen: set[str] = set()
    out: list[tuple[str, Path | None, np.ndarray | None]] = []
    for path in paths:
        key = str(path.resolve())
        if key in seen or not path.is_file():
            continue
        seen.add(key)
        out.append((path.name, path, None))
    return out


def read_image_size(path: Path) -> tuple[int, int] | None:
    """Read display-oriented width/height (EXIF orientation applied when possible)."""
    try:
        from PIL import Image, ImageOps

        with Image.open(path) as image:
            image = ImageOps.exif_transpose(image)
            width, height = image.size
        if width > 0 and height > 0:
            return int(width), int(height)
    except Exception:
        pass

    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if bgr is None:
        return None
    height, width = bgr.shape[:2]
    if width <= 0 or height <= 0:
        return None
    return int(width), int(height)


def load_bgr_image(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(f"Cannot read image: {path}")
    return image


def load_rgb_image(path: Path | None, bgr: np.ndarray | None = None) -> np.ndarray:
    if bgr is not None:
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    assert path is not None
    bgr_image = load_bgr_image(path)
    return cv2.cvtColor(bgr_image, cv2.COLOR_BGR2RGB)
