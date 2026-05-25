from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from backend.services.types import PipelineRequest


def save_pipeline_image(
    request: PipelineRequest,
    file_name: str,
    source_path: Path | None,
    bgr: np.ndarray,
) -> str | None:
    if request.in_place:
        if source_path is not None:
            return str(source_path)
        return None

    out_image = Path(request.output_dir) / "images" / file_name
    out_image.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_image), bgr)
    return str(out_image)
