"""Tests for prompt registry, golden-set evaluator, planner regression and evaluation API."""

import asyncio

from fastapi.testclient import TestClient

from app.api.v1.endpoints import evals as evals_endpoint
from app.domain.prompt.registry import get_prompt, list_prompts
from app.main import app
from app.services import evaluation_service as eval_module
from app.services.evaluation_service import eval_gate, load_golden_cases, run_evaluation


def test_prompt_registry_versions_and_hashes():
    versions = list_prompts()
    assert len(versions) >= 2
    v10 = get_prompt("draft-plan", "v1.0")
    v11 = get_prompt("draft-plan", "v1.1")
    assert v10.hash != v11.hash
    assert v11.identifier == "draft-plan:v1.1"


def test_golden_dataset_and_compiler_gate():
    cases = load_golden_cases()
    assert len(cases) >= 10
    report = asyncio.run(run_evaluation(mode="compiler"))
    assert report["dataset"] == "golden-v1"
    assert report["prompt_version"] == "draft-plan:v1.1"
    assert report["summary"]["cases"] == len(cases)
    assert report["summary"]["pass_rate"] == 1.0
    assert report["summary"]["avg_quality"] >= 90
    assert report["summary"]["total_overlaps"] == 0
    assert report["gate"]["passed"] is True


def test_eval_gate_rejects_regression():
    report = {"summary": {"pass_rate": 0.5, "avg_quality": 70, "node_recall": 0.6, "edge_recall": 0.5}}
    outcome = eval_gate(report)
    assert outcome["passed"] is False
    assert len(outcome["failures"]) == 4


def test_planner_mode_runs_through_gateway(monkeypatch):
    from app.services.pipeline.draft_pipeline import DraftPipeline

    async def fake_plan(self, context):
        cases = {case["prompt"]: case["plan"] for case in load_golden_cases()}
        plan = dict(cases.get(context.prompt) or {"nodes": [{"id": "1", "label": "开始"}]})
        self.plan_meta = {"provider": "zhipu", "model": "glm-4-flash", "repair_attempts": 1}
        return plan

    monkeypatch.setattr(DraftPipeline, "_generate_plan", fake_plan)

    class StubGateway:
        async def generate_structured(self, *args, **kwargs):
            raise AssertionError("gateway called via pipeline only")

    monkeypatch.setattr(eval_module, "get_model_gateway", lambda: StubGateway(), raising=False)

    report = asyncio.run(run_evaluation(mode="planner"))
    assert report["mode"] == "planner"
    assert report["summary"]["llm_cases"] == report["summary"]["cases"]
    assert report["summary"]["fallback_cases"] == 0
    assert report["summary"]["pass_rate"] == 1.0
    assert all(item["gateway_status"] == "ok" for item in report["cases"])
    assert all(item.get("repair_attempts") == 1 for item in report["cases"])


def test_planner_mode_records_fallback(monkeypatch):
    from app.services.pipeline.draft_pipeline import DraftPipeline

    async def broken_plan(self, context):
        self.plan_meta = {"status": "fallback", "error": "gateway closed"}
        return {}

    monkeypatch.setattr(DraftPipeline, "_generate_plan", broken_plan)
    monkeypatch.setattr(eval_module, "get_model_gateway", lambda: object(), raising=False)

    report = asyncio.run(run_evaluation(mode="planner"))
    assert report["summary"]["llm_cases"] == 0
    assert report["summary"]["fallback_cases"] == report["summary"]["cases"]
    assert report["summary"]["pass_rate"] < 1.0
    assert any(item["gateway_status"] == "fallback" for item in report["cases"])
    assert report["gate"]["passed"] is False


def test_evaluation_api_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(evals_endpoint, "REPORTS_DIR", tmp_path / "evals")
    with TestClient(app) as client:
        golden = client.get("/api/v1/evals/golden")
        assert golden.status_code == 200
        assert golden.json()["total"] >= 10

        prompts = client.get("/api/v1/evals/prompts")
        assert prompts.status_code == 200
        assert any(item["id"] == "draft-plan:v1.1" for item in prompts.json()["prompts"])

        created = client.post("/api/v1/evals", json={"mode": "compiler"})
        assert created.status_code == 201
        report = created.json()
        assert report["gate"]["passed"] is True

        listed = client.get("/api/v1/evals").json()["reports"]
        assert len(listed) == 1
        assert listed[0]["id"] == report["id"]

        latest = client.get("/api/v1/evals/latest").json()["report"]
        assert latest["id"] == report["id"]

        fetched = client.get(f"/api/v1/evals/{report['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["summary"]["cases"] == report["summary"]["cases"]

        bad = client.post("/api/v1/evals", json={"mode": "compiler", "prompt_version": "v9.9"})
        assert bad.status_code == 400
