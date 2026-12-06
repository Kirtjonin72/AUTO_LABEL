from pathlib import Path

import cv2
import numpy as np
import pytest

import backend.services.project_service as project_service_module
from backend.export.coco_builder import CocoBuilder
from backend.services.annotation_mode import annotation_mode_for_open
from backend.services.annotation_service import sync_images
from backend.services.dataset_layout import infer_dataset_layout
from backend.services.disk_labels import absorb_disk_labels
from backend.services.project_service import ProjectService


def _jpeg(path: Path) -> None:
    assert cv2.imwrite(str(path), np.zeros((8, 8, 3), dtype=np.uint8))


def test_detection_project_stays_boxes_when_labels_were_stored_as_masks() -> None:
    data = {
        "info": {"annotation_mode": "segmentation"},
        "annotations": [
            {
                "segmentation": [[0, 0, 10, 0, 10, 4, 6, 8, 0, 4]],
            }
        ],
    }

    assert annotation_mode_for_open(data, "detection") == "bbox"
    assert annotation_mode_for_open(data, "instance") == "segmentation"
    assert annotation_mode_for_open(data, None) == "segmentation"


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


def test_infer_layout_when_the_image_folder_is_not_named_images(tmp_path: Path) -> None:
    dataset = tmp_path / "tfg_dataset_train"
    images = dataset / "train"
    labels = dataset / "labels"
    images.mkdir(parents=True)
    labels.mkdir()
    _jpeg(images / "0001.jpg")
    (labels / "0001.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")

    images_dir, export_dir, name = infer_dataset_layout(dataset)

    assert images_dir == images.resolve()
    assert export_dir == dataset.resolve()
    assert name == "tfg_dataset_train"


def test_import_split_subfolders_and_coco_class_name(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    for split in ("train", "val"):
        (dataset / "images" / split).mkdir(parents=True)
        (dataset / "labels" / split).mkdir(parents=True)
    _jpeg(dataset / "images" / "train" / "0001.jpg")
    _jpeg(dataset / "images" / "val" / "0001.jpg")
    (dataset / "labels" / "train" / "0001.txt").write_text(
        "0 0.5 0.5 0.2 0.2\n",
        encoding="utf-8",
    )
    (dataset / "labels" / "val" / "0001.txt").write_text(
        "0 0.2 0.2 0.1 0.1\n",
        encoding="utf-8",
    )
    annotations = dataset / "annotations"
    annotations.mkdir()
    (annotations / "instances_train.json").write_text(
        '{"images": [], "annotations": [], "categories": [{"id": 1, "name": "drone"}]}',
        encoding="utf-8",
    )

    images_dir, export_dir, _name = infer_dataset_layout(dataset)
    builder = CocoBuilder([])
    sync_images(builder, images_dir)
    assert absorb_disk_labels(builder, images_dir, export_dir)

    file_names = {image["file_name"] for image in builder.data["images"]}
    assert file_names == {"images/train/0001.jpg", "images/val/0001.jpg"}
    assert builder.data["categories"][0]["name"] == "drone"
    by_image = {image["file_name"]: image["id"] for image in builder.data["images"]}
    boxes = {
        image_name: [
            annotation
            for annotation in builder.data["annotations"]
            if annotation["image_id"] == image_id
        ]
        for image_name, image_id in by_image.items()
    }
    assert len(boxes["images/train/0001.jpg"]) == 1
    assert len(boxes["images/val/0001.jpg"]) == 1
    assert boxes["images/train/0001.jpg"][0]["category_id"] == 1
    assert boxes["images/val/0001.jpg"][0]["bbox"][2] < boxes["images/train/0001.jpg"][0]["bbox"][2]


def test_import_reads_class_name_from_classes_txt_and_data_yaml(tmp_path: Path) -> None:
    images = tmp_path / "images"
    labels = tmp_path / "labels"
    images.mkdir()
    labels.mkdir()
    _jpeg(images / "0001.jpg")
    (labels / "0001.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")
    (labels / "classes.txt").write_text("drone\n", encoding="utf-8")
    builder = CocoBuilder([])
    sync_images(builder, images)
    assert absorb_disk_labels(builder, images, tmp_path)
    assert builder.data["categories"][0]["name"] == "drone"

    yaml_root = tmp_path / "yaml_dataset"
    yaml_images = yaml_root / "images"
    yaml_labels = yaml_root / "labels"
    yaml_images.mkdir(parents=True)
    yaml_labels.mkdir()
    _jpeg(yaml_images / "0001.jpg")
    (yaml_labels / "0001.txt").write_text("1 0.5 0.5 0.2 0.2\n", encoding="utf-8")
    (yaml_root / "data.yaml").write_text("names:\n  0: car\n  1: drone\n", encoding="utf-8")
    yaml_builder = CocoBuilder([])
    sync_images(yaml_builder, yaml_images)
    assert absorb_disk_labels(yaml_builder, yaml_images, yaml_root)
    assert [category["name"] for category in yaml_builder.data["categories"]] == [
        "car",
        "drone",
    ]
    assert yaml_builder.data["annotations"][0]["category_id"] == 2


def test_refill_class_name_when_boxes_were_imported_without_one(tmp_path: Path) -> None:
    images = tmp_path / "images"
    labels = tmp_path / "labels"
    images.mkdir()
    labels.mkdir()
    (labels / "classes.txt").write_text("drone\n", encoding="utf-8")
    builder = CocoBuilder([])
    builder.add_image("0001.jpg", 8, 8)
    builder.add_annotation(
        image_id=1,
        category_id=1,
        bbox=[1, 1, 2, 2],
        segmentation=[[1, 1, 3, 1, 3, 3, 1, 3]],
        area=4,
    )
    builder.data["categories"] = []
    builder.data["info"] = {"disk_labels_imported": True}

    assert absorb_disk_labels(builder, images, tmp_path)
    assert builder.data["categories"][0]["name"] == "drone"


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
