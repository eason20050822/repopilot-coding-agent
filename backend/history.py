"""Append-only local event history and patch decisions. Single-server SQLite."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .graph.types import Event

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, case_id TEXT, created_at TEXT NOT NULL,
    status TEXT NOT NULL, report TEXT
);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT REFERENCES runs(id), seq INTEGER, payload TEXT NOT NULL,
    PRIMARY KEY(run_id, seq)
);
CREATE TABLE IF NOT EXISTS patches (
    run_id TEXT REFERENCES runs(id), attempt INTEGER, diff TEXT NOT NULL, decision TEXT,
    outcome TEXT, PRIMARY KEY(run_id, attempt)
);
CREATE INDEX IF NOT EXISTS ix_runs_created ON runs(created_at DESC);
"""


class History:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.open() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)

    @contextmanager
    def open(self):
        with closing(sqlite3.connect(self.path, timeout=8)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def recover(self) -> None:
        """A single local worker cannot resume an in-memory workspace after exit."""
        with self.open() as db:
            pending = db.execute("SELECT id FROM runs WHERE status IN ('running','waiting')")
            for row in pending.fetchall():
                self._interrupt_patches(db, row["id"])
            db.execute("UPDATE runs SET status='error' WHERE status IN ('running','waiting')")

    @staticmethod
    def _interrupt_patches(db: sqlite3.Connection, uid: str) -> None:
        # Approval (including automatic approval) is durable before apply.
        # A missing final report cannot establish a successful verification
        # or rollback. Keep any outcome that was already committed.
        db.execute(
            """UPDATE patches SET
                 outcome=CASE WHEN decision IN ('approved','auto') THEN 'interrupted'
                              ELSE 'not_applied' END,
                 decision=COALESCE(decision,'interrupted')
               WHERE run_id=? AND outcome IS NULL""",
            (uid,),
        )

    def create(self, uid: str, title: str, case_id: str | None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self.open() as db:
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?,'running',NULL)", (uid, title, case_id, now)
            )

    def record_lines(self, uid: str, lines: list[Event]) -> None:
        """Commit plain log lines together, preserving an SSE row for every sequence number."""
        if not lines:
            return
        if any(line.kind != "line" or line.data for line in lines):
            raise ValueError("Only plain log lines may bypass the audit handlers")
        rows = [(uid, line.seq, line.model_dump_json()) for line in lines]
        with self.open() as db:
            db.executemany("INSERT INTO events VALUES(?,?,?)", rows)

    def record(self, uid: str, event: Event) -> None:
        with self.open() as db:
            db.execute(
                "INSERT INTO events VALUES(?,?,?)", (uid, event.seq, event.model_dump_json())
            )
            if event.kind == "approval":
                db.execute("UPDATE runs SET status='waiting' WHERE id=?", (uid,))
            if diff := event.data.get("diff"):
                db.execute(
                    "INSERT INTO patches VALUES(?,?,?,NULL,NULL)", (uid, event.attempt, diff)
                )
            if event.data.get("rolled_back") is True:
                # Commit confirmed rollbacks with their event, even when a
                # later approval is interrupted before a report can be saved.
                db.execute(
                    "UPDATE patches SET outcome='rolled_back' WHERE run_id=? AND attempt=?",
                    (uid, event.attempt),
                )
            if event.kind == "result":
                report = event.data["report"]
                db.execute(
                    "UPDATE runs SET status=?, report=? WHERE id=?",
                    (report["status"], json.dumps(report, ensure_ascii=False), uid),
                )
                for attempt in report["attempts"]:
                    outcome = (
                        "passed"
                        if attempt["passed"]
                        else "rolled_back"
                        if attempt["rolled_back"]
                        else "not_applied"
                    )
                    db.execute(
                        "UPDATE patches SET outcome=? WHERE run_id=? AND attempt=?",
                        (outcome, uid, attempt["number"]),
                    )
                if report["status"] in {"error", "cancelled"}:
                    self._interrupt_patches(db, uid)

    def decision(self, uid: str, attempt: int, decision: str) -> None:
        with self.open() as db:
            db.execute(
                "UPDATE patches SET decision=? WHERE run_id=? AND attempt=?",
                (decision, uid, attempt),
            )
            db.execute("UPDATE runs SET status='running' WHERE id=? AND status='waiting'", (uid,))

    def recent(self, limit: int = 30) -> list[dict]:
        with self.open() as db:
            rows = db.execute(
                "SELECT id,title,case_id,created_at,status FROM runs "
                "ORDER BY created_at DESC LIMIT ?",
                (limit,),
            )
            return [dict(row) for row in rows]

    def get(self, uid: str) -> dict | None:
        with self.open() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (uid,)).fetchone()
            if row is None:
                return None
            return {
                **dict(row),
                "report": json.loads(row["report"]) if row["report"] else None,
                "patches": [
                    dict(p)
                    for p in db.execute(
                        "SELECT attempt,diff,decision,outcome FROM patches WHERE run_id=? "
                        "ORDER BY attempt",
                        (uid,),
                    )
                ],
            }

    def read(self, uid: str, after: int = 0) -> tuple[str, list[tuple[int, str]]]:
        with self.open() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT status FROM runs WHERE id=?", (uid,)).fetchone()
            if row is None:
                raise KeyError(uid)
            events = db.execute(
                "SELECT seq,payload FROM events WHERE run_id=? AND seq>? ORDER BY seq", (uid, after)
            )
            return row[0], [(r[0], r[1]) for r in events]
