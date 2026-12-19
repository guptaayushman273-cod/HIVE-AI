"""Minimal SQLite knowledge store with source provenance."""

import sqlite3
from pathlib import Path


class KnowledgeStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS knowledge (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source_uri TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    license_note TEXT NOT NULL DEFAULT 'unspecified'
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_path)

    def add(
        self, title: str, content: str, source_uri: str, license_note: str = "unspecified"
    ) -> int:
        if not title.strip() or not content.strip() or not source_uri.strip():
            raise ValueError("title, content, and source_uri are required")
        with self._connect() as connection:
            cursor = connection.execute(
                """INSERT INTO knowledge (title, content, source_uri, license_note)
                   VALUES (?, ?, ?, ?)""",
                (title, content, source_uri, license_note),
            )
            return int(cursor.lastrowid)

    def search(self, query: str, limit: int = 10) -> list[dict[str, str | int]]:
        if not query.strip():
            return []
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        pattern = f"%{query.strip()}%"
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT id, title, content, source_uri, license_note
                   FROM knowledge
                   WHERE title LIKE ? OR content LIKE ?
                   ORDER BY id DESC LIMIT ?""",
                (pattern, pattern, limit),
            ).fetchall()
        return [
            {"id": row[0], "title": row[1], "content": row[2],
             "source_uri": row[3], "license_note": row[4]}
            for row in rows
        ]
