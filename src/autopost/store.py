"""SQLite store: runs, drafts and topic history (data/autopost.db).

Draft status:
    pending -> scheduled (approved, waiting for its publish slot) -> approved -> posted | failed
    pending -> approved (publishing now) -> posted | failed
    pending | scheduled | failed -> rejected
A failed draft can be approved again (e.g. after re-authorising LinkedIn).
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    topic_hint TEXT,
    dry_run INTEGER NOT NULL DEFAULT 0,
    error TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES runs(id),
    status TEXT NOT NULL DEFAULT 'pending',
    track TEXT,
    publish_at TEXT,
    post_type TEXT,
    topic_slug TEXT,
    post_text TEXT NOT NULL,
    fact_check_json TEXT NOT NULL DEFAULT '[]',
    draft_json TEXT NOT NULL,
    alt_text TEXT,
    date_hook TEXT,
    image_path TEXT,
    html_path TEXT,
    image_version INTEGER NOT NULL DEFAULT 1,
    visibility TEXT NOT NULL DEFAULT 'CONNECTIONS',
    char_count INTEGER,
    issues_json TEXT NOT NULL DEFAULT '{}',
    dry_run INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    posted_urn TEXT,
    posted_at TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL,
    title TEXT,
    used_at TEXT NOT NULL
);
"""


