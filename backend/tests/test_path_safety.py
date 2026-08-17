from __future__ import annotations

import os
from pathlib import Path

import pytest

from backend.utils.path_safety import (
    safe_join_under_root,
    validate_file_name,
    validate_project_id,
)


@pytest.mark.parametrize("project_id", ["0123456789ab", "abcdefabcdef"])
def test_validate_project_id_accepts_generated_format(project_id: str) -> None:
    assert validate_project_id(project_id) == project_id


@pytest.mark.parametrize(
    "project_id",
    [
        "",
        "abc",
        "ABCDEFABCDEF",
        "0123456789ag",
        "../0123456789ab",
        "0123456789ab/child",
        "0123456789ab\\child",
    ],
)
def test_validate_project_id_rejects_other_values(project_id: str) -> None:
    with pytest.raises(ValueError):
        validate_project_id(project_id)


@pytest.mark.parametrize("file_name", ["photo.jpg", "image 01.PNG", "a"])
def test_validate_file_name_accepts_basenames(file_name: str) -> None:
    assert validate_file_name(file_name) == file_name


@pytest.mark.parametrize(
    "file_name",
    ["", ".", "..", "../photo.jpg", "folder/photo.jpg", "folder\\photo.jpg", "\x00"],
)
def test_validate_file_name_rejects_paths(file_name: str) -> None:
    with pytest.raises(ValueError):
        validate_file_name(file_name)


def test_safe_join_returns_canonical_child(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()

    result = safe_join_under_root(root, "folder", "..", "photo.jpg")

    assert result == (root / "photo.jpg").resolve()


@pytest.mark.parametrize("parts", [("..", "outside.txt"), ("folder", "..", "..", "x")])
def test_safe_join_rejects_traversal(tmp_path: Path, parts: tuple[str, ...]) -> None:
    root = tmp_path / "root"
    root.mkdir()

    with pytest.raises(ValueError):
        safe_join_under_root(root, *parts)


def test_safe_join_rejects_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    link = root / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Creating symlinks is unavailable: {os.strerror(exc.errno or 1)}")

    with pytest.raises(ValueError):
        safe_join_under_root(root, "link", "file.jpg")
