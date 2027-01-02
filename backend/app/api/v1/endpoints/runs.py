"""Durable run endpoints: idempotent creation, status, SSE event replay, cancel and retry."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Optional

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from sse_starlette.sse import EventSourceResponse

from app.schemas.generate import GenerateRequest
from app.services.membership_store import QuotaExceededError
from app.services.quota_service import get_quota_service
from app.services.run_manager import get_run_manager
from app.services.run_store import TERMINAL_STATUSES

router = APIRouter()
manager = get_run_manager()


def _public_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": run["id"],
        "status": run["status"],
        "prompt": run["prompt"],
        "mode": run["mode"],
        "model_channel": (run.get("payload") or {}).get("model_channel") or "cloud",
        "result": run.get("result"),
        "error_code": run.get("error_code"),
        "error_message": run.get("error_message"),
        "retry_of": run.get("retry_of"),
        "created_at": run.get("created_at"),
        "started_at": run.get("started_at"),
        "ended_at": run.get("ended_at"),
        "updated_at": run.get("updated_at"),
    }


def _parse_last_event_id(value: Optional[str]) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


@router.post("", status_code=202)
async def create_run(
    request: GenerateRequest,
    response: Response,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
):
    """Create a durable run and start executing it in the background."""
    payload = request.model_dump()
    key = (idempotency_key or "").strip()[:128] or None
    cid = (client_id or "").strip()[:64] or None
    try:
        get_quota_service().ensure_quota(cid or "anonymous", payload)
        run, created = manager.create_run(payload, idempotency_key=key, client_id=cid)
    except QuotaExceededError as exc:
        response.status_code = 402
        return {"success": False, "error": exc.payload}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if created:
        manager.launch(run["id"])
    response.status_code = 202 if created else 200
    return {"success": True, "created": created, "run": _public_run(run)}


@router.get("")
async def list_runs(limit: int = Query(20, ge=1, le=100), status: Optional[str] = None):
    return {
        "success": True,
        "runs": [_public_run(run) for run in manager.store.list_runs(limit=limit, status=status)],
    }


@router.get("/{run_id}")
async def get_run(run_id: str):
    run = manager.store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    data = _public_run(run)
    data["events_max_seq"] = manager.store.max_seq(run_id)
    return {"success": True, "run": data}


@router.get("/{run_id}/events")
async def run_events(
    run_id: str,
    request: Request,
    after: int = Query(0, ge=0),
    last_event_id: Optional[str] = Header(default=None, alias="Last-Event-ID"),
):
    run = manager.store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    cursor = max(after, _parse_last_event_id(last_event_id))

    async def event_generator():
        nonlocal cursor
        while True:
            if await request.is_disconnected():
                break
            events = manager.store.list_events(run_id, cursor)
            for seq, data in events:
                cursor = seq
                yield {"id": str(seq), "data": json.dumps(data, ensure_ascii=False)}
            current = manager.store.get_run(run_id)
            if current is None:
                break
            if current["status"] in TERMINAL_STATUSES and not manager.store.list_events(run_id, cursor):
                break
            await asyncio.sleep(0.25)

    return EventSourceResponse(event_generator(), ping=10)


@router.post("/{run_id}/cancel")
async def cancel_run(run_id: str):
    run = await manager.cancel(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"success": True, "run": _public_run(run)}


@router.post("/{run_id}/retry", status_code=202)
async def retry_run(
    run_id: str,
    response: Response,
    client_id: Optional[str] = Header(default=None, alias="X-Client-Id"),
):
    previous = manager.store.get_run(run_id)
    if previous is None:
        raise HTTPException(status_code=404, detail="Run not found")
    if previous["status"] in ("queued", "running"):
        raise HTTPException(status_code=409, detail="Run is still active")
    cid = (client_id or "").strip()[:64] or previous.get("client_id")
    try:
        get_quota_service().ensure_quota(cid or "anonymous", previous["payload"])
    except QuotaExceededError as exc:
        response.status_code = 402
        return {"success": False, "error": exc.payload}
    run, created = manager.retry(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    if created:
        manager.launch(run["id"])
    response.status_code = 202
    return {"success": True, "run": _public_run(run)}
