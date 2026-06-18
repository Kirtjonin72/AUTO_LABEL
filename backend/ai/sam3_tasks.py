from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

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


@contextmanager
def _sam3_inference_context(device: str):
    """Keep SAM 3.1 matmul dtypes consistent on CUDA (avoids BFloat16 vs Float crashes)."""
    if device == "cuda" and torch.cuda.is_available():
        amp_dtype = (
            torch.bfloat16
            if torch.cuda.is_bf16_supported()
            else torch.float16
        )
        with torch.autocast(device_type="cuda", dtype=amp_dtype):
            yield
    else:
        yield


def _to_uint8_mask(mask: np.ndarray) -> np.ndarray:
    arr = np.squeeze(np.asarray(mask))
    if arr.ndim != 2:
        arr = arr.reshape(arr.shape[-2], arr.shape[-1])
    return (arr > 0).astype(np.uint8)


def _tensor_to_numpy(value: torch.Tensor | np.ndarray) -> np.ndarray:
    if isinstance(value, torch.Tensor):
        if value.dtype in (torch.bfloat16, torch.float16):
            value = value.float()
        return value.detach().cpu().numpy()
    return np.asarray(value)


def _require_mapping_state(state: Any, step: str) -> dict[str, Any]:
    if isinstance(state, dict):
        return state
    raise RuntimeError(
        f"SAM 3.1 {step} returned {type(state).__name__}, expected state dict"
    )


def prepare_image_state(
    handle: Sam3ModelHandle,
    image_rgb: np.ndarray,
) -> dict[str, Any]:
    processor = handle.processor
    assert processor is not None

    pil_image = Image.fromarray(image_rgb)
    with _sam3_inference_context(handle.device):
        state = processor.set_image(pil_image)
    return _require_mapping_state(state, "set_image")


def _segments_from_state(state: dict[str, Any], prompt: str) -> list[SegmentMask]:
    masks = state.get("masks")
    boxes = state.get("boxes")
    scores = state.get("scores")
    if masks is None or boxes is None or scores is None:
        return []

    masks_np = _tensor_to_numpy(masks)
    boxes_np = _tensor_to_numpy(boxes)
    scores_np = _tensor_to_numpy(scores)
    if masks_np.shape[0] == 0:
        return []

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


def segment_from_text_on_state(
    handle: Sam3ModelHandle,
    prompt: str,
    state: dict[str, Any],
) -> tuple[list[SegmentMask], dict[str, Any]]:
    prompt = prompt.strip()
    if not prompt:
        return [], state

    processor = handle.processor
    assert processor is not None

    processor.reset_all_prompts(state)
    with _sam3_inference_context(handle.device):
        next_state = processor.set_text_prompt(prompt=prompt, state=state)
    next_state = _require_mapping_state(next_state, "set_text_prompt")
    return _segments_from_state(next_state, prompt), next_state


def segment_from_text(
    handle: Sam3ModelHandle,
    image_rgb: np.ndarray,
    prompt: str,
) -> list[SegmentMask]:
    state = prepare_image_state(handle, image_rgb)
    segments, _ = segment_from_text_on_state(handle, prompt, state)
    return segments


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

    with _sam3_inference_context(handle.device), torch.inference_mode():
        masks, scores, _ = interactive.predict(
            point_coords=coords,
            point_labels=point_labels,
            multimask_output=len(points_xy) == 1,
        )

    scores_np = _tensor_to_numpy(scores)
    best_idx = int(np.argmax(scores_np))
    best = masks[best_idx] if masks.ndim == 3 else masks
    return _to_uint8_mask(_tensor_to_numpy(best))


def semantic_map_from_text_prompts(
    handle: Sam3ModelHandle,
    image_rgb: np.ndarray,
    prompts: list[str],
    category_ids: list[int],
) -> np.ndarray:
    height, width = image_rgb.shape[:2]
    semantic_map = np.zeros((height, width), dtype=np.int32)
    state = prepare_image_state(handle, image_rgb)
    for prompt, category_id in zip(prompts, category_ids):
        segments, state = segment_from_text_on_state(handle, prompt, state)
        for segment in segments:
            semantic_map[segment.mask > 0] = category_id
    return semantic_map
