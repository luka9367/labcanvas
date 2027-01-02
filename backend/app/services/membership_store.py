"""Membership tiers and per-client daily quota, backed by SQLite.

Tiers: ``free`` (default), ``pro``, ``author``. The author is identified via
the ``LABCANVAS_AUTHOR_CLIENT_IDS`` environment variable and always unlimited.
Limits are product-side cost control for hosted deployments — Zhipu's free
models themselves are unmetered but concurrency-limited upstream.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from app.core.config import DATA_DIR

TIERS = ("free", "pro", "author")
TIER_LABELS = {"free": "免费版", "pro": "Pro 会员", "author": "作者通道"}


def default_free_limit() -> int:
    return int(os.environ.get("LABCANVAS_QUOTA_FREE", "5"))


def default_pro_limit() -> int:
    return int(os.environ.get("LABCANVAS_QUOTA_PRO", "20"))


class QuotaExceededError(RuntimeError):
    """Raised at run creation when the client's daily quota is exhausted."""

    def __init__(self, payload: dict[str, Any]):
        super().__init__(payload.get("message") or "今日额度已用尽")
        self.payload = payload


def author_client_ids() -> set[str]:
    raw = os.environ.get("LABCANVAS_AUTHOR_CLIENT_IDS", "")
    return {item.strip() for item in raw.split(",") if item.strip()}


def tier_limit(tier: str) -> Optional[int]:
    if tier == "pro":
        return default_pro_limit()
    if tier == "author":
        return None
    return default_free_limit()


class MembershipStore:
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
                CREATE TABLE IF NOT EXISTS memberships (
                    client_id TEXT PRIMARY KEY,
                    tier TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.commit()
        finally:
            conn.close()

    def get_tier(self, client_id: str) -> str:
        if client_id in author_client_ids():
            return "author"
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT tier FROM memberships WHERE client_id = ?", (client_id,)
            ).fetchone()
        finally:
            conn.close()
        if row is not None and row["tier"] in TIERS:
            return row["tier"]
        return "free"

    def set_tier(self, client_id: str, tier: str) -> dict[str, Any]:
        if tier not in TIERS:
            raise ValueError(f"Unknown tier: {tier}")
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO memberships (client_id, tier, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(client_id) DO UPDATE SET
                    tier = excluded.tier, updated_at = excluded.updated_at
                """,
                (
                    client_id,
                    tier,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return {"client_id": client_id, "tier": tier, "label": TIER_LABELS[tier]}

    def next_reset(self) -> str:
        """Next UTC midnight — quota resets then (desktop users are CN-based; documented)."""
        now = datetime.now(timezone.utc)
        tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return tomorrow.isoformat()


_membership_store: Optional[MembershipStore] = None


def get_membership_store() -> MembershipStore:
    global _membership_store
    if _membership_store is None:
        _membership_store = MembershipStore()
    return _membership_store


def reset_membership_store_for_tests() -> None:
    global _membership_store
    _membership_store = None
