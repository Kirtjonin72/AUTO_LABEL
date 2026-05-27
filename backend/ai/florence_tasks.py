from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import torch
from PIL import Image

from backend.ai.loaders.florence import FlorenceModelHandle

TASK_PHRASE_GROUNDING = "<CAPTION_TO_PHRASE_GROUNDING>"
TASK_OPEN_VOCAB = "<OPEN_VOCABULARY_DETECTION>"
TASK_REGION_CATEGORY = "<REGION_TO_CATEGORY>"
TASK_DETAILED_CAPTION = "<DETAILED_CAPTION>"


@dataclass(frozen=True)
class Detection:
    label: str
    bbox_xyxy: tuple[float, float, float, float]
    score: float = 1.0


def _run_task(
    handle: FlorenceModelHandle,
    image: Image.Image,
    task_prompt: str,
    *,
    max_new_tokens: int = 1024,
) -> dict[str, Any]:
    assert handle.model is not None and handle.processor is not None

    inputs = handle.processor(
        text=task_prompt,
        images=image,
        return_tensors="pt",
    ).to(handle.device, handle.dtype)

    with torch.inference_mode():
        generated = handle.model.generate(
            input_ids=inputs["input_ids"],
            pixel_values=inputs["pixel_values"],
            max_new_tokens=max_new_tokens,
            num_beams=3,
            do_sample=False,
        )

    decoded = handle.processor.batch_decode(generated, skip_special_tokens=False)[0]
    task_key = task_prompt.split()[0]
    parsed = handle.processor.post_process_generation(
        decoded,
        task=task_key,
        image_size=(image.width, image.height),
    )
    return parsed.get(task_key, parsed)


def detailed_caption(
    handle: FlorenceModelHandle,
    image: Image.Image,
) -> str:
    result = _run_task(handle, image, TASK_DETAILED_CAPTION, max_new_tokens=256)
    if isinstance(result, dict):
        for key in (TASK_DETAILED_CAPTION, "caption", "description"):
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, list) and value:
                return str(value[0]).strip()
    if isinstance(result, str):
        return result.strip()
    return ""


def phrase_grounding(
    handle: FlorenceModelHandle,
    image: Image.Image,
    prompt: str,
) -> list[Detection]:
    task = f"{TASK_PHRASE_GROUNDING} {prompt.strip()}"
    result = _run_task(handle, image, task)
    bboxes = result.get("bboxes") or []
    labels = result.get("labels") or result.get("bboxes_labels") or []
    detections: list[Detection] = []
    for i, bbox in enumerate(bboxes):
        if len(bbox) < 4:
            continue
        label = str(labels[i]) if i < len(labels) else prompt
        detections.append(
            Detection(
                label=label,
                bbox_xyxy=(float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])),
            )
        )
    return detections


def open_vocabulary_detection(
    handle: FlorenceModelHandle,
    image: Image.Image,
    class_names: list[str],
) -> list[Detection]:
    vocab = ".".join(name.strip() for name in class_names if name.strip())
    task = f"{TASK_OPEN_VOCAB} {vocab}"
    result = _run_task(handle, image, task)
    bboxes = result.get("bboxes") or []
    labels = result.get("bboxes_labels") or result.get("labels") or []
    return [
        Detection(
            label=str(labels[i]) if i < len(labels) else class_names[0],
            bbox_xyxy=(float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])),
        )
        for i, bbox in enumerate(bboxes)
        if len(bbox) >= 4
    ]


def _loc_token(value: float, size: int) -> str:
    coord = int(max(0, min(999, round(value / max(size, 1) * 1000))))
    return f"<loc_{coord}>"


def region_to_category(
    handle: FlorenceModelHandle,
    image: Image.Image,
    bbox_xyxy: tuple[float, float, float, float],
) -> str:
    x1, y1, x2, y2 = bbox_xyxy
    loc = (
        f"{_loc_token(x1, image.width)}{_loc_token(y1, image.height)}"
        f"{_loc_token(x2, image.width)}{_loc_token(y2, image.height)}"
    )
    task = f"{TASK_REGION_CATEGORY}{loc}"
    result = _run_task(handle, image, task)
    labels = result.get("labels") or result.get("bboxes_labels") or []
    if labels:
        return str(labels[0])
    if isinstance(result, dict):
        for value in result.values():
            if isinstance(value, str) and value.strip():
                return value.strip()
    return "unknown"


def numpy_rgb_to_pil(image_rgb: np.ndarray) -> Image.Image:
    if image_rgb.dtype != np.uint8:
        image_rgb = np.clip(image_rgb, 0, 255).astype(np.uint8)
    return Image.fromarray(image_rgb)
