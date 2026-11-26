"""SQLite 数据库：记录采集过的笔记和图片。"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    note_id       TEXT PRIMARY KEY,
    source        TEXT NOT NULL,          -- board / search / link
    source_detail TEXT,                   -- 专辑链接或关键词
    status        TEXT NOT NULL,          -- ok / failed / video / too_old / duplicate
    title         TEXT,
    desc          TEXT,
    tags          TEXT,                   -- JSON 数组
    author        TEXT,
    author_id     TEXT,
    liked         INTEGER,
    collected     INTEGER,
    comments      INTEGER,
    published_at  TEXT,
    fetched_at    TEXT NOT NULL,
    attempts      INTEGER NOT NULL DEFAULT 1,
    error         TEXT,
    ai            TEXT                    -- 第二期：AI 分类和日语说明（JSON）
);
CREATE TABLE IF NOT EXISTS images (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id   TEXT NOT NULL,
    idx       INTEGER NOT NULL,
    path      TEXT NOT NULL,              -- 相对 data 目录的路径
    width     INTEGER,
    height    INTEGER,
    dhash     TEXT,
    UNIQUE(note_id, idx)
);
CREATE TABLE IF NOT EXISTS state (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

MAX_ATTEMPTS = 3


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self._hashes: list[int] | None = None

    def close(self):
        self.conn.close()

    # ---------------------------------------------------------- state
    def get_state(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_state(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO state(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    # ---------------------------------------------------------- notes
    def is_known(self, note_id: str) -> bool:
        """已处理过（失败次数未满的除外）。"""
        row = self.conn.execute("SELECT status, attempts FROM notes WHERE note_id=?", (note_id,)).fetchone()
        if not row:
            return False
        return not (row["status"] == "failed" and row["attempts"] < MAX_ATTEMPTS)

    def count_ok_today(self, sources: tuple[str, ...]) -> int:
        today = datetime.now().strftime("%Y-%m-%d")
        q = f"SELECT COUNT(*) FROM notes WHERE status='ok' AND fetched_at LIKE ? AND source IN ({','.join('?' * len(sources))})"
        return self.conn.execute(q, (today + "%", *sources)).fetchone()[0]

    def save_note(self, note_id: str, source: str, source_detail: str, status: str,
                  detail=None, error: str | None = None) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        fields = {
            "title": None, "desc": None, "tags": None, "author": None, "author_id": None,
            "liked": None, "collected": None, "comments": None, "published_at": None,
        }
        if detail is not None:
            fields.update(
                title=detail.title, desc=detail.desc, tags=json.dumps(detail.tags, ensure_ascii=False),
                author=detail.author, author_id=detail.author_id, liked=detail.liked,
                collected=detail.collected, comments=detail.comments,
                published_at=detail.published_at.isoformat(timespec="seconds") if detail.published_at else None,
            )
        self.conn.execute(
            """INSERT INTO notes(note_id, source, source_detail, status, title, desc, tags, author, author_id,
                                 liked, collected, comments, published_at, fetched_at, attempts, error)
               VALUES(:note_id, :source, :source_detail, :status, :title, :desc, :tags, :author, :author_id,
                      :liked, :collected, :comments, :published_at, :now, 1, :error)
               ON CONFLICT(note_id) DO UPDATE SET
                   status=excluded.status, title=COALESCE(excluded.title, title), desc=COALESCE(excluded.desc, desc),
                   tags=COALESCE(excluded.tags, tags), author=COALESCE(excluded.author, author),
                   author_id=COALESCE(excluded.author_id, author_id), liked=COALESCE(excluded.liked, liked),
                   collected=COALESCE(excluded.collected, collected), comments=COALESCE(excluded.comments, comments),
                   published_at=COALESCE(excluded.published_at, published_at), fetched_at=excluded.fetched_at,
                   attempts=attempts + 1, error=excluded.error""",
            dict(note_id=note_id, source=source, source_detail=source_detail, status=status,
                 now=now, error=error, **fields),
        )
        self.conn.commit()

    # ---------------------------------------------------------- images
    def all_hashes(self) -> list[int]:
        if self._hashes is None:
            self._hashes = [int(r["dhash"], 16) for r in
                            self.conn.execute("SELECT dhash FROM images WHERE dhash IS NOT NULL")]
        return self._hashes

    def save_image(self, note_id: str, idx: int, path: str, width: int | None, height: int | None,
                   dhash: str | None) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO images(note_id, idx, path, width, height, dhash) VALUES(?,?,?,?,?,?)",
            (note_id, idx, path, width, height, dhash),
        )
        self.conn.commit()
        if dhash and self._hashes is not None:
            self._hashes.append(int(dhash, 16))

    # ---------------------------------------------------------- gallery
    def gallery_rows(self) -> list[dict]:
        notes = [dict(r) for r in self.conn.execute("SELECT * FROM notes WHERE status='ok' ORDER BY fetched_at DESC")]
        imgs: dict[str, list[str]] = {}
        for r in self.conn.execute("SELECT note_id, path FROM images ORDER BY note_id, idx"):
            imgs.setdefault(r["note_id"], []).append(r["path"])
        out = []
        for n in notes:
            n["images"] = imgs.get(n["note_id"], [])
            n["tags"] = json.loads(n["tags"]) if n["tags"] else []
            n["ai"] = json.loads(n["ai"]) if n["ai"] else None
            if n["images"]:
                out.append(n)
        return out
