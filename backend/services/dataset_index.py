from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


def index_db_path(annotations_dir: Path) -> Path:
    return annotations_dir / "dataset_index.db"


class DatasetIndex:
    """SQLite manifest for paginated dataset navigation at 100k+ images."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self._conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._init_schema()
        return self._conn

    def close(self) -> None:
        conn = self._conn
        self._conn = None
        if conn is None:
            return
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        try:
            conn.close()
        except sqlite3.Error:
            pass

    def _init_schema(self) -> None:
        conn = self.connect()
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS images (
                sort_index INTEGER PRIMARY KEY,
                image_id INTEGER NOT NULL,
                file_name TEXT NOT NULL UNIQUE,
                width INTEGER NOT NULL DEFAULT 0,
                height INTEGER NOT NULL DEFAULT 0,
                image_path TEXT NOT NULL DEFAULT '',
                labeled INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_images_image_id ON images(image_id);
            CREATE INDEX IF NOT EXISTS idx_images_labeled ON images(labeled);
            """
        )
        conn.commit()

    def get_meta(self, key: str) -> str | None:
        row = self.connect().execute(
            "SELECT value FROM meta WHERE key = ?",
            (key,),
        ).fetchone()
        return str(row["value"]) if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.connect().execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
            (key, value),
        )
        self.connect().commit()

    def total_count(self) -> int:
        row = self.connect().execute("SELECT COUNT(*) AS c FROM images").fetchone()
        return int(row["c"])

    def labeled_count(self) -> int:
        row = self.connect().execute(
            "SELECT COUNT(*) AS c FROM images WHERE labeled = 1",
        ).fetchone()
        return int(row["c"])

    def fetch_page(self, offset: int, limit: int) -> list[dict[str, Any]]:
        rows = self.connect().execute(
            """
            SELECT file_name, width, height, image_path, labeled
            FROM images
            ORDER BY sort_index
            LIMIT ? OFFSET ?
            """,
            (max(1, limit), max(0, offset)),
        ).fetchall()
        return [
            {
                "file_name": str(row["file_name"]),
                "width": int(row["width"]),
                "height": int(row["height"]),
                "image_path": str(row["image_path"]),
                "labeled": bool(row["labeled"]),
            }
            for row in rows
        ]

    def rebuild(
        self,
        entries: list[dict[str, Any]],
        *,
        image_count: int,
        images_max_mtime_ns: int,
        coco_mtime_ns: int,
    ) -> None:
        conn = self.connect()
        conn.execute("DELETE FROM images")
        conn.executemany(
            """
            INSERT INTO images(
                sort_index, image_id, file_name, width, height, image_path, labeled
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    index,
                    int(entry["image_id"]),
                    str(entry["file_name"]),
                    int(entry["width"]),
                    int(entry["height"]),
                    str(entry["image_path"]),
                    1 if entry.get("labeled") else 0,
                )
                for index, entry in enumerate(entries)
            ],
        )
        conn.commit()
        self.set_meta("image_count", str(image_count))
        self.set_meta("images_max_mtime_ns", str(images_max_mtime_ns))
        self.set_meta("coco_mtime_ns", str(coco_mtime_ns))
        self.set_meta("entry_count", str(len(entries)))

    def is_fresh(
        self,
        *,
        image_count: int,
        images_max_mtime_ns: int,
        coco_mtime_ns: int,
    ) -> bool:
        if self.total_count() <= 0:
            return False
        return (
            self.get_meta("image_count") == str(image_count)
            and self.get_meta("images_max_mtime_ns") == str(images_max_mtime_ns)
            and self.get_meta("coco_mtime_ns") == str(coco_mtime_ns)
        )

    def set_labeled_for_file_name(self, file_name: str, labeled: bool) -> None:
        self.connect().execute(
            "UPDATE images SET labeled = ? WHERE file_name = ?",
            (1 if labeled else 0, file_name),
        )
        self.connect().commit()

    def sort_index_for_file_name(self, file_name: str) -> int | None:
        row = self.connect().execute(
            "SELECT sort_index FROM images WHERE file_name = ?",
            (file_name,),
        ).fetchone()
        if row is None:
            return None
        return int(row["sort_index"])

    def remove_image_by_file_name(
        self,
        file_name: str,
        *,
        image_count: int,
        images_max_mtime_ns: int,
        coco_mtime_ns: int,
    ) -> bool:
        conn = self.connect()
        row = conn.execute(
            "SELECT sort_index FROM images WHERE file_name = ?",
            (file_name,),
        ).fetchone()
        if row is None:
            return False

        deleted_sort = int(row["sort_index"])
        conn.execute("DELETE FROM images WHERE file_name = ?", (file_name,))
        conn.execute(
            "UPDATE images SET sort_index = sort_index - 1 WHERE sort_index > ?",
            (deleted_sort,),
        )
        conn.commit()
        self.set_meta("image_count", str(image_count))
        self.set_meta("images_max_mtime_ns", str(images_max_mtime_ns))
        self.set_meta("coco_mtime_ns", str(coco_mtime_ns))
        self.set_meta("entry_count", str(self.total_count()))
        return True
