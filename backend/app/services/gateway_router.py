"""Provider registry, ordered failover chain and request rewriting for Model Gateway."""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from typing import Any, Iterator, Optional

from app.services.llm_service import ZHIPU_DEFAULT_BASE_URL, ZHIPU_DEFAULT_IMAGE_MODEL, ZHIPU_DEFAULT_TEXT_MODEL
from app.services.model_budget_store import ModelBudgetStore, get_model_budget_store
from app.services.gateway_breaker import CircuitBreaker
from app.services.settings_service import load_settings


@dataclass(frozen=True)
class ProviderConfig:
    id: str
    name: str
    base_url: str
    text_model: str
    image_model: Optional[str]
    requires_key: bool
    supports_image: bool
    is_local: bool
    key: str = ""

    @property
    def ready(self) -> bool:
        return bool(self.base_url) and (not self.requires_key or bool(self.key))

    def public(self) -> dict[str, Any]:
        """Serializable status; never includes credentials."""
        return {
            "id": self.id,
            "name": self.name,
            "base_url": self.base_url,
            "text_model": self.text_model,
            "image_model": self.image_model,
            "requires_key": self.requires_key,
            "key_configured": bool(self.key),
            "supports_image": self.supports_image,
            "is_local": self.is_local,
            "ready": self.ready,
        }


@dataclass(frozen=True)
class Candidate:
    provider: str
    url: str
    body: dict[str, Any]
    headers: dict[str, str]
    config: ProviderConfig


class ProviderRouter:
    """Resolve provider endpoints and build an ordered candidate chain for each request."""

    KNOWN = ("zhipu", "openai_compatible", "ollama")
    SUFFIXES = ("/images/generations", "/chat/completions")

    def __init__(
        self,
        chain: Optional[str] = None,
        *,
        gateway: Any = None,
        budget_store: Optional[ModelBudgetStore] = None,
    ):
        raw = chain if chain is not None else os.environ.get("LABCANVAS_PROVIDER_CHAIN", "zhipu")
        cleaned = [item.strip() for item in raw.split(",") if item.strip() in self.KNOWN]
        self.chain: list[str] = list(dict.fromkeys(cleaned)) or ["zhipu"]
        self.gateway = gateway
        self.budget_store = budget_store or get_model_budget_store()
        self._breakers = {
            pid: CircuitBreaker(
                failure_threshold=int(os.environ.get("LABCANVAS_CB_FAILURES", "4")),
                cooldown_seconds=float(os.environ.get("LABCANVAS_CB_COOLDOWN", "30")),
            )
            for pid in self.KNOWN
        }
        self._sems = {
            (pid, "text"): asyncio.Semaphore(int(os.environ.get("LABCANVAS_TEXT_CONCURRENCY", "4")))
            for pid in self.KNOWN
        }
        self._sems.update({
            (pid, "image"): asyncio.Semaphore(int(os.environ.get("LABCANVAS_IMAGE_CONCURRENCY", "2")))
            for pid in self.KNOWN
        })

    def resolve(self, provider_id: str) -> ProviderConfig:
        if provider_id == "zhipu":
            settings = load_settings()
            return ProviderConfig(
                id="zhipu",
                name="智谱 AI",
                base_url=str(settings.get("llm_base_url") or ZHIPU_DEFAULT_BASE_URL).rstrip("/"),
                text_model=ZHIPU_DEFAULT_TEXT_MODEL,
                image_model=ZHIPU_DEFAULT_IMAGE_MODEL,
                requires_key=True,
                supports_image=True,
                is_local=False,
                key=str(settings.get("llm_api_key") or "").strip(),
            )
        if provider_id == "openai_compatible":
            return ProviderConfig(
                id="openai_compatible",
                name="OpenAI-Compatible",
                base_url=os.environ.get("LABCANVAS_OPENAI_BASE_URL", "").rstrip("/"),
                text_model=os.environ.get("LABCANVAS_OPENAI_TEXT_MODEL", "gpt-4o-mini"),
                image_model=os.environ.get("LABCANVAS_OPENAI_IMAGE_MODEL") or None,
                requires_key=True,
                supports_image=bool(os.environ.get("LABCANVAS_OPENAI_IMAGE_MODEL")),
                is_local=False,
                key=os.environ.get("LABCANVAS_OPENAI_API_KEY", "").strip(),
            )
        if provider_id == "ollama":
            return ProviderConfig(
                id="ollama",
                name="Ollama Local",
                base_url=os.environ.get("LABCANVAS_OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/"),
                text_model=os.environ.get("LABCANVAS_OLLAMA_TEXT_MODEL", "qwen3.5:2b"),
                image_model=None,
                requires_key=False,
                supports_image=False,
                is_local=True,
            )
        raise ValueError(f"Unknown provider: {provider_id}")

    def breaker_for(self, provider_id: str) -> CircuitBreaker:
        if self.gateway is not None and provider_id == self.chain[0]:
            return self.gateway.breaker
        return self._breakers[provider_id]

    def semaphore_for(self, provider_id: str, channel: str):
        if self.gateway is not None and provider_id == self.chain[0]:
            return self.gateway._sems[channel]
        return self._sems[(provider_id, channel)]

    def provider_for_url(self, url: str) -> str:
        for pid in self.KNOWN:
            cfg = self.resolve(pid)
            if cfg.base_url and url.startswith(cfg.base_url):
                return pid
        return "zhipu" if "bigmodel.cn" in url else "openai-compatible"

    @staticmethod
    def _suffix(url: str) -> str:
        for suffix in ProviderRouter.SUFFIXES:
            if url.rstrip("/").endswith(suffix):
                return suffix
        return "/" + (url.rstrip("/").rsplit("/", 1)[-1] or "chat/completions")

    def candidates(self, url: str, body: dict[str, Any], headers: dict[str, str]) -> Iterator[Candidate]:
        """Yield ordered requests across the configured provider chain."""
        suffix = self._suffix(url)
        is_image = suffix == "/images/generations"
        primary = self.chain[0]
        for pid in self.chain:
            cfg = self.resolve(pid)
            if is_image and not cfg.supports_image:
                continue
            if pid == primary:
                yield Candidate(pid, url, body, headers, cfg)
                continue
            if not cfg.ready:
                continue
            next_url = f"{cfg.base_url}{suffix}"
            next_body = dict(body)
            next_body["model"] = cfg.image_model if is_image else cfg.text_model
            next_headers = {k: v for k, v in headers.items() if k.lower() != "authorization"}
            if cfg.key:
                next_headers["Authorization"] = f"Bearer {cfg.key}"
            yield Candidate(pid, next_url, next_body, next_headers, cfg)

    def status(self) -> dict[str, Any]:
        providers = []
        for pid in self.KNOWN:
            info = self.resolve(pid).public()
            info["in_chain"] = pid in self.chain
            info["chain_order"] = self.chain.index(pid) if pid in self.chain else None
            info["circuit_breaker"] = self.breaker_for(pid).status() if pid in self.chain else None
            providers.append(info)
        return {
            "chain": self.chain,
            "failover_enabled": len(self.chain) > 1,
            "providers": providers,
            "budgets": self.budget_store.status(self.chain),
        }


_router: Optional[ProviderRouter] = None


def get_provider_router() -> ProviderRouter:
    global _router
    if _router is None:
        _router = ProviderRouter(gateway=None)
    return _router


def reset_provider_router_for_tests() -> None:
    global _router
    _router = None
