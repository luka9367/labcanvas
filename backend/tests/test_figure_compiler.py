"""Tests for the FigureSpec IR, deterministic compiler and quality linter."""

from defusedxml import ElementTree as SafeET

from app.domain.figure.compiler import compile_drawio, compile_svg, compute_layout
from app.domain.figure.quality import lint_figure
from app.domain.figure.spec import FigureSpec, spec_from_plan
from app.services.pipeline.draft_pipeline import DraftPipeline


PLAN = {
    "title": "RAG Pipeline",
    "nodes": [
        {"id": "1", "label": "文档切分", "type": "start"},
        {"id": "2", "label": "向量检索 <test>", "type": "process"},
        {"id": "3", "label": "答案校验", "type": "decision"},
        {"id": "4", "label": "输出", "type": "end"},
    ],
    "edges": [
        {"from": "1", "to": "2"},
        {"from": "2", "to": "3", "label": "top-k"},
        {"from": "3", "to": "4"},
        {"from": "2", "to": "999"},
    ],
    "layout": "horizontal",
}


def test_spec_repairs_and_normalises_plan():
    spec, repairs = spec_from_plan(PLAN, "构建 RAG 方法图")
    assert len(spec.nodes) == 4
    assert len(spec.edges) == 3
    assert any("999" in item for item in repairs)
    assert spec.nodes[1].label == "向量检索 <test>"
    assert spec.layout.direction == "LR"


def test_deterministic_compilers_produce_valid_artifacts():
    spec, repairs = spec_from_plan(PLAN)
    xml = compile_drawio(spec)
    svg = compile_svg(spec)
    assert xml == compile_drawio(spec)
    assert svg == compile_svg(spec)
    assert "&lt;test&gt;" in xml and "&lt;test&gt;" in svg
    SafeET.fromstring(xml)
    SafeET.fromstring(svg)

    layout = compute_layout(spec)
    for box in layout.boxes.values():
        assert 0 <= box.x and box.x + box.w <= layout.width
        assert 0 <= box.y and box.y + box.h <= layout.height

    quality = lint_figure(spec, xml, svg, repairs)
    assert quality["passed"] is True
    assert quality["xml_valid"] is True
    assert quality["overlaps"] == 0
    assert quality["dangling_edges"] == 0
    assert quality["label_coverage"] == 1.0
    assert all(check["status"] == "pass" for check in quality["checks"] if check["id"] != "repairs")


def test_draft_pipeline_compile_includes_spec_svg_and_quality():
    artifact = DraftPipeline.compile(PLAN, "RAG")
    assert "<mxfile" in artifact["xml"]
    assert "<svg" in artifact["svg"]
    assert artifact["figure_spec"]["schemaVersion"] == "1.0"
    assert artifact["quality_report"]["passed"] is True


def test_quality_linter_flags_malformed_xml():
    spec, _ = spec_from_plan(PLAN)
    quality = lint_figure(spec, "<mxfile><unclosed>")
    assert quality["xml_valid"] is False
    assert quality["passed"] is False
    assert quality["score"] < 60


def test_cyclic_and_vertical_layouts_do_not_crash():
    cyclic = {
        "title": "Cycle",
        "layout": "vertical",
        "nodes": [
            {"id": "a", "label": "A"},
            {"id": "b", "label": "B"},
            {"id": "c", "label": "C"},
        ],
        "edges": [
            {"from": "a", "to": "b"},
            {"from": "b", "to": "c"},
            {"from": "c", "to": "a"},
        ],
    }
    spec, _ = spec_from_plan(cyclic)
    assert spec.layout.direction == "TB"
    xml = compile_drawio(spec)
    svg = compile_svg(spec)
    SafeET.fromstring(xml)
    SafeET.fromstring(svg)
    quality = lint_figure(spec, xml, svg)
    assert quality["overlaps"] == 0
