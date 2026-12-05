from __future__ import annotations

import os
from pathlib import Path

import pytest

import backend.services.project_service as project_service_module
from backend.services.annotation_service import AnnotationService
from backend.services.project_service import ProjectService


def test_delete_project_rejects_traversal_without_deleting_outside(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_dir = tmp_path / "projects"
    outside = tmp_path / "outside"
    projects_dir.mkdir()
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("do not delete", encoding="utf-8")
    monkeypatch.setattr(project_service_module, "PROJECTS_DIR", projects_dir)
    service = ProjectService()

    with pytest.raises(ValueError):
        service.delete_project("../outside")

    assert sentinel.read_text(encoding="utf-8") == "do not delete"


def test_delete_project_accepts_valid_project_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_dir = tmp_path / "projects"
    project_dir = projects_dir / "0123456789ab"
    project_dir.mkdir(parents=True)
    (project_dir / "project.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(project_service_module, "PROJECTS_DIR", projects_dir)
    service = ProjectService()

    result = service.delete_project("0123456789ab")

    assert result["project_id"] == "0123456789ab"
    assert not project_dir.exists()


def test_delete_project_removes_images_outside_the_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_dir = tmp_path / "projects"
    project_dir = projects_dir / "0123456789ab"
    images_dir = tmp_path / "dataset" / "images"
    project_dir.mkdir(parents=True)
    images_dir.mkdir(parents=True)
    (images_dir / "cat.jpg").write_bytes(b"image")
    (project_dir / "project.json").write_text(
        '{"id": "0123456789ab", "images_dir": "'
        + str(images_dir).replace("\\", "\\\\")
        + '"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(project_service_module, "PROJECTS_DIR", projects_dir)
    service = ProjectService()

    result = service.delete_project("0123456789ab", delete_images=True)

    assert result["images_deleted"] is True
    assert not project_dir.exists()
    assert not images_dir.exists()


def test_delete_project_keeps_images_unless_requested(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_dir = tmp_path / "projects"
    project_dir = projects_dir / "0123456789ab"
    images_dir = tmp_path / "dataset" / "images"
    project_dir.mkdir(parents=True)
    images_dir.mkdir(parents=True)
    (images_dir / "cat.jpg").write_bytes(b"image")
    (project_dir / "project.json").write_text(
        '{"id": "0123456789ab", "images_dir": "'
        + str(images_dir).replace("\\", "\\\\")
        + '"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(project_service_module, "PROJECTS_DIR", projects_dir)
    service = ProjectService()

    result = service.delete_project("0123456789ab")

    assert result["images_deleted"] is False
    assert not project_dir.exists()
    assert (images_dir / "cat.jpg").is_file()


def test_delete_project_keeps_images_shared_with_another_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_dir = tmp_path / "projects"
    images_dir = tmp_path / "dataset" / "images"
    images_dir.mkdir(parents=True)
    (images_dir / "cat.jpg").write_bytes(b"image")
    images_json = str(images_dir).replace("\\", "\\\\")
    for project_id in ("0123456789ab", "abcdefabcdef"):
        project_dir = projects_dir / project_id
        project_dir.mkdir(parents=True)
        (project_dir / "project.json").write_text(
            '{"id": "' + project_id + '", "images_dir": "' + images_json + '"}',
            encoding="utf-8",
        )
    monkeypatch.setattr(project_service_module, "PROJECTS_DIR", projects_dir)
    service = ProjectService()

    result = service.delete_project("0123456789ab", delete_images=True)

    assert result["images_deleted"] is False
    assert not (projects_dir / "0123456789ab").exists()
    assert (images_dir / "cat.jpg").is_file()
    assert (projects_dir / "abcdefabcdef").is_dir()


def test_delete_project_rejects_project_symlink_escape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_dir = tmp_path / "projects"
    outside = tmp_path / "outside"
    projects_dir.mkdir()
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("do not delete", encoding="utf-8")
    link = projects_dir / "abcdefabcdef"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Creating symlinks is unavailable: {os.strerror(exc.errno or 1)}")
    monkeypatch.setattr(project_service_module, "PROJECTS_DIR", projects_dir)
    service = ProjectService()

    with pytest.raises(ValueError):
        service.delete_project("abcdefabcdef")

    assert sentinel.is_file()


def test_delete_dataset_image_rejects_traversal_before_file_access(
    tmp_path: Path,
) -> None:
    service = AnnotationService()

    with pytest.raises(ValueError):
        service.delete_dataset_image(
            {
                "images_dir": str(tmp_path),
                "export_dir": str(tmp_path),
                "annotations_dir": str(tmp_path),
                "file_name": "../outside.jpg",
            }
        )
