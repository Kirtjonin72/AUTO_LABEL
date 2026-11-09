from __future__ import annotations

import logging
import threading
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

from backend.config import (
    RETRIEVAL_CLIP_BATCH_SIZE,
    RETRIEVAL_CLIP_DEVICE,
    RETRIEVAL_CLIP_ENABLE,
    RETRIEVAL_CLIP_IMAGE_SIZE,
    RETRIEVAL_CLIP_MODEL,
    RETRIEVAL_CLIP_THRESHOLD,
)
from backend.ai.model_catalog import (
    CLIP_MODEL_ID,
    assert_model_installed,
    resolve_hf_snapshot,
)
from backend.ai.model_errors import ModelNotInstalledError

logger = logging.getLogger(__name__)

_CLIP_NEGATIVE_VARIANTS = (
    "solid color background",
    "abstract texture",
    "plain wallpaper",
    "color gradient",
    "color swatch",
    "a drawing",
    "a cartoon illustration",
    "a logo",
    "a screenshot of a website",
    "a page of text",
    "a map",
    "a diagram",
)

_CLIP_NEGATIVE_MARGIN = 0.04


def _clip_text_variants(prompt: str) -> list[str]:
    cleaned = " ".join(prompt.strip().split())
    if not cleaned:
        return []
    normalized = cleaned.lower()
    variants = [
        normalized,
        f"a photo of {normalized}",
        f"a picture of {normalized}",
    ]
    seen: set[str] = set()
    unique: list[str] = []
    for item in variants:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _clip_negative_variants(prompt: str) -> list[str]:
    """Negatives that do not describe what the user asked for (e.g. "map")."""
    prompt_words = set(prompt.lower().split())
    return [
        negative
        for negative in _CLIP_NEGATIVE_VARIANTS
        if not prompt_words & set(negative.split()) - {"a", "of"}
    ]


def _normalized_embedding(output) -> torch.Tensor:
    # transformers >= 5 returns a model output whose pooler_output holds the
    # projected embedding; 4.x returned the tensor directly.
    features = output if isinstance(output, torch.Tensor) else output.pooler_output
    return features / features.norm(dim=-1, keepdim=True)


def _resolve_clip_device(requested: str) -> str:
    device = requested.strip().lower()
    if device == "cuda" and torch.cuda.is_available():
        return "cuda"
    if device == "cuda":
        logger.warning("CLIP requested CUDA but GPU is unavailable; using CPU")
    return "cpu"


