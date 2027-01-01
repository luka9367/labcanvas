"""Multi-provider failover and persistent budget tests."""

import asyncio
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from app.api.v1.endpoints import models as models_endpoint
from app.main import app
from app.services import gateway_router as router_module
from app.services.gateway_breaker import CircuitBreaker
from app.services.gateway_router import ProviderRouter
from app.services.model_budget_store import GatewayBudgetExceeded, ModelBudgetStore
from app.services.model_gateway import GatewayCircuitOpen, ModelGateway, reset_model_gateway_for_tests
from app.services.model_usage_store import ModelUsageStore, reset_model_usage_store_for_tests

ZHIPU_URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
BODY = {"model": "glm-4-flash", "messages": [{"role": "user", "content": "hi"}]}
HEADERS = {"Authorization": "Bearer zhipu-key"}


class RecordingClient:
    is_closed = False

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, dict(json or {}), dict(headers or {})))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        item.request = httpx.Request("POST", url)
        return item


def resp(status, payload=None, text=""):
    return SimpleNamespace(status_code=status, json=lambda: payload or {}, text=text)


def make_gateway(tmp_path, responses, chain="zhipu,ollama", **kw):
    usage = ModelUsageStore(tmp_path / "runs.db")
    budget = ModelBudgetStore(tmp_path / "runs.db")
    breaker_kw = {}
    if "threshold" in kw:
        breaker_kw["failure_threshold"] = kw.pop("threshold")
    if "cooldown" in kw:
        breaker_kw["cooldown_seconds"] = kw.pop("cooldown")
    gateway = ModelGateway(
        usage_store=usage,
        budget_store=budget,
        base_delay=0.01,
        breaker=CircuitBreaker(**breaker_kw) if breaker_kw else None,
        **kw,
    )
    gateway.router = ProviderRouter(chain=chain, gateway=gateway, budget_store=budget)
    gateway._client = RecordingClient(responses)
    return gateway


def test_failover_rewrites_url_model_and_headers(tmp_path):
    good = {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 11}}
    gateway = make_gateway(tmp_path, [resp(500, text="upstream down"), resp(200, good)])
    result = asyncio.run(gateway._post_with_retry(ZHIPU_URL, BODY, HEADERS, max_retries=1))
    assert result["_gateway"]["provider"] == "ollama"
    assert result["_gateway"]["failover_from"] == ["zhipu"]
    first, second = gateway._client.calls
    assert first[0] == ZHIPU_URL
    assert second[0] == "http://127.0.0.1:11434/v1/chat/completions"
    assert second[1]["model"] == "qwen3.5:2b"
    assert "Authorization" not in second[2]
    summary = gateway.usage_store.summary(24)
    assert summary["by_provider"] == {"zhipu": 1, "ollama": 1}
    assert gateway.budget_store.usage_today("ollama")["calls"] == 1


def test_persistent_daily_budget_blocks_and_triggers_failover(tmp_path):
    good = {"choices": [], "usage": {"total_tokens": 5}}
    gateway = make_gateway(tmp_path, [resp(200, good), resp(200, good)], chain="zhipu")
    gateway.budget_store.set_policy("zhipu", daily_call_limit=1, daily_token_limit=None)
    asyncio.run(gateway._post_with_retry(ZHIPU_URL, BODY, HEADERS, max_retries=1))
    assert gateway.last_call_meta["provider"] == "zhipu"

    # Reloading policy from the SQLite file must still enforce the cap.
    fresh_policy = ModelBudgetStore(tmp_path / "runs.db").get_policy("zhipu")
    assert fresh_policy["daily_call_limit"] == 1
    try:
        asyncio.run(gateway._post_with_retry(ZHIPU_URL, BODY, HEADERS, max_retries=1))
        assert False, "expected GatewayBudgetExceeded"
    except GatewayBudgetExceeded:
        pass
    assert len(gateway._client.calls) == 1  # blocked before hitting upstream

    # With a fallback provider configured, budget exhaustion automatically fails over.
    gateway.router = ProviderRouter(chain="zhipu,ollama", gateway=gateway, budget_store=gateway.budget_store)
    result = asyncio.run(gateway._post_with_retry(ZHIPU_URL, BODY, HEADERS, max_retries=1))
    assert result["_gateway"]["provider"] == "ollama"
    assert gateway.last_call_meta["provider"] == "ollama"
    assert len(gateway._client.calls) == 2


def test_provider_breaker_isolation(tmp_path):
    good = {"choices": [], "usage": {"total_tokens": 3}}
    gateway = make_gateway(
        tmp_path,
        [
            resp(500, text="boom"), resp(200, good),  # call 1: zhipu fails, ollama succeeds
            resp(500, text="boom"), resp(200, good),  # call 2: zhipu fails again -> breaker opens
            resp(200, good),                          # call 3: zhipu blocked, ollama succeeds
        ],
        threshold=2,
        cooldown=60,
    )
    for _ in range(2):
        result = asyncio.run(gateway._post_with_retry(ZHIPU_URL, BODY, HEADERS, max_retries=1))
        assert result["_gateway"]["provider"] == "ollama"
    assert gateway.breaker.status()["state"] == "open"
    result = asyncio.run(gateway._post_with_retry(ZHIPU_URL, BODY, HEADERS, max_retries=1))
    assert result["_gateway"]["provider"] == "ollama"
    assert gateway.router.breaker_for("ollama").status()["state"] == "closed"
    assert len(gateway._client.calls) == 5  # primary breaker blocked before another HTTP call


def test_providers_budget_and_usage_api(tmp_path, monkeypatch):
    gateway = make_gateway(tmp_path, [])
    monkeypatch.setattr(models_endpoint, "get_model_gateway", lambda: gateway)
    monkeypatch.setattr(models_endpoint, "get_provider_router", lambda: gateway.router)
    monkeypatch.setattr(models_endpoint, "get_model_budget_store", lambda: gateway.budget_store)
    monkeypatch.setattr(models_endpoint, "get_model_usage_store", lambda: gateway.usage_store)
    with TestClient(app) as client:
        providers = client.get("/api/v1/models/providers")
        assert providers.status_code == 200
        body = providers.json()
        assert body["chain"] == ["zhipu", "ollama"]
        assert body["failover_enabled"] is True
        assert {item["id"] for item in body["providers"]} == {"zhipu", "openai_compatible", "ollama"}
        assert all("key" not in item for item in body["providers"])

        updated = client.put("/api/v1/models/budget/zhipu", json={"daily_call_limit": 7, "daily_token_limit": None})
        assert updated.status_code == 200
        assert updated.json()["policy"]["daily_call_limit"] == 7
        assert client.get("/api/v1/models/budget").json()["budgets"]["zhipu"]["remaining_calls"] == 7

        assert client.put("/api/v1/models/budget/zhipu", json={"daily_call_limit": -1}).status_code == 422
        assert client.put("/api/v1/models/budget/unknown", json={"daily_call_limit": 5}).status_code == 404

        health = client.get("/api/v1/models/health").json()
        assert health["chain"] == ["zhipu", "ollama"]
        assert health["budgets"]["zhipu"]["daily_call_limit"] == 7
        assert client.get("/api/v1/models/usage").json()["summary"]["by_provider"] == {}
