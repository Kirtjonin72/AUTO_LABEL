from __future__ import annotations

import logging
from pathlib import Path

from backend.config import FIFTYONE_DATASET, FIFTYONE_SPLIT
from backend.retrieval.base import BaseImageDataset

logger = logging.getLogger(__name__)


class FiftyOneDataset(BaseImageDataset):
    """FiftyOne zoo datasets such as COCO-2017 or Open Images."""

    def __init__(
        self,
        zoo_name: str = FIFTYONE_DATASET,
        *,
        split: str = FIFTYONE_SPLIT,
    ) -> None:
        self._zoo_name = zoo_name
        self._split = split
        self._dataset = None
        self._sample_ids: list[str] = []
        self._offset = 0
        self._query = ""

    @property
    def name(self) -> str:
        return f"fiftyone:{self._zoo_name}"

    def is_available(self) -> bool:
        try:
            import fiftyone  # noqa: F401

            return True
        except ImportError:
            return False

    def reset(self) -> None:
        self._dataset = None
        self._sample_ids = []
        self._offset = 0
        self._query = ""

    def search_candidates(self, query: str, top_k: int) -> list[str]:
        if top_k <= 0:
            return []

        if self._query != query:
            self.reset()
            self._query = query
            self._prepare_matches(query)

        if not self._sample_ids:
            return []

        batch_ids = self._sample_ids[self._offset : self._offset + top_k]
        self._offset += len(batch_ids)

        references: list[str] = []
        assert self._dataset is not None
        for sample_id in batch_ids:
            try:
                sample = self._dataset[sample_id]
                filepath = getattr(sample, "filepath", None)
                if filepath and Path(filepath).is_file():
                    references.append(str(filepath))
            except Exception as exc:
                logger.debug("FiftyOne sample %s failed: %s", sample_id, exc)
        return references

    def _prepare_matches(self, query: str) -> None:
        try:
            import fiftyone.zoo as foz
        except ImportError:
            return

        try:
            dataset = foz.load_zoo_dataset(
                self._zoo_name,
                split=self._split,
                dataset_name=f"autolabel_{self._zoo_name}_{self._split}",
            )
        except Exception as exc:
            logger.warning("Could not load FiftyOne dataset %s: %s", self._zoo_name, exc)
            return

        tokens = [token.lower() for token in query.split() if len(token) >= 3]
        normalized = query.strip().lower()
        matched_ids: list[str] = []

        for sample in dataset:
            labels = self._extract_labels(sample)
            label_blob = " ".join(labels).lower()
            if normalized and (normalized in label_blob or label_blob in normalized):
                matched_ids.append(sample.id)
                continue
            if tokens and any(token in label_blob for token in tokens):
                matched_ids.append(sample.id)

        self._dataset = dataset
        self._sample_ids = matched_ids
        logger.info(
            "FiftyOneDataset %s matched %s samples for %r",
            self._zoo_name,
            len(matched_ids),
            query,
        )

    @staticmethod
    def _extract_labels(sample) -> list[str]:
        labels: list[str] = []
        for field in ("ground_truth", "detections", "predictions"):
            detections = getattr(sample, field, None)
            if detections is None:
                continue
            detection_list = getattr(detections, "detections", None)
            if not detection_list:
                continue
            for detection in detection_list:
                label = getattr(detection, "label", None)
                if label:
                    labels.append(str(label))
        return labels
