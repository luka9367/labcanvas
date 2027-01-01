"""Persistent per-provider daily budgets backed by SQLite.

Daily usage is derived from the existing immutable ``model_calls`` ledger, so
budget enforcement cannot drift from the audit log. Policies are stored in
``gateway_budgets`` and survive process restarts.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from app.core.config import DATA_DIR


class GatewayBudgetExceeded(RuntimeError):
    """Raised when a provider's daily call or token budget is exhausted."""


DEFAULT_DAILY_CALL_LIMIT = 1000
DEFAULT_DAILY_TOKEN_LIMIT = 5_000_000


class ModelBudgetStore:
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
                CREATE TABLE IF NOT EXISTS gateway_budgets (
                    provider TEXT PRIMARY KEY,
                    daily_call_limit INTEGER,
                    daily_token_limit INTEGER,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.commit()
        finally:
            conn.close()

    def get_policy(self, provider: str) -> dict[str, Any]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM gateway_budgets WHERE provider = ?", (provider,)
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return {
                "provider": provider,
                "daily_call_limit": DEFAULT_DAILY_CALL_LIMIT,
                "daily_token_limit": DEFAULT_DAILY_TOKEN_LIMIT,
                "custom": False,
                "updated_at": None,
            }
        return {
            "provider": provider,
            "daily_call_limit": row["daily_call_limit"],
            "daily_token_limit": row["daily_token_limit"],
            "custom": True,
            "updated_at": row["updated_at"],
        }

    def set_policy(
        self,
        provider: str,
        *,
        daily_call_limit: Optional[int],
        daily_token_limit: Optional[int],
    ) -> dict[str, Any]:
        for name, value in (("daily_call_limit", daily_call_limit), ("daily_token_limit", daily_token_limit)):
            if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
                raise ValueError(f"{name} must be a non-negative integer or null")
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO gateway_budgets (provider, daily_call_limit, daily_token_limit, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(provider) DO UPDATE SET
                    daily_call_limit = excluded.daily_call_limit,
                    daily_token_limit = excluded.daily_token_limit,
                    updated_at = excluded.updated_at
                """,
                (
                    provider,
                    daily_call_limit,
                    daily_token_limit,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_policy(provider)

    def usage_today(self, provider: str) -> dict[str, Any]:
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT status, total_tokens FROM model_calls WHERE provider = ? AND created_at >= ?",
                (provider, start),
            ).fetchall()
        finally:
            conn.close()
        calls = len(rows)
        success = sum(1 for row in rows if row["status"] == "success")
        tokens = sum(int(row["total_tokens"] or 0) for row in rows)
        return {"calls": calls, "success_calls": success, "failed_calls": calls - success, "tokens": tokens}

    def check(self, provider: str) -> dict[str, Any]:
        """Raise GatewayBudgetExceeded before an outbound call if the daily budget is spent."""
        policy = self.get_policy(provider)
        usage = self.usage_today(provider)
        call_limit = policy["daily_call_limit"]
        token_limit = policy["daily_token_limit"]
        if call_limit is not None and usage["calls"] >= call_limit:
            raise GatewayBudgetExceeded(
                f"Provider '{provider}' 今日调用配额已用尽 ({usage['calls']}/{call_limit})"
            )
        if token_limit is not None and usage["tokens"] >= token_limit:
            raise GatewayBudgetExceeded(
                f"Provider '{provider}' 今日 token 配额已用尽 ({usage['tokens']}/{token_limit})"
            )
        return usage

    def status(self, providers: list[str]) -> dict[str, Any]:
        result = {}
        for provider in providers:
            policy = self.get_policy(provider)
            usage = self.usage_today(provider)
            call_limit = policy["daily_call_limit"]
            token_limit = policy["daily_token_limit"]
            result[provider] = {
                **policy,
                "usage_today": usage,
                "remaining_calls": None if call_limit is None else max(0, call_limit - usage["calls"]),
                "remaining_tokens": None if token_limit is None else max(0, token_limit - usage["tokens"]),
                "exceeded": (call_limit is not None and usage["calls"] >= call_limit)
                or (token_limit is not None and usage["tokens"] >= token_limit),
            }
        return result


_budget_store: Optional[ModelBudgetStore] = None


def get_model_budget_store() -> ModelBudgetStore:
    global _budget_store
    if _budget_store is None:
        _budget_store = ModelBudgetStore()
    return _budget_store


def reset_model_budget_store_for_tests() -> None:
    global _budget_store
    _budget_store = None
