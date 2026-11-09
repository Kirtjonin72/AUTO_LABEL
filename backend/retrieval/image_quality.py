from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

_JPEG_QUALITY = 95


def is_degenerate_retrieval_image(path: Path | str) -> bool:
    """
    Reject low-information images: solid colors, smooth gradients, and
    other non-photo junk that sometimes passes semantic scoring.
    """
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if bgr is None:
        return True

    height, width = bgr.shape[:2]
    if height < 32 or width < 32:
        return True

    sample = cv2.resize(bgr, (96, 96), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    gray_std = float(gray.std())
    rgb_std_mean = float(sample.std(axis=(0, 1)).mean())
    color_bins = len({tuple(pixel) for pixel in (sample // 32).reshape(-1, 3)})

    if lap_var < 30 and gray_std < 15:
        return True
    if color_bins <= 18 and rgb_std_mean < 35 and lap_var < 500:
        return True
    if color_bins <= 12 and rgb_std_mean < 60 and lap_var < 3000:
        return True
    return False


def normalize_to_jpeg(source: Path, dest: Path, *, image_format: str, min_side: int) -> bool:
    """
    Write ``source`` to ``dest`` as a real JPEG (orientation applied) when its
    shorter side is at least ``min_side``. JPEGs are moved unchanged.
    """
    try:
        with Image.open(source) as image:
            if min(image.size) < min_side:
                return False
            if image_format != "jpeg":
                _save_as_jpeg(image, dest)
        if image_format == "jpeg":
            source.replace(dest)
        else:
            source.unlink(missing_ok=True)
        return True
    except Exception as exc:
        logger.debug("Could not normalize %s: %s", source.name, exc)
        return False


def _save_as_jpeg(image: Image.Image, dest: Path) -> None:
    frame = ImageOps.exif_transpose(image)
    if frame.mode in {"RGBA", "LA", "P", "PA"}:
        frame = frame.convert("RGBA")
        background = Image.new("RGB", frame.size, (255, 255, 255))
        background.paste(frame, mask=frame.getchannel("A"))
        frame = background
    frame.convert("RGB").save(dest, "JPEG", quality=_JPEG_QUALITY)


def difference_hash(path: Path | str) -> int | None:
    """64-bit dHash; near-identical pictures differ in only a few bits."""
    gray = cv2.imread(str(path), cv2.IMREAD_REDUCED_GRAYSCALE_4)
    if gray is None:
        gray = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return None
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return int("".join("1" if bit else "0" for bit in bits), 2)


def is_near_duplicate(image_hash: int, known: list[int], max_distance: int) -> bool:
    return any((image_hash ^ other).bit_count() <= max_distance for other in known)