STATUSES = ("pending", "scheduled", "approved", "rejected", "posted", "failed")
MIGRATIONS = {"track": "TEXT", "publish_at": "TEXT"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class DraftRow:
    id: int
    run_id: int | None
    status: str
    track: str | None
    publish_at: str | None
    post_type: str | None
    topic_slug: str | None
    post_text: str
    fact_check: list[dict]
    draft_json: dict
    alt_text: str | None
    date_hook: str | None
    image_path: str | None
    html_path: str | None
    image_version: int
    visibility: str
    char_count: int | None
    issues: dict
    dry_run: bool
    created_at: str
    posted_urn: str | None
    error: str | None

    @classmethod
    def from_row(cls, r: sqlite3.Row) -> DraftRow:
        return cls(
            id=r["id"], run_id=r["run_id"], status=r["status"], track=r["track"],
            publish_at=r["publish_at"], post_type=r["post_type"],
            topic_slug=r["topic_slug"], post_text=r["post_text"],
            fact_check=json.loads(r["fact_check_json"]), draft_json=json.loads(r["draft_json"]),
            alt_text=r["alt_text"], date_hook=r["date_hook"], image_path=r["image_path"],
            html_path=r["html_path"], image_version=r["image_version"],
            visibility=r["visibility"], char_count=r["char_count"],
            issues=json.loads(r["issues_json"]), dry_run=bool(r["dry_run"]),
            created_at=r["created_at"], posted_urn=r["posted_urn"], error=r["error"],
        )


class Store:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)
            cols = {r["name"] for r in c.execute("PRAGMA table_info(drafts)")}
            for col, typ in MIGRATIONS.items():
                if col not in cols:
                    c.execute(f"ALTER TABLE drafts ADD COLUMN {col} {typ}")

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- runs ------------------------------------------------------------------
    def create_run(self, topic_hint: str | None = None, dry_run: bool = False) -> int:
        with self._conn() as c:
            cur = c.execute("INSERT INTO runs (started_at, topic_hint, dry_run) VALUES (?,?,?)",
                            (_now(), topic_hint, int(dry_run)))
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, status: str, error: str | None = None) -> None:
        with self._conn() as c:
            c.execute("UPDATE runs SET finished_at=?, status=?, error=? WHERE id=?",
                      (_now(), status, error, run_id))

    # ---- drafts ----------------------------------------------------------------
    def add_draft(self, *, run_id: int | None, draft: dict, image_path: str | None,
                  html_path: str | None, visibility: str, char_count: int,
                  issues: dict | None = None, dry_run: bool = False,
                  track: str | None = None, publish_at: str | None = None) -> int:
        now = _now()
        with self._conn() as c:
            cur = c.execute(
                """INSERT INTO drafts (run_id, track, publish_at, post_type, topic_slug, post_text,
                   fact_check_json, draft_json, alt_text, date_hook, image_path, html_path,
                   visibility, char_count, issues_json, dry_run, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, track, publish_at, draft.get("post_type"), draft.get("topic_slug"),
                 draft["post_text"],
                 json.dumps(draft.get("fact_check", []), ensure_ascii=False),
                 json.dumps(draft, ensure_ascii=False), draft.get("alt_text"),
                 draft.get("date_hook"), image_path, html_path, visibility, char_count,
                 json.dumps(issues or {}, ensure_ascii=False), int(dry_run), now, now),
            )
            return int(cur.lastrowid)

    def get_draft(self, draft_id: int) -> DraftRow | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        return DraftRow.from_row(r) if r else None

    def last_draft(self, include_dry_run: bool = False) -> DraftRow | None:
        q = "SELECT * FROM drafts" + ("" if include_dry_run else " WHERE dry_run=0")
        with self._conn() as c:
            r = c.execute(q + " ORDER BY id DESC LIMIT 1").fetchone()
        return DraftRow.from_row(r) if r else None

    def pending_drafts(self) -> list[DraftRow]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM drafts WHERE status='pending' AND dry_run=0 "
                             "ORDER BY id DESC").fetchall()
        return [DraftRow.from_row(r) for r in rows]

    def update_text(self, draft_id: int, text: str, char_count: int, issues: dict) -> None:
        with self._conn() as c:
            c.execute("UPDATE drafts SET post_text=?, char_count=?, issues_json=?, updated_at=? "
                      "WHERE id=? AND status IN ('pending','failed')",
                      (text, char_count, json.dumps(issues, ensure_ascii=False), _now(),
                       draft_id))

    def update_image(self, draft_id: int, image_path: str, html_path: str,
                     issues: dict) -> None:
        with self._conn() as c:
            c.execute("UPDATE drafts SET image_path=?, html_path=?, issues_json=?, "
                      "image_version=image_version+1, updated_at=? WHERE id=?",
                      (image_path, html_path, json.dumps(issues, ensure_ascii=False), _now(),
                       draft_id))

    def schedule(self, draft_id: int, visibility: str, publish_at: str) -> bool:
        """Approve for later: pending|failed -> scheduled at `publish_at` (ISO, tz-aware)."""
        with self._conn() as c:
            cur = c.execute(
                "UPDATE drafts SET status='scheduled', visibility=?, publish_at=?, error=NULL, "
                "updated_at=? WHERE id=? AND status IN ('pending','failed') AND dry_run=0",
                (visibility, publish_at, _now(), draft_id))
            return cur.rowcount == 1

    def due_scheduled(self, now_iso: str) -> list[DraftRow]:
        """Scheduled drafts whose publish_at <= now (tz-aware ISO strings, any offset)."""
        now = datetime.fromisoformat(now_iso)
        return [row for row in self.scheduled_drafts()
                if row.publish_at and datetime.fromisoformat(row.publish_at) <= now]

    def scheduled_drafts(self) -> list[DraftRow]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM drafts WHERE status='scheduled' ORDER BY publish_at"
                             ).fetchall()
        return [DraftRow.from_row(r) for r in rows]

    def claim_scheduled(self, draft_id: int) -> bool:
        """scheduled -> approved (publishing). False if cancelled or already claimed."""
        with self._conn() as c:
            cur = c.execute("UPDATE drafts SET status='approved', updated_at=? "
                            "WHERE id=? AND status='scheduled'", (_now(), draft_id))
            return cur.rowcount == 1

    def claim_for_publish(self, draft_id: int, visibility: str) -> bool:
        """Atomically move pending|failed -> approved. False if someone already did."""
        with self._conn() as c:
            cur = c.execute(
                "UPDATE drafts SET status='approved', visibility=?, error=NULL, updated_at=? "
                "WHERE id=? AND status IN ('pending','failed') AND dry_run=0",
                (visibility, _now(), draft_id))
            return cur.rowcount == 1

    def mark_posted(self, draft_id: int, post_urn: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE drafts SET status='posted', posted_urn=?, posted_at=?, "
                      "updated_at=? WHERE id=?", (post_urn, _now(), _now(), draft_id))

    def mark_failed(self, draft_id: int, error: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE drafts SET status='failed', error=?, updated_at=? WHERE id=?",
                      (error[:1000], _now(), draft_id))

    def reject(self, draft_id: int) -> bool:
        with self._conn() as c:
            cur = c.execute("UPDATE drafts SET status='rejected', updated_at=? "
                            "WHERE id=? AND status IN ('pending','scheduled','failed')",
                            (_now(), draft_id))
            return cur.rowcount == 1

    def status_counts(self) -> dict[str, int]:
        with self._conn() as c:
            rows = c.execute("SELECT status, COUNT(*) n FROM drafts WHERE dry_run=0 "
                             "GROUP BY status").fetchall()
        return {r["status"]: r["n"] for r in rows}

    # ---- topics ----------------------------------------------------------------
    def add_topic(self, slug: str, title: str | None = None) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO topics (slug, title, used_at) VALUES (?,?,?)",
                      (slug, title, _now()))

    def recent_topics(self, days: int = 30) -> list[str]:
        """Posted topics plus live (pending/approved) drafts from the last `days` days."""
        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with self._conn() as c:
            a = c.execute("SELECT slug FROM topics WHERE used_at >= ?", (since,)).fetchall()
            b = c.execute("SELECT topic_slug FROM drafts WHERE created_at >= ? AND dry_run=0 "
                          "AND status IN ('pending','scheduled','approved')", (since,)).fetchall()
        seen: list[str] = []
        for r in [*a, *b]:
            if r[0] and r[0] not in seen:
                seen.append(r[0])
        return seen
