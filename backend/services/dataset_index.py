from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any


def index_db_path(annotations_dir: Path) -> Path:
    return annotations_dir / "dataset_index.db"


class DatasetIndex:
    """SQLite manifest for paginated dataset navigation at 100k+ images.

    Rows are keyed by file name. Display order is the file name, so deleting
    one image does not rewrite the rows after it. Page positions are computed
    with a count, not stored.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.RLock()

    def connect(self) -> sqlite3.Connection:
        with self._lock:
            return self._connect_locked()

    def _connect_locked(self) -> sqlite3.Connection:
        if self._conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.isolation_level = None
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._init_schema_locked()
        return self._conn

    def close(self, *, checkpoint: bool = False) -> None:
        with self._lock:
            conn = self._conn
            self._conn = None
            if conn is None:
                return
            if checkpoint:
                try:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except sqlite3.Error:
                    pass
            try:
                conn.close()
            except sqlite3.Error:
                pass

    def _init_schema_locked(self) -> None:
        conn = self._connect_locked()
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        existing = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'images'"
        ).fetchone()
        if existing is None:
            self._create_images_locked(conn)
        else:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(images)")}
            if "sort_index" in columns:
                self._migrate_sort_index_locked(conn)
        self._ensure_indexes_locked(conn)
        conn.commit()

    @staticmethod
    def _create_images_locked(conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE images (
                file_name TEXT PRIMARY KEY,
                image_id INTEGER NOT NULL,
                width INTEGER NOT NULL DEFAULT 0,
                height INTEGER NOT NULL DEFAULT 0,
                image_path TEXT NOT NULL DEFAULT '',
                labeled INTEGER NOT NULL DEFAULT 0
            )
            """
        )

    @staticmethod
    def _migrate_sort_index_locked(conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE images_v2 (
                file_name TEXT PRIMARY KEY,
                image_id INTEGER NOT NULL,
                width INTEGER NOT NULL DEFAULT 0,
                height INTEGER NOT NULL DEFAULT 0,
                image_path TEXT NOT NULL DEFAULT '',
                labeled INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO images_v2(
                file_name, image_id, width, height, image_path, labeled
            )
            SELECT file_name, image_id, width, height, image_path, labeled
            FROM images;
            DROP TABLE images;
            ALTER TABLE images_v2 RENAME TO images;
            """
        )

    @staticmethod
    def _ensure_indexes_locked(conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_images_name_order
            ON images(file_name COLLATE NOCASE, file_name)
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_images_labeled ON images(labeled)"
        )

    def _meta_map_locked(self, conn: sqlite3.Connection) -> dict[str, str]:
        rows = conn.execute("SELECT key, value FROM meta").fetchall()
        return {str(row["key"]): str(row["value"]) for row in rows}

    @staticmethod
    def _set_meta_locked(conn: sqlite3.Connection, key: str, value: str) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
            (key, value),
        )

    def _write_fingerprint_locked(
        self,
        conn: sqlite3.Connection,
        *,
        image_count: int,
        images_max_mtime_ns: int,
        coco_mtime_ns: int,
        entry_count: int,
    ) -> None:
        self._set_meta_locked(conn, "image_count", str(image_count))
        self._set_meta_locked(conn, "images_max_mtime_ns", str(images_max_mtime_ns))
        self._set_meta_locked(conn, "coco_mtime_ns", str(coco_mtime_ns))
        self._set_meta_locked(conn, "entry_count", str(entry_count))

    def get_meta(self, key: str) -> str | None:
        with self._lock:
            row = self._connect_locked().execute(
                "SELECT value FROM meta WHERE key = ?",
                (key,),
            ).fetchone()
        return str(row["value"]) if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            conn = self._connect_locked()
            self._set_meta_locked(conn, key, value)
            conn.commit()

    def total_count(self) -> int:
        with self._lock:
            row = self._connect_locked().execute(
                "SELECT COUNT(*) AS c FROM images"
            ).fetchone()
        return int(row["c"])

    def labeled_count(self) -> int:
        with self._lock:
            row = self._connect_locked().execute(
                "SELECT COUNT(*) AS c FROM images WHERE labeled = 1"
            ).fetchone()
        return int(row["c"])

    def fetch_page(self, offset: int, limit: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connect_locked().execute(
                """
                SELECT file_name, width, height, image_path, labeled
                FROM images
                ORDER BY file_name COLLATE NOCASE, file_name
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

    def replace_entries(
        self,
        entries: list[dict[str, Any]],
        *,
        image_count: int,
        images_max_mtime_ns: int,
        coco_mtime_ns: int,
    ) -> None:
        """Replace the manifest in one transaction."""
        rows = [
            (
                str(entry["file_name"]),
                int(entry["image_id"]),
                int(entry["width"]),
                int(entry["height"]),
                str(entry["image_path"]),
                1 if entry.get("labeled") else 0,
            )
            for entry in entries
            if str(entry.get("file_name") or "")
        ]
        with self._lock:
            conn = self._connect_locked()
            conn.execute("BEGIN")
            try:
                conn.execute("DELETE FROM images")
                conn.executemany(
                    """
                    INSERT INTO images(
                        file_name, image_id, width, height, image_path, labeled
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
                self._write_fingerprint_locked(
                    conn,
                    image_count=image_count,
                    images_max_mtime_ns=images_max_mtime_ns,
                    coco_mtime_ns=coco_mtime_ns,
                    entry_count=len(rows),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def rebuild(
        self,
        entries: list[dict[str, Any]],
        *,
        image_count: int,
        images_max_mtime_ns: int,
        coco_mtime_ns: int,
    ) -> None:
        self.replace_entries(
            entries,
            image_count=image_count,
            images_max_mtime_ns=images_max_mtime_ns,
            coco_mtime_ns=coco_mtime_ns,
        )

    def images_match(self, *, image_count: int, images_max_mtime_ns: int) -> bool:
        with self._lock:
            conn = self._connect_locked()
            count = int(
                conn.execute("SELECT COUNT(*) AS c FROM images").fetchone()["c"]
            )
            if count <= 0:
                return False
            meta = self._meta_map_locked(conn)
        return (
            meta.get("image_count") == str(image_count)
            and meta.get("images_max_mtime_ns") == str(images_max_mtime_ns)
        )

    def is_fresh(
        self,
        *,
        image_count: int,
        images_max_mtime_ns: int,
        coco_mtime_ns: int,
    ) -> bool:
        if not self.images_match(
            image_count=image_count,
            images_max_mtime_ns=images_max_mtime_ns,
        ):
            return False
        return self.get_meta("coco_mtime_ns") == str(coco_mtime_ns)

    def update_labeled(
        self,
        labeled_by_name: dict[str, bool],
        *,
        coco_mtime_ns: int,
    ) -> bool:
        """Update labeled flags when the file set is unchanged.

        Returns False when the names no longer match the table, so the caller
        can rebuild instead of leaving a stale manifest.
        """
        with self._lock:
            conn = self._connect_locked()
            rows = conn.execute(
                "SELECT file_name, labeled FROM images"
            ).fetchall()
            current = {str(row["file_name"]): int(row["labeled"]) for row in rows}
            if set(current) != set(labeled_by_name):
                return False
            updates = [
                (1 if labeled else 0, name)
                for name, labeled in labeled_by_name.items()
                if current[name] != (1 if labeled else 0)
            ]
            conn.execute("BEGIN")
            try:
                if updates:
                    conn.executemany(
                        "UPDATE images SET labeled = ? WHERE file_name = ?",
                        updates,
                    )
                self._set_meta_locked(conn, "coco_mtime_ns", str(coco_mtime_ns))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return True

    def set_labeled_for_file_name(self, file_name: str, labeled: bool) -> None:
        with self._lock:
            conn = self._connect_locked()
            conn.execute(
                "UPDATE images SET labeled = ? WHERE file_name = ?",
                (1 if labeled else 0, file_name),
            )
            conn.commit()

    def sort_index_for_file_name(self, file_name: str) -> int | None:
        """0-based position in file-name order. None when the file is absent."""
        with self._lock:
            conn = self._connect_locked()
            found = conn.execute(
                "SELECT 1 FROM images WHERE file_name = ?",
                (file_name,),
            ).fetchone()
            if found is None:
                return None
            row = conn.execute(
                """
                SELECT COUNT(*) AS c FROM images
                WHERE file_name COLLATE NOCASE < ? COLLATE NOCASE
                   OR (
                        file_name COLLATE NOCASE = ? COLLATE NOCASE
                        AND file_name < ?
                   )
                """,
                (file_name, file_name, file_name),
            ).fetchone()
        return int(row["c"])

    def remove_image_by_file_name(
        self,
        file_name: str,
        *,
        image_count: int,
        images_max_mtime_ns: int,
        coco_mtime_ns: int,
    ) -> bool:
        with self._lock:
            conn = self._connect_locked()
            existing = conn.execute(
                "SELECT 1 FROM images WHERE file_name = ?",
                (file_name,),
            ).fetchone()
            if existing is None:
                return False
            conn.execute("BEGIN")
            try:
                conn.execute("DELETE FROM images WHERE file_name = ?", (file_name,))
                remaining = int(
                    conn.execute("SELECT COUNT(*) AS c FROM images").fetchone()["c"]
                )
                self._write_fingerprint_locked(
                    conn,
                    image_count=image_count,
                    images_max_mtime_ns=images_max_mtime_ns,
                    coco_mtime_ns=coco_mtime_ns,
                    entry_count=remaining,
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return True