class ClipScorer:
    """CLIP semantic scorer with batched GPU inference for retrieval ranking."""

    def __init__(
        self,
        *,
        model_id: str = RETRIEVAL_CLIP_MODEL,
        device: str | None = None,
        threshold: float = RETRIEVAL_CLIP_THRESHOLD,
        image_size: int = RETRIEVAL_CLIP_IMAGE_SIZE,
        batch_size: int = RETRIEVAL_CLIP_BATCH_SIZE,
    ) -> None:
        self._model_id = model_id
        self._device = _resolve_clip_device(device or RETRIEVAL_CLIP_DEVICE)
        self._threshold = threshold
        self._image_size = max(64, image_size)
        self._batch_size = max(1, batch_size)
        self._model = None
        self._processor = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._text_cache: dict[str, torch.Tensor] = {}
        self._filtered = 0
        self._scored = 0

    @classmethod
    def create_if_enabled(cls) -> ClipScorer | None:
        if not RETRIEVAL_CLIP_ENABLE:
            return None
        try:
            from transformers import CLIPModel  # noqa: F401
        except ImportError:
            logger.warning("CLIP retrieval disabled: transformers is not installed")
            return None
        return cls()

    @property
    def device(self) -> str:
        return self._device

    @property
    def threshold(self) -> float:
        return self._threshold

    @property
    def batch_size(self) -> int:
        return self._batch_size

    def stats(self) -> tuple[int, int]:
        return self._scored, self._filtered

    def ensure_loaded(self) -> None:
        self._ensure_loaded()

    def unload(self) -> None:
        with self._load_lock:
            self._model = None
            self._processor = None
            self._text_cache.clear()
        if self._device == "cuda" and torch.cuda.is_available():
            torch.cuda.empty_cache()

    def score_batch(
        self,
        image_paths: list[Path | str],
        prompt: str,
    ) -> list[tuple[Path, float]]:
        texts = _clip_text_variants(prompt)
        if not texts:
            return []

        valid_paths: list[Path] = []
        images: list[Image.Image] = []
        for raw_path in image_paths:
            path = Path(raw_path)
            if not path.is_file():
                continue
            try:
                images.append(self._load_image(path))
                valid_paths.append(path)
            except Exception as exc:
                logger.debug("Skipping unreadable image %s: %s", path.name, exc)

        if not valid_paths:
            return []

        try:
            self._ensure_loaded()
            results: list[tuple[Path, float]] = []
            negative_texts = _clip_negative_variants(prompt)
            with self._infer_lock:
                text_features = self._text_features(texts)
                negative_features = (
                    self._text_features(negative_texts) if negative_texts else None
                )
                for start in range(0, len(images), self._batch_size):
                    batch_paths = valid_paths[start : start + self._batch_size]
                    batch_images = images[start : start + self._batch_size]
                    image_features = self._image_features_batch(batch_images)
                    similarity = image_features @ text_features.T
                    max_scores = similarity.max(dim=1).values
                    if negative_features is not None:
                        negative_similarity = image_features @ negative_features.T
                        max_negative = negative_similarity.max(dim=1).values
                    else:
                        max_negative = None
                    for index, path in enumerate(batch_paths):
                        value = float(max_scores[index].item())
                        if max_negative is not None:
                            negative_value = float(max_negative[index].item())
                            if negative_value >= value - _CLIP_NEGATIVE_MARGIN:
                                self._filtered += 1
                                logger.debug(
                                    "CLIP rejected %s (pos=%.3f neg=%.3f)",
                                    path.name,
                                    value,
                                    negative_value,
                                )
                                continue
                        results.append((path, value))
                        self._scored += 1
            return results
        except ModelNotInstalledError:
            raise
        except Exception as exc:
            logger.exception("CLIP batch scoring failed")
            raise RuntimeError(f"CLIP filter failed: {exc}") from exc

    def _ensure_loaded(self) -> None:
        if self._model is not None and self._processor is not None:
            return
        with self._load_lock:
            if self._model is not None and self._processor is not None:
                return
            assert_model_installed(CLIP_MODEL_ID)
            snapshot_dir = resolve_hf_snapshot(self._model_id)
            if snapshot_dir is None:
                raise RuntimeError(
                    f"Installed CLIP snapshot is incomplete: {self._model_id}"
                )
            from transformers import CLIPModel, CLIPProcessor

            logger.info(
                "Loading CLIP retrieval model from %s on %s (batch=%s)",
                snapshot_dir,
                self._device,
                self._batch_size,
            )
            self._processor = CLIPProcessor.from_pretrained(
                str(snapshot_dir),
                local_files_only=True,
            )
            self._model = CLIPModel.from_pretrained(
                str(snapshot_dir),
                local_files_only=True,
            )
            self._model.to(self._device)
            if self._device == "cuda":
                self._model = self._model.half()
            self._model.eval()

    def _text_features(self, texts: list[str]) -> torch.Tensor:
        cache_key = "\n".join(texts)
        cached = self._text_cache.get(cache_key)
        if cached is not None:
            return cached

        assert self._model is not None and self._processor is not None
        inputs = self._processor(
            text=texts,
            return_tensors="pt",
            padding=True,
            truncation=True,
        )
        inputs = {key: value.to(self._device) for key, value in inputs.items()}
        with torch.inference_mode():
            features = _normalized_embedding(self._model.get_text_features(**inputs))
        self._text_cache[cache_key] = features
        return features

    def _image_features_batch(self, images: list[Image.Image]) -> torch.Tensor:
        assert self._model is not None and self._processor is not None
        inputs = self._processor(images=images, return_tensors="pt")
        inputs = {key: value.to(self._device) for key, value in inputs.items()}
        with torch.inference_mode():
            features = _normalized_embedding(self._model.get_image_features(**inputs))
        return features

    def _load_image(self, path: Path) -> Image.Image:
        bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError(f"Could not decode image: {path}")
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        height, width = rgb.shape[:2]
        if width <= 0 or height <= 0:
            raise ValueError(f"Invalid image dimensions: {path}")

        size = self._image_size
        scale = size / max(width, height)
        new_width = max(1, int(round(width * scale)))
        new_height = max(1, int(round(height * scale)))
        resized = cv2.resize(rgb, (new_width, new_height), interpolation=cv2.INTER_AREA)

        canvas = np.zeros((size, size, 3), dtype=np.uint8)
        offset_x = (size - new_width) // 2
        offset_y = (size - new_height) // 2
        canvas[offset_y : offset_y + new_height, offset_x : offset_x + new_width] = resized
        return Image.fromarray(canvas)
