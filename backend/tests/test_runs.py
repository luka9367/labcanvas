"""Tests for the durable run runtime (idempotency, SSE replay, failure, cancel, recovery)."""

import asyncio
import json
import time

from fastapi.testclient import TestClient

from app.api.v1.endpoints import runs as runs_endpoint
from app.main import app
from app.services.run_manager import RunManager
from app.services.run_store import RunStore


def make_manager(tmp_path, factory=None, max_concurrent=2):
    return RunManager(RunStore(tmp_path / "runs.db"), stream_factory=factory, max_concurrent=max_concurrent)


def wait_terminal(client, run_id, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = client.get(f"/api/v1/runs/{run_id}").json()["run"]
        if run["status"] in ("succeeded", "failed", "canceled", "interrupted"):
            return run
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state")


async def ok_stream(run):
    yield json.dumps({"step": "planning", "message": "plan"})
    await asyncio.sleep(0.02)
    yield json.dumps({"step": "complete", "xml": "<mxfile/>", "message": "done"})


async def rate_limited_stream(run):
    yield json.dumps({"step": "planning", "message": "plan"})
    await asyncio.sleep(0.02)
    yield json.dumps({"step": "error", "message": "429 rate limit exceeded"})


async def slow_stream(run):
    yield json.dumps({"step": "planning", "message": "start"})
    await asyncio.sleep(5)
    yield json.dumps({"step": "complete", "xml": "<mxfile/>"})


def test_idempotency_success_and_sse_replay(tmp_path, monkeypatch):
    manager = make_manager(tmp_path, ok_stream)
    monkeypatch.setattr(runs_endpoint, "manager", manager)
    payload = {"prompt": "test pipeline", "mode": "draft", "language": "zh"}

    with TestClient(app) as client:
        first = client.post("/api/v1/runs", json=payload, headers={"Idempotency-Key": "key-1"})
        assert first.status_code == 202
        assert first.json()["created"] is True
        run_id = first.json()["run"]["id"]

        second = client.post("/api/v1/runs", json=payload, headers={"Idempotency-Key": "key-1"})
        assert second.status_code == 200
        assert second.json()["created"] is False
        assert second.json()["run"]["id"] == run_id

        conflict = client.post(
            "/api/v1/runs",
            json={**payload, "prompt": "different prompt"},
            headers={"Idempotency-Key": "key-1"},
        )
        assert conflict.status_code == 409

        run = wait_terminal(client, run_id)
        assert run["status"] == "succeeded"
        assert run["result"]["xml"] == "<mxfile/>"

        events_response = client.get(f"/api/v1/runs/{run_id}/events")
        assert events_response.status_code == 200
        lines = events_response.text.splitlines()
        ids = [line[4:].strip() for line in lines if line.startswith("id: ")]
        assert len(ids) >= 2

        resumed = client.get(f"/api/v1/runs/{run_id}/events", headers={"Last-Event-ID": ids[0]})
        data_lines = [json.loads(line[6:]) for line in resumed.text.splitlines() if line.startswith("data: ")]
        assert len(data_lines) == len(ids) - 1
        assert manager.store.list_events(run_id)[0][1]["step"] == "planning"


def test_failed_run_is_classified_and_retryable(tmp_path, monkeypatch):
    manager = make_manager(tmp_path, rate_limited_stream)
    monkeypatch.setattr(runs_endpoint, "manager", manager)

    with TestClient(app) as client:
        created = client.post("/api/v1/runs", json={"prompt": "make a chart", "mode": "generate", "language": "zh"})
        assert created.status_code == 202
        run_id = created.json()["run"]["id"]
        run = wait_terminal(client, run_id)
        assert run["status"] == "failed"
        assert run["error_code"] == "provider_rate_limited"

        retried = client.post(f"/api/v1/runs/{run_id}/retry")
        assert retried.status_code == 202
        retry_id = retried.json()["run"]["id"]
        assert retry_id != run_id
        assert retried.json()["run"]["retry_of"] == run_id
        wait_terminal(client, retry_id)

        listed = client.get("/api/v1/runs").json()["runs"]
        assert len(listed) >= 2


def test_cancel_active_run(tmp_path, monkeypatch):
    manager = make_manager(tmp_path, slow_stream)
    monkeypatch.setattr(runs_endpoint, "manager", manager)

    with TestClient(app) as client:
        created = client.post("/api/v1/runs", json={"prompt": "slow job", "mode": "draft", "language": "zh"})
        assert created.status_code == 202
        run_id = created.json()["run"]["id"]
        time.sleep(0.15)
        canceled = client.post(f"/api/v1/runs/{run_id}/cancel")
        assert canceled.status_code == 200
        assert canceled.json()["run"]["status"] == "canceled"
        events = manager.store.list_events(run_id)
        assert events[-1][1]["step"] == "canceled"


def test_recover_interrupted_runs(tmp_path):
    store = RunStore(tmp_path / "runs.db")
    run, _ = store.create_run({"prompt": "orphan", "mode": "draft"}, "hash")
    store.update_run(run["id"], status="running")
    store.append_event(run["id"], {"step": "planning"})

    assert store.recover_interrupted() == 1
    recovered = store.get_run(run["id"])
    assert recovered is not None and recovered["status"] == "interrupted"
    assert recovered["error_code"] == "server_restart"
    last_event = store.list_events(run["id"])[-1][1]
    assert last_event["step"] == "error" and last_event["code"] == "server_restart"
