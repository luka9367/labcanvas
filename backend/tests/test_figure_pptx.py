"""PPTX export tests: deterministic 16:9 slide of editable shapes, re-readable by python-pptx."""

import io

from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Emu

from app.domain.figure.compiler import compile_drawio
from app.domain.figure.pptx_export import compile_pptx, pptx_summary
from app.main import app


def sample_spec():
    from app.domain.figure.spec import spec_from_plan

    plan = {
        "title": "Training Pipeline",
        "layout": "LR",
        "nodes": [
            {"id": "s", "label": "Start", "type": "start"},
            {"id": "p", "label": "Preprocess", "subtitle": "clean + normalize"},
            {"id": "d", "label": "Valid?", "type": "decision"},
            {"id": "e", "label": "Deploy", "type": "end"},
        ],
        "edges": [
            {"from": "s", "to": "p"},
            {"from": "p", "to": "d"},
            {"from": "d", "to": "e", "label": "yes", "style": "dashed"},
        ],
    }
    spec, _ = spec_from_plan(plan)
    return spec


def test_compile_pptx_is_valid_and_editable():
    data = compile_pptx(sample_spec())
    assert data[:2] == b"PK"  # OOXML zip container
    summary = pptx_summary(data)
    assert summary["slide_width_emu"] == 12192000
    assert summary["slide_height_emu"] == 6858000
    # 1 title + 4 nodes + 3 edges + 1 edge label
    assert summary["shape_count"] == 9
    joined = " | ".join(summary["texts"])
    for expected in ["Training Pipeline", "Start", "Preprocess", "Valid?", "Deploy", "clean + normalize", "yes"]:
        assert expected in joined


def test_compile_pptx_deterministic():
    assert compile_pptx(sample_spec()) == compile_pptx(sample_spec())


def test_figures_pptx_api_roundtrip():
    with TestClient(app) as client:
        response = client.post("/api/v1/figures/pptx", json={"xml": compile_drawio(sample_spec())})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        )
        deck = Presentation(io.BytesIO(response.content))
        assert deck.slide_width == Emu(12192000)
        texts = " ".join(
            shape.text_frame.text for shape in deck.slides[0].shapes if shape.has_text_frame
        )
        assert "Preprocess" in texts

        bad = client.post("/api/v1/figures/pptx", json={"xml": "<not-xml"})
        assert bad.status_code == 422
