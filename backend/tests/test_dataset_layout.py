from pathlib import Path

import cv2
import numpy as np
import pytest

import backend.services.project_service as project_service_module
from backend.export.coco_builder import CocoBuilder
from backend.services.dataset_layout import infer_dataset_layout
from backend.services.disk_labels import absorb_disk_labels
from backend.services.project_service import ProjectService


def _jpeg(path: Path) -> None:
    assert cv2.imwrite(str(path), np.zeros((8, 8, 3), dtype=np.uint8))


def test_infer_layout_from_project_root(tmp_path: Path) -> None:
    images = tmp_path / "project_1" / "images"
    labels = tmp_path / "project_1" / "labels"
    images.mkdir(parents=True)
    labels.mkdir()
    _jpeg(images / "0001.jpg")
    (labels / "0001.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")

    images_dir, export_dir, name = infer_dataset_layout(tmp_path / "project_1")

    assert images_dir == images.resolve()
    assert export_dir == (tmp_path / "project_1").resolve()
    assert name == "project_1"


def test_infer_layout_when_the_images_folder_is_selected(tmp_path: Path) -> None:
    images = tmp_path / "project_1" / "images"
    labels = tmp_path / "project_1" / "labels"
    images.mkdir(parents=True)
    labels.mkdir()
    _jpeg(images / "0001.jpg")
    (labels / "0001.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")

    images_dir, export_dir, name = infer_dataset_layout(images)

    assert images_dir == images.resolve()
    assert export_dir == (tmp_path / "project_1").resolve()
    assert name == "project_1"


def test_create_project_from_existing_dataset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dataset = tmp_path / "project_1"
    images = dataset / "images"
    images.mkdir(parents=True)
    _jpeg(images / "0001.jpg")
    (dataset / "labels").mkdir()
    (dataset / "labels" / "0001.txt").write_text(
        "0 0.5 0.5 0.2 0.2\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(project_service_module, "PROJECTS_DIR", tmp_path / "projects")
    service = ProjectService()

    created = service.create_project(name="", dataset_dir=str(dataset))
    project = created["project"]

    assert project["name"] == "project_1"
    assert Path(project["images_dir"]) == images.resolve()
    assert Path(project["export_dir"]) == dataset.resolve()


def test_absorb_yolo_labels_next_to_export(tmp_path: Path) -> None:
    images = tmp_path / "images"
    labels = tmp_path / "labels"
    images.mkdir()
    labels.mkdir()
    (labels / "classes_yolo.txt").write_text("cat\n", encoding="utf-8")
    (labels / "0001.txt").write_text("0 0.5 0.5 0.4 0.2\n", encoding="utf-8")
    builder = CocoBuilder([{"id": 1, "name": "object"}])
    builder.add_image("0001.jpg", 100, 50)

    changed = absorb_disk_labels(builder, images, tmp_path)

    assert changed
    assert builder.data["annotations"]
    assert builder.data["annotations"][0]["category_id"] == 1
    assert builder.data["categories"][0]["name"] == "cat"
