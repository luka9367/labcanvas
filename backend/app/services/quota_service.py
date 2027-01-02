"""Daily usage quota for hosted deployments.

Credit rule (per succeeded run):
  - ``model_channel=cloud`` (Zhipu GLM-4-Flash / CogView-3-Flash): 1 credit
  - ``model_channel=local`` (Ollama / Cherry Studio AMD gateway): 0 credits
  - ``model_channel=custom`` (user-supplied BYOK endpoint): 0 credits
Free tier 5/day, Pro ¥29/month 20/day, author unlimited.
"""

from __future__ import annotations

from typing import Any, Optional

from app.services.membership_store import (
    MembershipStore,
    QuotaExceededError,
    TIER_LABELS,
    get_membership_store,
    tier_limit,
)
from app.services.run_store import RunStore


def credits_for_payload(payload: dict[str, Any]) -> int:
    channel = str(payload.get("model_channel") or "cloud")
    return 0 if channel in ("local", "custom") else 1


class QuotaService:
    def __init__(self, membership: MembershipStore, runs: RunStore):
        self.membership = membership
        self.runs = runs

    def ensure_quota(self, client_id: str, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Raise QuotaExceededError when the daily limit is already spent.

        Zero-credit channels (local / custom BYOK) are never blocked.
        """
        if payload is not None and credits_for_payload(payload) == 0:
            return self.status(client_id)
        tier = self.membership.get_tier(client_id)
        limit = tier_limit(tier)
        used = self.runs.usage_today(client_id)
        if limit is not None and used >= limit:
            raise QuotaExceededError({
                "code": "quota_exceeded",
                "message": f"今日额度已用尽（{used}/{limit}）。升级 Pro 会员每天可用 {tier_limit('pro')} 次，或改用本地/自定义模型通道（不计费）。",
                "tier": tier,
                "tier_label": TIER_LABELS[tier],
                "limit": limit,
                "used_today": used,
                "reset_at": self.membership.next_reset(),
            })
        return self.status(client_id)

    def status(self, client_id: str) -> dict[str, Any]:
        tier = self.membership.get_tier(client_id)
        limit = tier_limit(tier)
        used = self.runs.usage_today(client_id)
        remaining = None if limit is None else max(0, limit - used)
        return {
            "client_id": client_id,
            "tier": tier,
            "tier_label": TIER_LABELS[tier],
            "limit": limit,
            "used_today": used,
            "remaining": remaining,
            "reset_at": self.membership.next_reset(),
            "credit_rule": {
                "cloud": 1,
                "local": 0,
                "custom": 0,
                "pro_price_cny_month": 29,
            },
        }


_quota_service: Optional[QuotaService] = None


def get_quota_service() -> QuotaService:
    global _quota_service
    if _quota_service is None:
        _quota_service = QuotaService(get_membership_store(), RunStore())
    return _quota_service


def reset_quota_service_for_tests() -> None:
    global _quota_service
    _quota_service = None
