"""Model management endpoints."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services.gateway_router import get_provider_router
from app.services.model_budget_store import get_model_budget_store
from app.services.model_gateway import get_model_gateway
from app.services.model_usage_store import get_model_usage_store

router = APIRouter()


class BudgetUpdate(BaseModel):
    daily_call_limit: Optional[int] = None
    daily_token_limit: Optional[int] = None


@router.get("")
async def list_models():
    """List all available free models."""
    return {
        "success": True,
        "models": {
            "text": [
                {
                    "id": "glm-4-flash",
                    "name": "GLM-4-Flash",
                    "provider": "zhipu",
                    "description": "智谱AI免费文本模型，适合日常对话和文本生成",
                    "features": ["chat", "json_mode"],
                    "max_tokens": 128000,
                    "free": True,
                },
                {
                    "id": "glm-4v-flash",
                    "name": "GLM-4V-Flash",
                    "provider": "zhipu",
                    "description": "智谱AI免费视觉模型，支持图像理解",
                    "features": ["vision", "chat"],
                    "max_tokens": 8000,
                    "free": True,
                },
            ],
            "image": [
                {
                    "id": "cogview-3-flash",
                    "name": "CogView-3-Flash",
                    "provider": "zhipu",
                    "description": "智谱AI免费图像生成模型",
                    "features": ["text_to_image"],
                    "sizes": ["1024x1024", "768x1344", "1344x768"],
                    "free": True,
                },
            ],
        },
    }


@router.get("/providers")
async def list_providers():
    """Provider registry, active failover chain and per-provider readiness."""
    status = get_provider_router().status()
    return {"success": True, **status}


@router.get("/budget")
async def gateway_budget():
    """Persistent daily call/token budgets and today's usage."""
    router = get_provider_router()
    return {"success": True, "budgets": get_model_budget_store().status(list(router.chain))}


@router.put("/budget/{provider}")
async def update_gateway_budget(provider: str, payload: BudgetUpdate):
    """Update a provider's persistent daily budget (null means unlimited)."""
    router = get_provider_router()
    if provider not in router.KNOWN:
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider}")
    try:
        policy = get_model_budget_store().set_policy(
            provider,
            daily_call_limit=payload.daily_call_limit,
            daily_token_limit=payload.daily_token_limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"success": True, "policy": policy}


@router.get("/health")
async def gateway_health():
    """Circuit breaker, concurrency limits, providers, budgets and 24h usage summary."""
    return {"success": True, **get_model_gateway().status()}


@router.get("/usage")
async def model_usage(hours: float = Query(24, ge=1, le=168)):
    """Recent outbound model usage ledger summary."""
    return {"success": True, "summary": get_model_usage_store().summary(hours)}
