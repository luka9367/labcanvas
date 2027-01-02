"""SQLite-backed durable run store.

Stores runs and an append-only run_events log. SQLite + WAL keeps the default
single-node deployment dependency-free while giving us transactions, crash
recovery, idempotency and SSE replay. The same port can later be backed by
PostgreSQL without touching the run manager or API layer.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from app.core.config import DATA_DIR

TERMINAL_STATUSES = {"succeeded", "failed", "canceled", "interrupted"}
ACTIVE_STATUSES = ("queued", "running")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class RunStore:
    def __init__(self, db_path: str | os.PathLike[str] | None = None):
        path = db_path or os.environ.get("LABCANVAS_RUNS_DB") or str(Path(DATA_DIR) / "runs.db")
        self.db_path = str(path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=20)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    idempotency_key TEXT,
                    retry_of TEXT,
                    result_json TEXT,
                    error_code TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    ended_at TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_runs_idempotency
                    ON runs(idempotency_key) WHERE idempotency_key IS NOT NULL;
                CREATE INDEX IF NOT EXISTS idx_runs_created
                    ON runs(created_at DESC);
                CREATE TABLE IF NOT EXISTS run_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                    seq INTEGER NOT NULL,
                    data TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE (run_id, seq)
                );
                CREATE INDEX IF NOT EXISTS idx_run_events_run_seq
                    ON run_events (run_id, seq);
                """
            )
            self._ensure_column(conn, "runs", "client_id", "TEXT")
            self._ensure_column(conn, "runs", "credits", "INTEGER NOT NULL DEFAULT 0")
            conn.commit()

    @staticmethod
    def _ensure_column(conn: sqlite3.Connection, table: str, column: str, decl: str) -> None:
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")

    @staticmethod
    def _row_to_run(row: sqlite3.Row) -> dict[str, Any]:
        run = dict(row)
        run["payload"] = json.loads(run.pop("payload_json"))
        result_json = run.pop("result_json", None)
        run["result"] = json.loads(result_json) if result_json else None
        return run

    def create_run(
        self,
        payload: dict[str, Any],
        payload_hash: str,
        idempotency_key: Optional[str] = None,
        retry_of: Optional[str] = None,
        client_id: Optional[str] = None,
    ) -> tuple[dict[str, Any], bool]:
        """Create a queued run, or return the existing run for the same idempotency key."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if idempotency_key:
                    row = conn.execute(
                        "SELECT * FROM runs WHERE idempotency_key = ?", (idempotency_key,)
                    ).fetchone()
                    if row is not None:
                        existing = self._row_to_run(row)
                        conn.rollback()
                        if existing["payload_hash"] != payload_hash:
                            raise ValueError("Idempotency-Key was already used with a different request payload")
                        return existing, False
                run_id = str(uuid.uuid4())
                now = utcnow()
                conn.execute(
                    """
                    INSERT INTO runs (
                        id, status, prompt, mode, payload_json, payload_hash,
                        idempotency_key, retry_of, client_id, created_at, updated_at
                    ) VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        str(payload.get("prompt") or ""),
                        str(payload.get("mode") or "auto"),
                        _json_dumps(payload),
                        payload_hash,
                        idempotency_key,
                        retry_of,
                        client_id,
                        now,
                        now,
                    ),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row), True

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row) if row is not None else None

    def list_runs(self, limit: int = 20, status: Optional[str] = None) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 100))
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM runs WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
            return [self._row_to_run(row) for row in rows]

    def update_run(self, run_id: str, **fields: Any) -> Optional[dict[str, Any]]:
        allowed = {
            "status", "result_json", "error_code", "error_message",
            "started_at", "ended_at", "updated_at",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return self.get_run(run_id)
        updates["updated_at"] = updates.get("updated_at") or utcnow()
        assignments = ", ".join(f"{key} = ?" for key in updates)
        params = [*updates.values(), run_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE runs SET {assignments} WHERE id = ?", params)
            conn.commit()
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row) if row is not None else None

    def charge_run(self, run_id: str, credits: int) -> None:
        """Record consumed credits on a succeeded run (quota accounting is success-based)."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE runs SET credits = ?, updated_at = ? WHERE id = ?",
                (int(credits), utcnow(), run_id),
            )
            conn.commit()

    def usage_today(self, client_id: str) -> int:
        """Sum credits of succeeded runs for this client since UTC midnight."""
        day_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        ).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(credits), 0) AS used FROM runs "
                "WHERE client_id = ? AND status = 'succeeded' AND created_at >= ?",
                (client_id, day_start),
            ).fetchone()
            return int(row["used"]) if row is not None else 0

    def append_event(self, run_id: str, data: dict[str, Any]) -> int:
        now = utcnow()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM run_events WHERE run_id = ?",
                    (run_id,),
                ).fetchone()
                seq = int(row["max_seq"]) + 1
                conn.execute(
                    "INSERT INTO run_events (run_id, seq, data, created_at) VALUES (?, ?, ?, ?)",
                    (run_id, seq, _json_dumps(data), now),
                )
                conn.commit()
                return seq
            except Exception:
                conn.rollback()
                raise

    def list_events(self, run_id: str, after_seq: int = 0) -> list[tuple[int, dict[str, Any]]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT seq, data FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq ASC",
                (run_id, int(after_seq)),
            ).fetchall()
            return [(int(row["seq"]), json.loads(row["data"])) for row in rows]

    def max_seq(self, run_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM run_events WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            return int(row["max_seq"])

    def recover_interrupted(self) -> int:
        """Mark runs left queued/running by a previous process as interrupted."""
        now = utcnow()
        recovered = 0
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                rows = conn.execute(
                    "SELECT id FROM runs WHERE status IN ('queued', 'running')"
                ).fetchall()
                for row in rows:
                    run_id = row["id"]
                    seq_row = conn.execute(
                        "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM run_events WHERE run_id = ?",
                        (run_id,),
                    ).fetchone()
                    seq = int(seq_row["max_seq"]) + 1
                    event = {
                        "step": "error",
                        "message": "服务重启导致任务中断，请重试",
                        "code": "server_restart",
                    }
                    conn.execute(
                        "INSERT INTO run_events (run_id, seq, data, created_at) VALUES (?, ?, ?, ?)",
                        (run_id, seq, _json_dumps(event), now),
                    )
                    conn.execute(
                        """
                        UPDATE runs
                        SET status = 'interrupted', error_code = 'server_restart',
                            error_message = ?, ended_at = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        ("服务重启导致任务中断，请重试", now, now, run_id),
                    )
                    recovered += 1
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return recovered
