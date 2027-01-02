"""Membership tiers, daily quota enforcement, BYOK/local channels and quota API."""

import asyncio
import json
import time

from fastapi.testclient import TestClient

from app.api.v1.endpoints import quota as quota_endpoint
from app.api.v1.endpoints import runs as runs_endpoint
from app.main import app
from app.services import membership_store as membership_module
from app.services import quota_service as quota_module
from app.services.membership_store import MembershipStore
from app.services.quota_service import credits_for_payload
from app.services.run_manager import RunManager
from app.services.run_store import RunStore


async def ok_stream(run):
    yield json.dumps({"step": "complete", "xml": "<mxfile/>", "message": "done"})


def make_manager(tmp_path):
    return RunManager(RunStore(tmp_path / "runs.db"), stream_factory=ok_stream, max_concurrent=2)


def test_tier_rules_and_author_env(tmp_path, monkeypatch):
    monkeypatch.setenv("LABCANVAS_AUTHOR_CLIENT_IDS", "owner-device-1")
    store = MembershipStore(tmp_path / "runs.db")
    assert store.get_tier("owner-device-1") == "author"
    assert store.get_tier("nobody") == "free"
    assert store.set_tier("user-1", "pro")["tier"] == "pro"
    assert store.get_tier("user-1") == "pro"
    assert store.next_reset().endswith("00:00:00+00:00")


def test_credit_rule_per_channel():
    assert credits_for_payload({"model_channel": "cloud"}) == 1
    assert credits_for_payload({"model_channel": "local"}) == 0
    assert credits_for_payload({"model_channel": "custom"}) == 0
    assert credits_for_payload({}) == 1


def test_quota_enforced_on_run_creation(tmp_path, monkeypatch):
    monkeypatch.setenv("LABCANVAS_QUOTA_FREE", "2")
    from app.services.quota_service import QuotaService

    store = RunStore(tmp_path / "runs.db")
    manager = RunManager(store, stream_factory=ok_stream, max_concurrent=2)
    quota = QuotaService(MembershipStore(tmp_path / "runs.db"), store)
    monkeypatch.setattr(runs_endpoint, "manager", manager)
    monkeypatch.setattr(runs_endpoint, "get_quota_service", lambda: quota)
    monkeypatch.setattr(quota_endpoint, "get_quota_service", lambda: quota)
    payload = {"prompt": "hello", "mode": "draft", "language": "zh", "model_channel": "cloud"}
    headers = {"X-Client-Id": "device-free"}

    with TestClient(app) as client:
        status = client.get("/api/v1/quota", headers=headers).json()
        assert status["tier"] == "free" and status["limit"] == 2 and status["used_today"] == 0

        first = client.post("/api/v1/runs", json=payload, headers=headers)
        assert first.status_code == 202
        second = client.post("/api/v1/runs", json=payload, headers=headers)
        assert second.status_code == 202

        deadline = time.time() + 5
        used = 0
        while time.time() < deadline:
            used = client.get("/api/v1/quota", headers=headers).json()["used_today"]
            if used >= 2:
                break
            time.sleep(0.05)
        assert used == 2

        blocked = client.post("/api/v1/runs", json=payload, headers=headers)
        assert blocked.status_code == 402
        error = blocked.json()["error"]
        assert error["code"] == "quota_exceeded" and error["limit"] == 2 and error["used_today"] == 2

        # Local channel consumes zero credits and is never blocked.
        local_payload = {**payload, "model_channel": "local"}
        local = client.post("/api/v1/runs", json=local_payload, headers=headers)
        assert local.status_code == 202


def test_membership_admin_api(tmp_path, monkeypatch):
    monkeypatch.delenv("LABCANVAS_ADMIN_TOKEN", raising=False)
    with TestClient(app) as client:
        forbidden = client.put("/api/v1/quota/membership", json={"client_id": "d1", "tier": "pro"})
        assert forbidden.status_code == 403

    monkeypatch.setenv("LABCANVAS_ADMIN_TOKEN", "secret-token")
    with TestClient(app) as client:
        bad = client.put(
            "/api/v1/quota/membership",
            json={"client_id": "d1", "tier": "gold"},
            headers={"X-Admin-Token": "secret-token"},
        )
        assert bad.status_code == 422

        ok = client.put(
            "/api/v1/quota/membership",
            json={"client_id": "d1", "tier": "pro"},
            headers={"X-Admin-Token": "secret-token"},
        )
        assert ok.status_code == 200
        assert ok.json()["quota"]["tier"] == "pro" and ok.json()["quota"]["limit"] == 20

        quota = client.get("/api/v1/quota", headers={"X-Client-Id": "d1"}).json()
        assert quota["tier_label"] == "Pro 会员" and quota["remaining"] == 20


def test_channel_service_routing(monkeypatch):
    from app.services.channel_service import OpenAICompatibleService, resolve_channel_service
    from app.services.model_gateway import ModelGateway

    monkeypatch.setenv("LABCANVAS_LOCAL_MODEL_URL", "http://127.0.0.1:23333/v1")
    monkeypatch.setenv("LABCANVAS_LOCAL_TEXT_MODEL", "qwen")
    monkeypatch.setenv("LABCANVAS_CUSTOM_BASE_URL", "https://byok.example.com/v1")
    monkeypatch.setenv("LABCANVAS_CUSTOM_API_KEY", "sk-user")
    monkeypatch.setenv("LABCANVAS_CUSTOM_TEXT_MODEL", "dall-e-x")

    local = resolve_channel_service({"model_channel": "local", "mode": "draft"})
    assert isinstance(local, OpenAICompatibleService)
    assert local.base_url == "http://127.0.0.1:23333/v1"
    assert local.model == "qwen"
    assert local.allow_any_model is True

    custom = resolve_channel_service({"model_channel": "custom", "mode": "draft"})
    assert isinstance(custom, OpenAICompatibleService)
    assert custom._require_api_key() == "sk-user"

    cloud = resolve_channel_service({"model_channel": "local", "mode": "generate"})
    assert isinstance(cloud, ModelGateway)  # image generation is cloud-only (billable)

    monkeypatch.delenv("LABCANVAS_CUSTOM_BASE_URL", raising=False)
    try:
        resolve_channel_service({"model_channel": "custom", "mode": "draft"})
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "LABCANVAS_CUSTOM_BASE_URL" in str(exc)
