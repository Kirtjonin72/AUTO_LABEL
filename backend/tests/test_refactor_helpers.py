from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from backend.export.coco_builder import CocoBuilder
from backend.pipelines import prompt_segmentation
from backend.services.annotation_service import (
    reconcile_image_dimensions,
    resolve_existing_image_path,
    resolve_image_path,
    sync_images,
)
from backend.services.types import PipelineRequest
from backend.utils.path_safety import paths_equal


def test_resolve_existing_image_path_uses_safe_fallback(tmp_path) -> None:
    active = tmp_path / "active"
    fallback = tmp_path / "fallback"
    active.mkdir()
    fallback.mkdir()
    expected = fallback / "photo.jpg"
    expected.write_bytes(b"image")

    assert resolve_existing_image_path(active, fallback, "photo.jpg") == expected
    with pytest.raises(ValueError):
        resolve_image_path(active, "../photo.jpg")


def test_sync_images_removes_stale_entries_and_adds_new_files(
    tmp_path,
    monkeypatch,
) -> None:
    keep = tmp_path / "keep.jpg"
    added = tmp_path / "added.jpg"
    keep.touch()
    added.touch()
    monkeypatch.setattr(
        "backend.services.annotation_service.read_image_size",
        lambda path: (20, 10),
    )

    builder = CocoBuilder([{"id": 1, "name": "object"}])
    kept_id = builder.add_image("keep.jpg", 1, 1)
    stale_id = builder.add_image("stale.jpg", 1, 1)
    builder.add_annotation(
        image_id=stale_id,
        category_id=1,
        bbox=[0, 0, 1, 1],
        segmentation=[],
        area=1,
    )

    sync_images(builder, tmp_path)

    assert [image["file_name"] for image in builder.data["images"]] == [
        "keep.jpg",
        "added.jpg",
    ]
    assert builder.data["annotations"] == []
    assert builder.find_image(kept_id)["file_name"] == "keep.jpg"


def test_reconcile_image_dimensions_marks_manifest_once(tmp_path, monkeypatch) -> None:
    image_path = tmp_path / "photo.jpg"
    image_path.touch()
    monkeypatch.setattr(
        "backend.services.annotation_service.read_image_size",
        lambda path: (30, 20),
    )
    builder = CocoBuilder([])
    builder.add_image("photo.jpg", 3, 2)

    assert reconcile_image_dimensions(builder, tmp_path) is True
    assert builder.data["images"][0]["width"] == 30
    assert builder.data["images"][0]["height"] == 20
    assert reconcile_image_dimensions(builder, tmp_path) is False


def test_paths_equal_preserves_text_fallback_mode() -> None:
    with patch(
        "backend.utils.path_safety.Path.resolve",
        side_effect=OSError("unavailable"),
    ):
        assert paths_equal("folder/", "folder", compare_text_on_error=True)
        assert not paths_equal("folder/", "folder")


def test_prompt_segmentation_shared_loop_without_gpu(monkeypatch) -> None:
    polygon = SimpleNamespace(
        bbox=(1.0, 2.0, 3.0, 4.0),
        segmentation=[1.0, 2.0, 4.0, 2.0, 4.0, 6.0],
        area=12.0,
    )
    monkeypatch.setattr(
        prompt_segmentation,
        "mask_to_polygons",
        lambda mask: [polygon],
    )
    request = PipelineRequest(
        pipeline_mode="instance",
        output_dir=".",
        classes=[{"id": 1, "name": "cat"}],
        in_place=True,
    )
    factory = SimpleNamespace(config=SimpleNamespace(segmentation_model="sam2"))
    segment = SimpleNamespace(
        mask=np.ones((10, 20), dtype=np.uint8),
        bbox_xyxy=(1.0, 2.0, 4.0, 6.0),
    )

    builder, preview, saved = prompt_segmentation.run_prompt_segmentation_pipeline(
        factory,
        request,
        [("photo.jpg", None, np.zeros((10, 20, 3), dtype=np.uint8))],
        mode_name="Instance",
        labeler=lambda *args: [("cat", 1, segment)],
    )

    assert len(builder.data["annotations"]) == 1
    assert preview[0]["annotations"][0]["label"] == "cat"
    assert saved == []
