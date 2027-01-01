"""Model gateway tests: retry, circuit breaker, structured repair, usage ledger and API."""

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from app.api.v1.endpoints import models as models_endpoint
from app.main import app
from app.services import llm_service as llm_module
from app.services.model_context import CURRENT_RUN_ID
from app.services.model_gateway import CircuitBreaker, GatewayCircuitOpen, ModelGateway
from app.services.model_usage_store import ModelUsageStore

URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
BODY = {"model": "glm-4-flash", "messages": [{"role": "user", "content": "hi"}]}
HEADERS = {"Authorization": "Bearer test"}


class FakeClient:
    is_closed = False

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    async def post(self, url, json=None, headers=None, timeout=None):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        item.request = httpx.Request("POST", url)
        return item


def resp(status, payload=None, text=""):
    return SimpleNamespace(status_code=status, json=lambda: payload or {}, text=text)


def make_gateway(tmp_path, responses, **kw):
    gateway = ModelGateway(
        usage_store=ModelUsageStore(tmp_path / "runs.db"),
        breaker=CircuitBreaker(failure_threshold=kw.pop("threshold", 2), cooldown_seconds=kw.pop("cooldown", 60)),
        base_delay=0.01,
        **kw,
    )
    gateway._client = FakeClient(responses)
    return gateway


def test_fast_retry_and_usage_ledger(tmp_path):
    usage = {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}
    gateway = make_gateway(tmp_path, [resp(429), resp(200, {"choices": [], "usage": usage})])
    token = CURRENT_RUN_ID.set("run-123")
    try:
        result = asyncio.run(gateway._post_with_retry(URL, BODY, HEADERS))
    finally:
        CURRENT_RUN_ID.reset(token)
    assert result["usage"]["total_tokens"] == 20
    assert gateway._client.calls == 2
    assert gateway.breaker.status()["state"] == "closed"
    assert gateway.last_call_meta["attempts"] == 2
    summary = gateway.usage_store.summary(24)
    assert summary["total_calls"] == 1
    assert summary["retry_calls"] == 1
    assert summary["total_tokens"] == 20
    calls = gateway.usage_store.by_run("run-123")
    assert len(calls) == 1 and calls[0]["status"] == "success"


def test_circuit_breaker_opens_and_recovers(tmp_path):
    gateway = make_gateway(tmp_path, [resp(500, text="boom"), resp(500, text="boom"), resp(200, {"ok": True})])
    for _ in range(2):
        try:
            asyncio.run(gateway._post_with_retry(URL, BODY, HEADERS, max_retries=1))
            assert False, "expected HTTPStatusError"
        except httpx.HTTPStatusError:
            pass
    assert gateway.breaker.status()["state"] == "open"
    try:
        asyncio.run(gateway._post_with_retry(URL, BODY, HEADERS))
        assert False, "expected GatewayCircuitOpen"
    except GatewayCircuitOpen:
        pass
    assert gateway._client.calls == 2  # no upstream call while open

    gateway.breaker.opened_at = time.monotonic() - 61  # half-open probe
    result = asyncio.run(gateway._post_with_retry(URL, BODY, HEADERS, max_retries=1))
    assert result["ok"] is True
    assert gateway.breaker.status()["state"] == "closed"
    assert gateway.usage_store.summary(24)["failed_calls"] == 2


def test_structured_output_repair_loop(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_module, "check_model_free", lambda model: asyncio.sleep(0, result=(True, "")))
    bad = {"choices": [{"message": {"content": "not json at all"}}]}
    good = {"choices": [{"message": {"content": json.dumps({"title": "T", "nodes": [{"id": "1"}]})}}]}
    gateway = make_gateway(tmp_path, [resp(200, bad), resp(200, good)])
    monkeypatch.setattr(gateway, "_require_api_key", lambda: "test-key")

    def validator(obj):
        if not isinstance(obj.get("nodes"), list):
            raise ValueError("nodes required")
        return obj

    plan, meta = asyncio.run(gateway.generate_structured(
        [{"role": "user", "content": "make a plan"}], validator, max_repairs=1
    ))
    assert plan["title"] == "T"
    assert meta["repair_attempts"] == 2
    assert gateway._client.calls == 2
    assert gateway.usage_store.summary(24)["total_calls"] == 2


def test_models_health_and_usage_api(tmp_path, monkeypatch):
    gateway = make_gateway(tmp_path, [])
    monkeypatch.setattr(models_endpoint, "get_model_gateway", lambda: gateway)
    monkeypatch.setattr(models_endpoint, "get_model_usage_store", lambda: gateway.usage_store)
    with TestClient(app) as client:
        health = client.get("/api/v1/models/health")
        assert health.status_code == 200
        assert health.headers.get("x-request-id")
        body = health.json()
        assert body["success"] is True
        assert body["models"] == {"text": "glm-4-flash", "image": "cogview-3-flash"}
        assert body["circuit_breaker"]["state"] == "closed"
        usage = client.get("/api/v1/models/usage?hours=24")
        assert usage.status_code == 200
        assert usage.json()["summary"]["window_hours"] == 24
