"""Settings endpoints."""

import time

import httpx
from fastapi import APIRouter, HTTPException

from app.schemas.settings import (
    Settings,
    SettingsResponse,
    SettingsUpdateRequest,
    SettingsTestRequest,
)
from app.services.settings_service import DEFAULT_SETTINGS, load_settings, save_settings

router = APIRouter()
SECRET_FIELDS = ("llm_api_key", "image_api_key", "vision_api_key", "mineru_token")


def _mask(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 4:
        return "****"
    return "*" * 8 + value[-4:]


def _response_from_raw(current: dict) -> SettingsResponse:
    masked = dict(current)
    for key in SECRET_FIELDS:
        masked[key] = _mask(str(masked.get(key) or ""))
    return SettingsResponse(
        success=True,
        settings=Settings(**masked),
        api_key_configured=bool(str(current.get("llm_api_key") or "").strip()),
        image_key_configured=bool(str(current.get("image_api_key") or "").strip()),
    )


@router.get("", response_model=SettingsResponse)
async def get_settings():
    """Get current settings with sensitive values masked."""
    try:
        return _response_from_raw(load_settings())
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("", response_model=SettingsResponse)
async def update_settings(request: SettingsUpdateRequest):
    """Update settings and return the masked view."""
    try:
        current = load_settings()
        update_dict = request.model_dump(exclude_unset=True)

        # Masked placeholders sent back by the UI must never overwrite a real key.
        for key in SECRET_FIELDS:
            value = update_dict.get(key)
            if value is None:
                continue
            value = value.strip()
            if value.startswith("*"):
                update_dict.pop(key)
            elif value == "":
                update_dict[key] = ""

        current.update(update_dict)
        save_settings(current)
        return _response_from_raw(load_settings())
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/test")
async def test_connection(request: SettingsTestRequest):
    """Check that the configured (or supplied) Zhipu key can reach the model API."""
    current = load_settings()
    key = (request.llm_api_key or "").strip()
    if key.startswith("*"):
        key = ""
    if not key:
        key = str(current.get("llm_api_key") or "").strip()
    if not key:
        return {"success": False, "message": "请先填写并保存 API Key"}

    base = str(current.get("llm_base_url") or DEFAULT_SETTINGS["llm_base_url"]).rstrip("/")
    model = str(current.get("llm_model") or "glm-4-flash")
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": "Reply with OK only."}],
                    "max_tokens": 8,
                    "temperature": 0,
                },
            )
        latency = int((time.perf_counter() - started) * 1000)
        if response.status_code == 200:
            return {"success": True, "message": "连接成功，模型可用", "latency_ms": latency}
        detail = ""
        try:
            payload = response.json()
            detail = (
                payload.get("error", {}).get("message")
                or payload.get("message")
                or payload.get("msg")
                or ""
            )
        except Exception:
            detail = ""
        if response.status_code in (401, 403):
            msg = "API Key 无效或已过期，请检查后重试"
        elif response.status_code == 429:
            msg = "请求过于频繁或额度不足，请稍后重试"
        else:
            msg = f"模型服务返回错误（HTTP {response.status_code}）"
        return {
            "success": False,
            "message": f"{msg}{('：' + detail[:120]) if detail else ''}",
            "status_code": response.status_code,
        }
    except httpx.TimeoutException:
        return {"success": False, "message": "连接超时，请检查网络或稍后重试"}
    except httpx.HTTPError:
        return {"success": False, "message": "无法连接到模型服务，请检查网络后重试"}


@router.get("/models")
async def get_available_models():
    """Get list of available models."""
    return {
        "text_models": [
            {"id": "glm-4-flash", "name": "GLM-4-Flash", "description": "智谱免费文本模型"},
            {"id": "glm-4", "name": "GLM-4", "description": "智谱旗舰文本模型"},
            {"id": "glm-4v-flash", "name": "GLM-4V-Flash", "description": "智谱免费视觉模型"},
        ],
        "image_models": [
            {"id": "cogview-3-flash", "name": "CogView-3-Flash", "description": "智谱免费图像生成"},
            {"id": "cogview-3", "name": "CogView-3", "description": "智谱图像生成"},
        ],
    }
