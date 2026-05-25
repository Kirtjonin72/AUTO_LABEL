from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch
from PIL import Image

from backend.ai.loaders.sam3 import Sam3ModelHandle


@dataclass(frozen=True)
class SegmentMask:
    mask: np.ndarray
    score: float
    bbox_xyxy: tuple[float, float, float, float]
    label: str | None = None


def _to_uint8_mask(mask: np.ndarray) -> np.ndarray:
    return (mask > 0).astype(np.uint8)


def segment_from_text(
    handle: Sam3ModelHandle,
    image_rgb: np.ndarray,
    prompt: str,
) -> list[SegmentMask]:
    prompt = prompt.strip()
    if not prompt:
        return []

    processor = handle.processor
    assert processor is not None

    pil_image = Image.fromarray(image_rgb)
    state = processor.set_image(pil_image)
    processor.reset_all_prompts(state)
    state = processor.set_text_prompt(prompt=prompt, state=state)

    masks = state.get("masks")
    boxes = state.get("boxes")
    scores = state.get("scores")
    if masks is None or boxes is None or scores is None:
        return []

    masks_np = masks.detach().cpu().numpy()
    boxes_np = boxes.detach().cpu().numpy()
    scores_np = scores.detach().cpu().numpy()

    segments: list[SegmentMask] = []
    for index in range(masks_np.shape[0]):
        mask = _to_uint8_mask(masks_np[index])
        x1, y1, x2, y2 = boxes_np[index]
        segments.append(
            SegmentMask(
                mask=mask,
                score=float(scores_np[index]),
                bbox_xyxy=(float(x1), float(y1), float(x2), float(y2)),
                label=prompt,
            )
        )
    return segments


def segment_from_boxes(
    handle: Sam3ModelHandle,
    image_rgb: np.ndarray,
    boxes_xyxy: list[tuple[float, float, float, float]],
) -> list[np.ndarray]:
    if not boxes_xyxy:
        return []

    interactive = handle.model.inst_interactive_predictor
    if interactive is None:
        raise RuntimeError("SAM 3.1 interactive predictor is not available")

    interactive.set_image(image_rgb)
    masks: list[np.ndarray] = []
    for box in boxes_xyxy:
        box_array = np.array(box, dtype=np.float32)
        with torch.inference_mode():
            pred_masks, _, _ = interactive.predict(
                box=box_array,
                multimask_output=False,
            )
        best = pred_masks[0] if pred_masks.ndim == 3 else pred_masks
        masks.append(_to_uint8_mask(best))
    return masks


def segment_from_points(
    handle: Sam3ModelHandle,
    image_rgb: np.ndarray,
    points_xy: list[tuple[float, float]],
    labels: list[int],
) -> np.ndarray:
    if not points_xy:
        raise ValueError("At least one point is required")

    interactive = handle.model.inst_interactive_predictor
    if interactive is None:
        raise RuntimeError("SAM 3.1 interactive predictor is not available")

    interactive.set_image(image_rgb)
    coords = np.array(points_xy, dtype=np.float32)
    point_labels = np.array(labels, dtype=np.int32)

    with torch.inference_mode():
        masks, scores, _ = interactive.predict(
            point_coords=coords,
            point_labels=point_labels,
            multimask_output=len(points_xy) == 1,
        )

    best_idx = int(np.argmax(scores))
    best = masks[best_idx] if masks.ndim == 3 else masks
    return _to_uint8_mask(best)


def semantic_map_from_text_prompts(
    handle: Sam3ModelHandle,
    image_rgb: np.ndarray,
    prompts: list[str],
    category_ids: list[int],
) -> np.ndarray:
    height, width = image_rgb.shape[:2]
    semantic_map = np.zeros((height, width), dtype=np.int32)
    for prompt, category_id in zip(prompts, category_ids):
        for segment in segment_from_text(handle, image_rgb, prompt):
            semantic_map[segment.mask > 0] = category_id
    return semantic_map
