from __future__ import annotations

import sqlite3
from pathlib import Path

from backend.services.dataset_index import DatasetIndex


def _entry(name: str, image_id: int, *, labeled: bool = False) -> dict:
    return {
        "file_name": name,
        "image_id": image_id,
        "width": 10,
        "height": 8,
        "image_path": f"C:/images/{name}",
        "labeled": labeled,
    }


def test_pages_follow_file_name_and_delete_does_not_rewrite_later_rows(tmp_path: Path) -> None:
    index = DatasetIndex(tmp_path / "dataset_index.db")
    index.replace_entries(
        [_entry("c.jpg", 3), _entry("a.jpg", 1, labeled=True), _entry("b.jpg", 2)],
        image_count=3,
        images_max_mtime_ns=10,
        coco_mtime_ns=20,
    )

    page = index.fetch_page(0, 10)
    assert [row["file_name"] for row in page] == ["a.jpg", "b.jpg", "c.jpg"]
    assert index.sort_index_for_file_name("c.jpg") == 2

    assert index.remove_image_by_file_name(
        "a.jpg",
        image_count=2,
        images_max_mtime_ns=11,
        coco_mtime_ns=21,
    )
    assert index.sort_index_for_file_name("c.jpg") == 1
    assert index.fetch_page(0, 10)[0]["file_name"] == "b.jpg"
    assert index.total_count() == 2
    index.close()


def test_label_refresh_keeps_rows_when_names_match(tmp_path: Path) -> None:
    index = DatasetIndex(tmp_path / "dataset_index.db")
    index.replace_entries(
        [_entry("a.jpg", 1), _entry("b.jpg", 2, labeled=True)],
        image_count=2,
        images_max_mtime_ns=5,
        coco_mtime_ns=6,
    )

    assert index.update_labeled({"a.jpg": True, "b.jpg": False}, coco_mtime_ns=9)
    flags = {row["file_name"]: row["labeled"] for row in index.fetch_page(0, 10)}
    assert flags == {"a.jpg": True, "b.jpg": False}
    assert index.is_fresh(image_count=2, images_max_mtime_ns=5, coco_mtime_ns=9)
    assert index.update_labeled({"a.jpg": True}, coco_mtime_ns=10) is False
    index.close()


def test_old_sort_index_schema_migrates_without_renumbering(tmp_path: Path) -> None:
    db_path = tmp_path / "dataset_index.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE images (
            sort_index INTEGER PRIMARY KEY,
            image_id INTEGER NOT NULL,
            file_name TEXT NOT NULL UNIQUE,
            width INTEGER NOT NULL DEFAULT 0,
            height INTEGER NOT NULL DEFAULT 0,
            image_path TEXT NOT NULL DEFAULT '',
            labeled INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO images VALUES (0, 2, 'b.jpg', 1, 1, 'b', 0);
        INSERT INTO images VALUES (5, 1, 'a.jpg', 1, 1, 'a', 1);
        INSERT INTO meta VALUES ('image_count', '2');
        INSERT INTO meta VALUES ('images_max_mtime_ns', '4');
        INSERT INTO meta VALUES ('coco_mtime_ns', '8');
        """
    )
    conn.close()

    index = DatasetIndex(db_path)
    assert [row["file_name"] for row in index.fetch_page(0, 10)] == ["a.jpg", "b.jpg"]
    assert index.sort_index_for_file_name("b.jpg") == 1
    mode = index.connect().execute("PRAGMA journal_mode").fetchone()[0]
    assert str(mode).lower() == "wal"
    index.close()
