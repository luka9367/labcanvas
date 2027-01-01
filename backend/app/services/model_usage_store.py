"""SQLite usage ledger for outbound model calls."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from app.core.config import DATA_DIR


class ModelUsageStore:
    def __init__(self, db_path: str | os.PathLike[str] | None = None):
        path = db_path or os.environ.get("LABCANVAS_RUNS_DB") or str(Path(DATA_DIR) / "runs.db")
        self.db_path = str(path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=20)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS model_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT,
                    request_id TEXT,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 1,
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    error_code TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_model_calls_run ON model_calls (run_id);
                CREATE INDEX IF NOT EXISTS idx_model_calls_created ON model_calls (created_at DESC);
                """
            )
            conn.commit()
        finally:
            conn.close()

    def record(
        self,
        *,
        provider: str,
        model: str,
        endpoint: str,
        status: str,
        attempts: int = 1,
        latency_ms: int = 0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        error_code: Optional[str] = None,
        run_id: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO model_calls (
                    run_id, request_id, provider, model, endpoint, status,
                    attempts, latency_ms, prompt_tokens, completion_tokens,
                    total_tokens, error_code, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id, request_id, provider, model, endpoint, status,
                    int(attempts), int(latency_ms), int(prompt_tokens),
                    int(completion_tokens), int(total_tokens), error_code,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def by_run(self, run_id: str) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM model_calls WHERE run_id = ? ORDER BY id ASC LIMIT 100",
                (run_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def summary(self, hours: float = 24) -> dict[str, Any]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM model_calls WHERE created_at >= ? ORDER BY id DESC LIMIT 5000",
                (cutoff,),
            ).fetchall()
        finally:
            conn.close()
        calls = [dict(row) for row in rows]
        total = len(calls)
        success = sum(1 for item in calls if item["status"] == "success")
        failed = total - success
        return {
            "window_hours": hours,
            "total_calls": total,
            "success_calls": success,
            "failed_calls": failed,
            "total_tokens": sum(int(item["total_tokens"] or 0) for item in calls),
            "avg_latency_ms": round(sum(int(item["latency_ms"] or 0) for item in calls) / total, 1) if total else 0,
            "retry_calls": sum(max(0, int(item["attempts"] or 1) - 1) for item in calls),
            "by_model": {
                model: sum(1 for item in calls if item["model"] == model)
                for model in sorted({item["model"] for item in calls})
            },
            "by_provider": {
                provider: sum(1 for item in calls if item["provider"] == provider)
                for provider in sorted({item["provider"] for item in calls})
            },
        }


_usage_store: Optional[ModelUsageStore] = None


def get_model_usage_store() -> ModelUsageStore:
    global _usage_store
    if _usage_store is None:
        _usage_store = ModelUsageStore()
    return _usage_store


def reset_model_usage_store_for_tests() -> None:
    global _usage_store
    _usage_store = None
