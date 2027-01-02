"""Golden-set evaluation endpoints and prompt registry exposure."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.core.config import DATA_DIR
from app.domain.prompt.registry import list_prompts
from app.services.evaluation_service import (
    DATASET_VERSION,
    load_golden_cases,
    run_evaluation,
)

router = APIRouter()
REPORTS_DIR = DATA_DIR / "evals"


class EvalRunRequest(BaseModel):
    mode: Literal["compiler", "planner"] = "compiler"
    prompt_version: Optional[str] = None


def _ensure_dir() -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    return REPORTS_DIR


def _summary_of(report: dict) -> dict:
    return {
        "id": report["id"],
        "created_at": report["created_at"],
        "dataset": report["dataset"],
        "mode": report["mode"],
        "prompt_version": report["prompt_version"],
        "prompt_hash": report["prompt_hash"],
        "summary": report["summary"],
        "gate_passed": report["gate"]["passed"],
    }


@router.get("/golden")
async def get_golden_dataset():
    cases = load_golden_cases()
    return {
        "dataset": DATASET_VERSION,
        "total": len(cases),
        "cases": [
            {
                "id": item["id"],
                "title": item["title"],
                "category": item["category"],
                "prompt": item["prompt"],
                "layout": item["expected"]["layout"],
                "required_nodes": len(item["expected"]["required_nodes"]),
                "required_edges": len(item["expected"]["required_edges"]),
            }
            for item in cases
        ],
    }


@router.get("/prompts")
async def get_prompt_versions():
    return {"prompts": list_prompts()}


@router.post("", status_code=201)
async def create_evaluation(request: EvalRunRequest):
    try:
        report = await run_evaluation(request.mode, request.prompt_version)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"评估失败：{exc}")
    path = _ensure_dir() / f"{report['id']}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


@router.get("")
async def list_evaluations(limit: int = Query(10, ge=1, le=50)):
    _ensure_dir()
    reports: list[dict] = []
    for path in sorted(REPORTS_DIR.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            reports.append(_summary_of(json.loads(path.read_text(encoding="utf-8"))))
        except (ValueError, OSError, KeyError):
            continue
        if len(reports) >= limit:
            break
    return {"reports": reports}


@router.get("/latest")
async def get_latest_evaluation():
    _ensure_dir()
    paths = sorted(REPORTS_DIR.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in paths:
        try:
            return {"report": json.loads(path.read_text(encoding="utf-8"))}
        except (ValueError, OSError):
            continue
    return {"report": None}


@router.get("/{report_id}")
async def get_evaluation(report_id: str):
    if not all(ch.isalnum() or ch in "-_" for ch in report_id):
        raise HTTPException(status_code=400, detail="Invalid report id")
    path = _ensure_dir() / f"{report_id}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Evaluation report not found")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        raise HTTPException(status_code=500, detail="Failed to load report")
