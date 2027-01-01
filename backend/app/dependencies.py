"""FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends

from app.services.model_gateway import ModelGateway, get_model_gateway
from app.services.settings_service import SettingsService


async def get_llm_service() -> ModelGateway:
    """Return the single model gateway used by all pipelines and endpoints."""
    return get_model_gateway()


async def get_settings_service() -> SettingsService:
    return SettingsService()


LLMServiceDep = Annotated[ModelGateway, Depends(get_llm_service)]
SettingsServiceDep = Annotated[SettingsService, Depends(get_settings_service)]
