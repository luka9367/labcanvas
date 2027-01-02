"""Per-run model channel routing: cloud gateway / local model source / custom BYOK.

Channels:
  - ``cloud``   → ModelGateway (Zhipu free models, billable quota)
  - ``local``   → OpenAI-compatible local source: Ollama or the Cherry Studio
                  unified gateway that fronts the AMD developer-program models
                  (DeepSeek / Qwen / MiniCPM) — free for the author, 0 credits
  - ``custom``  → user-supplied BYOK OpenAI-compatible endpoint, 0 credits
"""

from __future__ import annotations

import os
from typing import Any

from app.services.llm_service import LLMService
from app.services.model_gateway import get_model_gateway


class OpenAICompatibleService(LLMService):
    """LLMService pointed at an arbitrary OpenAI-compatible endpoint.

    ``allow_any_model`` bypasses the free-model guard: local gateways and BYOK
    endpoints are paid/managed by their operators, not by this server.
    """

    def __init__(self, *, base_url: str, api_key: str, text_model: str, image_model: str = ""):
        super().__init__()
        self._base_url_override = base_url.rstrip("/")
        self._api_key = api_key
        self._text_model = text_model
        self._image_model = image_model
        self.allow_any_model = True
        self.log_tag = f"[{base_url.split('//')[-1][:30]}]"

    @property
    def model(self) -> str:
        return self._text_model

    @model.setter
    def model(self, value: str | None) -> None:
        if value:
            self._text_model = value

    @property
    def image_model(self) -> str:
        return self._image_model or super().image_model

    @image_model.setter
    def image_model(self, value: str | None) -> None:
        if value:
            self._image_model = value

    def _require_api_key(self) -> str:
        return self._api_key

    def _require_image_api_key(self) -> str:
        return self._api_key


def _local_service() -> OpenAICompatibleService:
    return OpenAICompatibleService(
        base_url=os.environ.get("LABCANVAS_LOCAL_MODEL_URL", "http://127.0.0.1:23333/v1"),
        api_key=os.environ.get("LABCANVAS_LOCAL_MODEL_KEY", ""),
        text_model=os.environ.get("LABCANVAS_LOCAL_TEXT_MODEL", "minicpm"),
    )


def _custom_service() -> OpenAICompatibleService:
    base = os.environ.get("LABCANVAS_CUSTOM_BASE_URL", "").strip()
    if not base:
        raise ValueError(
            "自定义模型通道未配置：请设置 LABCANVAS_CUSTOM_BASE_URL / LABCANVAS_CUSTOM_API_KEY / LABCANVAS_CUSTOM_TEXT_MODEL"
        )
    return OpenAICompatibleService(
        base_url=base,
        api_key=os.environ.get("LABCANVAS_CUSTOM_API_KEY", ""),
        text_model=os.environ.get("LABCANVAS_CUSTOM_TEXT_MODEL", "gpt-4o-mini"),
        image_model=os.environ.get("LABCANVAS_CUSTOM_IMAGE_MODEL", ""),
    )


def resolve_channel_service(payload: dict[str, Any]) -> LLMService:
    """Pick the LLM service for a run payload; image generation is cloud-only."""
    channel = str(payload.get("model_channel") or "cloud").lower()
    mode = str(payload.get("mode") or "auto").lower()
    if mode == "generate" and channel != "cloud":
        # 图像生成依赖 CogView；本地/自定义通道的文生图不可用时强制走云（计费）。
        channel = "cloud"
    if channel == "local":
        return _local_service()
    if channel == "custom":
        return _custom_service()
    return get_model_gateway()
