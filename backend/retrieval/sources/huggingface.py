from __future__ import annotations

import io
import logging
from pathlib import Path

from backend.config import HF_TOKEN
from backend.mining import imagenet as imagenet_module
from backend.mining.types import ImageCandidate
from backend.retrieval.base import BaseImageDataset

logger = logging.getLogger(__name__)


class ImageNetDataset(BaseImageDataset):
    """ImageNet-1k via local ILSVRC folders and/or Hugging Face streaming."""

    name = "imagenet"

    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir
        self._stream: imagenet_module.ImageNetCandidateStream | None = None
        self._seen: set[str] = set()

    def is_available(self) -> bool:
        return imagenet_module.is_available()

    def reset(self) -> None:
        self._stream = None
        self._seen.clear()

    def search_candidates(self, query: str, top_k: int) -> list[str]:
        if top_k <= 0:
            return []

        if self._stream is None:
            prefetch_key = str(self._cache_dir / "prefetch")
            self._stream = imagenet_module.ImageNetCandidateStream(
                query,
                self._seen,
                prefetch_key=prefetch_key,
            )

        batch = self._stream.fetch_batch(top_k)
        references: list[str] = []
        for candidate in batch:
            reference = self._materialize(candidate)
            if reference is not None:
                references.append(reference)
        return references

    def _materialize(self, candidate: ImageCandidate) -> str | None:
        if candidate.local_path is not None:
            return str(candidate.local_path)

        if candidate.image_bytes is None:
            return None

        self._cache_dir.mkdir(parents=True, exist_ok=True)
        dest = self._cache_dir / f"imagenet_{candidate.photo_id}.jpg"
        try:
            if len(candidate.image_bytes) < 1024:
                return None
            dest.write_bytes(candidate.image_bytes)
            return str(dest)
        except OSError as exc:
            logger.debug("Could not stage ImageNet candidate %s: %s", candidate.photo_id, exc)
            return None


class HuggingFaceDataset(BaseImageDataset):
    """
    Label-filtered Hugging Face datasets (e.g. cifar100, food101).

    Matches dataset labels against query tokens and stages images locally.
    """

    def __init__(
        self,
        dataset_id: str,
        cache_dir: Path,
        *,
        split: str = "train",
        token: str | None = None,
    ) -> None:
        self._dataset_id = dataset_id
        self._cache_dir = cache_dir
        self._split = split
        self._token = token or HF_TOKEN or None
        self._iterator = None
        self._matched_labels: set[int | str] = set()
        self._label_names: list[str] = []
        self._query = ""

    @property
    def name(self) -> str:
        return f"huggingface:{self._dataset_id}"

    def is_available(self) -> bool:
        return _datasets_installed()

    def reset(self) -> None:
        self._iterator = None
        self._matched_labels.clear()
        self._label_names.clear()
        self._query = ""

    def search_candidates(self, query: str, top_k: int) -> list[str]:
        if top_k <= 0:
            return []

        if self._query != query:
            self.reset()
            self._query = query
            self._prepare_label_matches(query)

        if not self._matched_labels:
            return []

        if self._iterator is None:
            self._iterator = self._iter_rows()

        references: list[str] = []
        while len(references) < top_k:
            try:
                row_index, image = next(self._iterator)
            except StopIteration:
                break

            dest = self._cache_dir / f"{self._dataset_id}_{row_index}.jpg"
            try:
                buffer = io.BytesIO()
                image.convert("RGB").save(buffer, format="JPEG", quality=95)
                payload = buffer.getvalue()
                if len(payload) < 1024:
                    continue
                dest.write_bytes(payload)
                references.append(str(dest))
            except Exception as exc:
                logger.debug(
                    "Could not stage %s row %s: %s",
                    self._dataset_id,
                    row_index,
                    exc,
                )
                continue

        return references

    def _prepare_label_matches(self, query: str) -> None:
        from datasets import load_dataset

        dataset = load_dataset(
            self._dataset_id,
            split=self._split,
            streaming=True,
            token=self._token,
        )
        features = dataset.features
        label_feature = features.get("label") or features.get("fine_label")
        if label_feature is None or not hasattr(label_feature, "names"):
            logger.warning(
                "HuggingFaceDataset %s has no named label feature",
                self._dataset_id,
            )
            return

        self._label_names = list(label_feature.names)
        normalized = query.strip().lower()
        tokens = [token for token in normalized.split() if len(token) >= 3]
        for index, label in enumerate(self._label_names):
            label_l = label.lower()
            if normalized in label_l or label_l in normalized:
                self._matched_labels.add(index)
                continue
            if any(token in label_l for token in tokens):
                self._matched_labels.add(index)

        logger.info(
            "HuggingFaceDataset %s matched %s labels for %r",
            self._dataset_id,
            len(self._matched_labels),
            query,
        )

    def _iter_rows(self):
        from datasets import load_dataset

        dataset = load_dataset(
            self._dataset_id,
            split=self._split,
            streaming=True,
            token=self._token,
        )
        for row_index, row in enumerate(dataset):
            label = row.get("label", row.get("fine_label"))
            if label not in self._matched_labels:
                continue
            image = row.get("image") or row.get("img")
            if image is None or not hasattr(image, "convert"):
                continue
            yield row_index, image


def _datasets_installed() -> bool:
    try:
        import datasets  # noqa: F401

        return True
    except ImportError:
        return False
