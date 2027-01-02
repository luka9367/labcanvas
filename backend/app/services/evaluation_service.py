"""Evaluation-first harness for FigureSpec prompts and deterministic compilers.

Golden cases contain an academic prompt, canonical reference plan and semantic
requirements (required nodes, edges, layout). In `compiler` mode the canonical
plan is compiled to measure compiler/renderer regressions with zero API cost.
In `planner` mode the real DraftPipeline planner generates the plan, allowing
prompt and model versions to be compared against the same golden set.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.domain.figure.spec import FigureSpec, spec_from_plan
from app.domain.prompt.registry import get_prompt
from app.services.model_gateway import get_model_gateway

GOLDEN_SET_PATH = Path(
    os.environ.get("LABCANVAS_GOLDEN_SET")
    or Path(__file__).resolve().parents[2] / "data" / "golden_set.json"
)
DATASET_VERSION = "golden-v1"
DEFAULT_THRESHOLDS = {
    "pass_rate": 0.90,
    "avg_quality": 90.0,
    "node_recall": 0.90,
    "edge_recall": 0.85,
}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_golden_cases() -> list[dict[str, Any]]:
    return json.loads(GOLDEN_SET_PATH.read_text(encoding="utf-8"))


def _norm(text: Any) -> str:
    return re.sub(r"\s+", "", str(text or "")).lower()


def _match_label(label: str, keywords: list[str]) -> bool:
    normalized = _norm(label)
    return any(_norm(keyword) in normalized for keyword in keywords)


def evaluate_case(case: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    from app.services.pipeline.draft_pipeline import DraftPipeline

    spec, repairs = spec_from_plan(plan, case["prompt"])
    artifact = DraftPipeline.compile(plan, case["prompt"])
    quality = artifact["quality_report"]
    expected = case["expected"]

    node_requirements = expected.get("required_nodes", [])
    label_by_id = {node.id: node.label for node in spec.nodes}
    node_hits = 0
    missing_nodes: list[str] = []
    for requirement in node_requirements:
        keywords = requirement["match"]
        expected_type = requirement.get("type")
        hit = any(
            _match_label(node.label, keywords)
            and (not expected_type or node.type == expected_type)
            for node in spec.nodes
        )
        if hit:
            node_hits += 1
        else:
            missing_nodes.append("/".join(keywords))
    node_recall = node_hits / max(1, len(node_requirements))

    edge_requirements = expected.get("required_edges", [])
    edge_hits = 0
    missing_edges: list[str] = []
    for source_kw, target_kw in edge_requirements:
        hit = any(
            _match_label(label_by_id.get(edge.source, ""), [source_kw])
            and _match_label(label_by_id.get(edge.target, ""), [target_kw])
            for edge in spec.edges
        )
        if hit:
            edge_hits += 1
        else:
            missing_edges.append(f"{source_kw}→{target_kw}")
    edge_recall = edge_hits / max(1, len(edge_requirements))

    layout_ok = spec.layout.direction == expected.get("layout", "LR")
    node_count_ok = expected.get("min_nodes", 1) <= len(spec.nodes) <= expected.get("max_nodes", 99)
    issues = list(quality.get("issues") or [])
    if missing_nodes:
        issues.append("缺少节点：" + ", ".join(missing_nodes))
    if missing_edges:
        issues.append("缺少连接：" + ", ".join(missing_edges))
    if not layout_ok:
        issues.append(f"布局方向与预期不符（{spec.layout.direction} vs {expected.get('layout')}）")
    if not node_count_ok:
        issues.append(f"节点数量不在预期范围（{len(spec.nodes)}）")

    passed = bool(
        quality["passed"]
        and layout_ok
        and node_count_ok
        and node_recall >= 0.8
        and edge_recall >= 0.75
    )
    return {
        "id": case["id"],
        "title": case["title"],
        "category": case["category"],
        "passed": passed,
        "quality_score": quality["score"],
        "quality_passed": quality["passed"],
        "xml_valid": quality["xml_valid"],
        "overlaps": quality["overlaps"],
        "node_count": len(spec.nodes),
        "edge_count": len(spec.edges),
        "node_recall": round(node_recall, 3),
        "edge_recall": round(edge_recall, 3),
        "layout_ok": layout_ok,
        "repairs": repairs,
        "issues": issues,
    }


def eval_gate(report: dict[str, Any], thresholds: Optional[dict[str, float]] = None) -> dict[str, Any]:
    limits = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    summary = report["summary"]
    failures: list[str] = []
    for key, label in (("pass_rate", "通过率"), ("avg_quality", "平均质量分"), ("node_recall", "节点召回"), ("edge_recall", "连接召回")):
        if summary[key] < limits[key]:
            failures.append(f"{label} {summary[key]} 低于门禁 {limits[key]}")
    return {"passed": len(failures) == 0, "thresholds": limits, "failures": failures}


async def run_evaluation(
    mode: str = "compiler",
    prompt_version: Optional[str] = None,
    thresholds: Optional[dict[str, float]] = None,
) -> dict[str, Any]:
    if mode not in ("compiler", "planner"):
        raise ValueError("mode must be 'compiler' or 'planner'")
    template = get_prompt("draft-plan", prompt_version)
    cases = load_golden_cases()
    pipeline = None
    if mode == "planner":
        from app.services.pipeline.base import PipelineContext, PipelineMode
        from app.services.pipeline.draft_pipeline import DraftPipeline

        # Planner mode must honour the same gateway policies as production runs.
        pipeline = DraftPipeline(get_model_gateway())

    results = []
    for case in cases:
        if mode == "compiler":
            results.append(evaluate_case(case, case["plan"]))
            continue
        context = PipelineContext(
            prompt=case["prompt"], mode=PipelineMode.DRAFT, language="zh"
        )
        assert pipeline is not None
        meta: dict[str, Any] = {}
        try:
            plan = await pipeline._generate_plan(context)
        except Exception as exc:  # gateway-level failure: keep the report complete
            plan = {}
            meta = {"status": "error", "error": str(exc)[:200]}
        meta = {**getattr(pipeline, "plan_meta", {}), **meta}
        result = evaluate_case(case, plan or {"nodes": []})
        result["llm_used"] = meta.get("status") != "fallback" and meta.get("status") != "error"
        result["gateway_status"] = str(meta.get("status") or "ok")
        if meta.get("error"):
            result["issues"].append(f"规划器异常：{meta['error']}")
        if meta.get("repair_attempts"):
            result["repair_attempts"] = meta["repair_attempts"]
        results.append(result)

    count = len(results)
    summary = {
        "cases": count,
        "passed": sum(1 for item in results if item["passed"]),
        "pass_rate": round(sum(1 for item in results if item["passed"]) / max(1, count), 3),
        "avg_quality": round(sum(item["quality_score"] for item in results) / max(1, count), 2),
        "node_recall": round(sum(item["node_recall"] for item in results) / max(1, count), 3),
        "edge_recall": round(sum(item["edge_recall"] for item in results) / max(1, count), 3),
        "xml_valid_rate": round(sum(1 for item in results if item["xml_valid"]) / max(1, count), 3),
        "total_overlaps": sum(item["overlaps"] for item in results),
        "llm_cases": sum(1 for item in results if item.get("llm_used")),
        "fallback_cases": sum(1 for item in results if not item.get("llm_used")),
    }
    report: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "created_at": utcnow(),
        "dataset": DATASET_VERSION,
        "mode": mode,
        "prompt_version": template.identifier,
        "prompt_hash": template.hash,
        "summary": summary,
        "cases": results,
    }
    report["gate"] = eval_gate(report, thresholds)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run LabCanvas FigureSpec golden-set evaluation")
    parser.add_argument("--mode", choices=("compiler", "planner"), default="compiler")
    parser.add_argument("--prompt-version", default=None)
    parser.add_argument("--gate", action="store_true", help="Exit non-zero when quality gates fail")
    parser.add_argument("--json", action="store_true", help="Print full JSON report")
    args = parser.parse_args()
    report = asyncio.run(run_evaluation(args.mode, args.prompt_version))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"[{report['dataset']} · {report['mode']} · {report['prompt_version']}] "
            f"pass {report['summary']['passed']}/{report['summary']['cases']} "
            f"({report['summary']['pass_rate']:.0%}) | quality {report['summary']['avg_quality']} "
            f"| node recall {report['summary']['node_recall']:.0%} "
            f"| edge recall {report['summary']['edge_recall']:.0%} "
            + (f"| llm {report['summary']['llm_cases']} " if report["mode"] == "planner" else "")
            + f"| gate {'PASS' if report['gate']['passed'] else 'FAIL'}"
        )
        for failure in report["gate"]["failures"]:
            print("  - " + failure)
    if args.gate and not report["gate"]["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
