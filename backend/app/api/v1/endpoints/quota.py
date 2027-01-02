"""Quota and membership endpoints for hosted deployments."""

from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.services.membership_store import TIERS, get_membership_store
from app.services.quota_service import get_quota_service

router = APIRouter()


class MembershipUpdate(BaseModel):
    client_id: str
    tier: str


@router.get("")
async def get_quota(client_id: Optional[str] = Header(default=None, alias="X-Client-Id")):
    cid = (client_id or "").strip()[:64] or "anonymous"
    return {"success": True, **get_quota_service().status(cid)}


@router.put("/membership")
async def set_membership(
    payload: MembershipUpdate,
    admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
):
    """Grant a tier to a client id. Requires the admin token env to be configured."""
    expected = os.environ.get("LABCANVAS_ADMIN_TOKEN", "")
    if not expected or (admin_token or "") != expected:
        raise HTTPException(status_code=403, detail="需要管理员令牌（LABCANVAS_ADMIN_TOKEN）")
    if payload.tier not in TIERS:
        raise HTTPException(status_code=422, detail=f"Unknown tier: {payload.tier}")
    cid = payload.client_id.strip()[:64]
    if not cid:
        raise HTTPException(status_code=422, detail="client_id is required")
    policy = get_membership_store().set_tier(cid, payload.tier)
    return {"success": True, "membership": policy, "quota": get_quota_service().status(cid)}
