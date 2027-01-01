"""Model Gateway: circuit breaker, bounded concurrency, fast retry, structured output repair and usage ledger."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
import time
from typing import Any, AsyncGenerator, Callable, Optional

import httpx

from app.services.gateway_breaker import CircuitBreaker, GatewayCircuitOpen
from app.services.gateway_router import Candidate, ProviderRouter
from app.services.llm_service import (
    LLMService,
    RETRYABLE_EXCEPTIONS,
    RETRYABLE_STATUS_CODES,
    TIMEOUT_DEFAULT,
    TIMEOUT_IMAGE_GEN,
)
from app.services.model_budget_store import GatewayBudgetExceeded, ModelBudgetStore, get_model_budget_store
from app.services.model_context import CURRENT_REQUEST_ID, CURRENT_RUN_ID
from app.services.model_usage_store import ModelUsageStore, get_model_usage_store

logger = logging.getLogger(__name__)

__all__ = ["CircuitBreaker", "GatewayCircuitOpen", "GatewayBudgetExceeded", "ModelGateway", "get_model_gateway", "reset_model_gateway_for_tests"]


def _extract_json_object(text: str) -> Any:
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except ValueError:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        return json.loads(raw[start : end + 1])
    raise ValueError("模型输出不是合法 JSON")


class ModelGateway(LLMService):
    """Drop-in LLMService subclass adding gateway policies and usage accounting."""

    def __init__(
        self,
        *,
        usage_store: Optional[ModelUsageStore] = None,
        breaker: Optional[CircuitBreaker] = None,
        max_text_concurrency: Optional[int] = None,
        max_image_concurrency: Optional[int] = None,
        base_delay: Optional[float] = None,
        budget_store: Optional[ModelBudgetStore] = None,
        router: Optional[ProviderRouter] = None,
    ):
        super().__init__()
        self.usage_store = usage_store or get_model_usage_store()
        self.budget_store = budget_store or get_model_budget_store()
        self.breaker = breaker or CircuitBreaker(
            failure_threshold=int(os.environ.get("LABCANVAS_CB_FAILURES", "4")),
            cooldown_seconds=float(os.environ.get("LABCANVAS_CB_COOLDOWN", "30")),
        )
        self._sems = {
            "text": asyncio.Semaphore(max_text_concurrency or int(os.environ.get("LABCANVAS_TEXT_CONCURRENCY", "4"))),
            "image": asyncio.Semaphore(max_image_concurrency or int(os.environ.get("LABCANVAS_IMAGE_CONCURRENCY", "2"))),
        }
        self._base_delay = base_delay or float(os.environ.get("LABCANVAS_GATEWAY_DELAY", "0.6"))
        self.last_call_meta: dict[str, Any] = {}
        self.router = router or ProviderRouter(gateway=self, budget_store=self.budget_store)

    @staticmethod
    def _channel(url: str) -> str:
        return "image" if "/images/" in url or "image" in url.lower() else "text"

    @staticmethod
    def _provider(base_url: str) -> str:
        return "zhipu" if "bigmodel.cn" in base_url else "openai-compatible"

    @staticmethod
    def _endpoint(url: str) -> str:
        return url.rsplit("/", 1)[-1] or "completion"

    def _record(
        self,
        *,
        url: str,
        body: dict,
        status: str,
        attempts: int,
        latency_ms: int,
        response: Optional[dict] = None,
        error_code: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> None:
        usage = (response or {}).get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
        meta = {
            "provider": provider or self._provider(url),
            "model": str(body.get("model") or "?"),
            "endpoint": self._endpoint(url),
            "status": status,
            "attempts": attempts,
            "latency_ms": latency_ms,
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
            },
            "error_code": error_code,
        }
        self.last_call_meta = meta
        try:
            self.usage_store.record(
                provider=meta["provider"], model=meta["model"], endpoint=meta["endpoint"],
                status=status, attempts=attempts, latency_ms=latency_ms,
                prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                total_tokens=total_tokens, error_code=error_code,
                run_id=CURRENT_RUN_ID.get(), request_id=CURRENT_REQUEST_ID.get(),
            )
        except Exception:
            logger.exception("Failed to record model usage")

    async def _post_candidate(
        self,
        candidate: Candidate,
        *,
        timeout: Optional[httpx.Timeout] = None,
        max_retries: int = 3,
    ) -> dict:
        """Execute bounded retries against a single provider candidate."""
        channel = self._channel(candidate.url)
        url, body, headers = candidate.url, candidate.body, candidate.headers
        breaker = self.router.breaker_for(candidate.provider)
        sem = self.router.semaphore_for(candidate.provider, channel)
        self.budget_store.check(candidate.provider)
        breaker.allow()
        started = time.perf_counter()
        attempts = 0
        last_error: Optional[Exception] = None
        last_code = "gateway_error"

        async with sem:
            for attempt in range(1, max_retries + 1):
                attempts = attempt
                try:
                    response = await self.client.post(
                        url, json=body, headers=headers, timeout=timeout or TIMEOUT_DEFAULT
                    )
                    status = response.status_code
                    last_code = f"http_{status}"
                    if status in RETRYABLE_STATUS_CODES:
                        last_error = httpx.HTTPStatusError(
                            f"HTTP {status}", request=response.request, response=response
                        )
                        if attempt < max_retries:
                            delay = self._base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.25)
                            await asyncio.sleep(delay)
                            continue
                        latency_ms = int((time.perf_counter() - started) * 1000)
                        breaker.record_failure(last_code)
                        self._record(url=url, body=body, status="error", attempts=attempts,
                                     latency_ms=latency_ms, error_code=last_code, provider=candidate.provider)
                        raise last_error
                    if status >= 400:
                        latency_ms = int((time.perf_counter() - started) * 1000)
                        breaker.record_failure(last_code)
                        self._record(url=url, body=body, status="error", attempts=attempts,
                                     latency_ms=latency_ms, error_code=last_code, provider=candidate.provider)
                        raise httpx.HTTPStatusError(
                            f"HTTP {status}: {response.text[:300]}",
                            request=response.request, response=response,
                        )
                    payload = response.json()
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    breaker.record_success()
                    self._record(url=url, body=body, status="success", attempts=attempts,
                                 latency_ms=latency_ms, response=payload, provider=candidate.provider)
                    return payload
                except RETRYABLE_EXCEPTIONS as exc:
                    last_error = exc
                    last_code = type(exc).__name__
                    if attempt < max_retries:
                        delay = self._base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.25)
                        await asyncio.sleep(delay)
                        continue
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    breaker.record_failure(last_code)
                    self._record(url=url, body=body, status="error", attempts=attempts,
                                 latency_ms=latency_ms, error_code=last_code, provider=candidate.provider)
                    raise

        raise last_error or RuntimeError("Model gateway exhausted retries")

    async def _post_with_retry(
        self,
        url: str,
        body: dict,
        headers: dict,
        *,
        timeout: Optional[httpx.Timeout] = None,
        max_retries: int = 3,
    ) -> dict:
        """Post with fast retries and, when configured, ordered provider failover."""
        candidates = list(self.router.candidates(url, body, headers))
        if not candidates:
            raise GatewayBudgetExceeded("没有可用的模型 Provider，请检查 Provider 链与密钥配置")
        if len(candidates) == 1:
            return await self._post_candidate(candidates[0], timeout=timeout, max_retries=max_retries)

        failover_errors: list[str] = []
        last_error: Optional[Exception] = None
        for index, candidate in enumerate(candidates):
            try:
                result = await self._post_candidate(candidate, timeout=timeout, max_retries=max_retries)
                result.setdefault("_gateway", {})["provider"] = candidate.provider
                result.setdefault("_gateway", {})["failover_from"] = [
                    item.provider for item in candidates[:index]
                ]
                return result
            except (GatewayCircuitOpen, GatewayBudgetExceeded, httpx.HTTPError) as exc:
                failover_errors.append(f"{candidate.provider}: {type(exc).__name__}")
                last_error = exc
                logger.warning("Provider %s failed, trying next candidate: %s", candidate.provider, exc)
        raise last_error or RuntimeError("Model gateway exhausted all providers: " + "; ".join(failover_errors))

    async def _post_stream(
        self,
        url: str,
        body: dict,
        headers: dict,
    ) -> AsyncGenerator[str, None]:
        candidate = next(self.router.candidates(url, body, headers), None)
        if candidate is None:
            raise GatewayBudgetExceeded("没有可用的模型 Provider，请检查 Provider 链与密钥配置")
        url, body, headers = candidate.url, candidate.body, candidate.headers
        breaker = self.router.breaker_for(candidate.provider)
        sem = self.router.semaphore_for(candidate.provider, "text")
        self.budget_store.check(candidate.provider)
        breaker.allow()
        started = time.perf_counter()
        async with sem:
            try:
                async with self.client.stream(
                    "POST", url, json=body, headers=headers, timeout=TIMEOUT_DEFAULT
                ) as response:
                    if response.status_code >= 400:
                        err_text = (await response.aread()).decode(errors="replace")[:300]
                        code = f"http_{response.status_code}"
                        breaker.record_failure(code)
                        self._record(url=url, body=body, status="error", attempts=1,
                                     latency_ms=int((time.perf_counter() - started) * 1000),
                                     error_code=code, provider=candidate.provider)
                        raise httpx.HTTPStatusError(
                            f"HTTP {response.status_code}: {err_text}",
                            request=response.request, response=response,
                        )
                    breaker.record_success()
                    self._record(url=url, body=body, status="success", attempts=1,
                                 latency_ms=int((time.perf_counter() - started) * 1000),
                                 provider=candidate.provider)
                    async for line in response.aiter_lines():
                        if line.startswith("data: "):
                            data = line[6:].strip()
                            if data == "[DONE]":
                                break
                            yield data
            except Exception as exc:
                if not isinstance(exc, httpx.HTTPStatusError):
                    breaker.record_failure(type(exc).__name__)
                    self._record(url=url, body=body, status="error", attempts=1,
                                 latency_ms=int((time.perf_counter() - started) * 1000),
                                 error_code=type(exc).__name__, provider=candidate.provider)
                raise

    async def generate_structured(
        self,
        messages: list[dict[str, Any]],
        validator: Callable[[Any], Any],
        *,
        max_repairs: int = 1,
    ) -> tuple[Any, dict[str, Any]]:
        """Generate and validate structured JSON, repairing invalid outputs in a closed loop."""
        working = list(messages)
        last_error = "模型未返回结构化内容"
        attempts = 0
        for attempt in range(max_repairs + 1):
            attempts = attempt + 1
            response = await self.chat_completion(
                working, temperature=0.2, response_format={"type": "json_object"}
            )
            raw = await self.extract_xml_from_response(response)
            try:
                parsed = _extract_json_object(raw)
                value = validator(parsed)
                return value, {**self.last_call_meta, "repair_attempts": attempts}
            except Exception as exc:
                last_error = str(exc)
                if attempt >= max_repairs:
                    break
                working.append({"role": "assistant", "content": raw[:3000]})
                working.append({
                    "role": "user",
                    "content": f"上一次输出未通过结构校验：{last_error}。请只返回修正后的合法 JSON。",
                })
        raise ValueError(f"结构化输出校验失败：{last_error}")

    def status(self) -> dict[str, Any]:
        router_status = self.router.status()
        return {
            "provider": "Zhipu AI (free models)",
            "models": {"text": self.model, "image": self.image_model},
            "circuit_breaker": self.breaker.status(),
            "concurrency": {key: sem._value for key, sem in self._sems.items()},
            "base_retry_delay_s": self._base_delay,
            "usage_24h": self.usage_store.summary(24),
            "chain": router_status["chain"],
            "failover_enabled": router_status["failover_enabled"],
            "providers": router_status["providers"],
            "budgets": router_status["budgets"],
        }


_gateway: Optional[ModelGateway] = None


def get_model_gateway() -> ModelGateway:
    global _gateway
    if _gateway is None:
        _gateway = ModelGateway()
    return _gateway


def reset_model_gateway_for_tests() -> None:
    global _gateway
    _gateway = None
