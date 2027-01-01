"""FigureSpec round-trip parsing, quality re-linting and barycenter optimisation tests."""

import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from app.domain.figure.compiler import compile_drawio, compile_svg
from app.domain.figure.roundtrip import optimize_spec, parse_and_lint, spec_from_drawio
from app.domain.figure.spec import FigureSpec, spec_from_plan
from app.main import app


def sample_spec() -> FigureSpec:
    plan = {
        "title": "RAG Pipeline",
        "layout": "LR",
        "nodes": [
            {"id": "q", "label": "Query", "type": "start"},
            {"id": "r", "label": "Retriever", "type": "process"},
            {"id": "g", "label": "Generator", "type": "process"},
            {"id": "a", "label": "Answer", "type": "end"},
        ],
        "edges": [
            {"from": "q", "to": "r"},
            {"from": "r", "to": "g", "label": "top-k"},
            {"from": "g", "to": "a", "style": "dashed"},
        ],
    }
    spec, repairs = spec_from_plan(plan)
    assert repairs == []
    return spec


def test_compile_parse_compile_fidelity():
    spec = sample_spec()
    parsed, repairs = spec_from_drawio(compile_drawio(spec))
    assert repairs == []
    assert parsed.title == spec.title
    assert parsed.layout.direction == "LR"
    assert [node.id for node in parsed.nodes] == [node.id for node in spec.nodes]
    assert [node.label for node in parsed.nodes] == [node.label for node in spec.nodes]
    assert [node.type for node in parsed.nodes] == [node.type for node in spec.nodes]
    assert [(e.source, e.target, e.label, e.style) for e in parsed.edges] == [
        (e.source, e.target, e.label, e.style) for e in spec.edges
    ]
    result = parse_and_lint(compile_drawio(spec))
    assert result["fidelity"]["exact"] is True
    assert result["quality"]["passed"] is True
    assert result["quality"]["score"] == 100
    assert "<svg" in result["svg"]


def test_parse_manually_edited_xml_with_html_labels_and_new_nodes():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<mxfile host="app.diagrams.net">
  <diagram name="Edited flow">
    <mxGraphModel dx="1200" dy="600" grid="0" page="0">
      <root>
        <mxCell id="0" />
        <mxCell id="1" parent="0" />
        <mxCell id="figure-title" value="Edited flow" style="text;html=1;" vertex="1" parent="1">
          <mxGeometry x="60" y="28" width="720" height="40" as="geometry" />
        </mxCell>
        <mxCell id="n-input" value="&lt;b&gt;Input&lt;/b&gt; data" style="rounded=1;fillColor=#EEF1FF;" vertex="1" parent="1">
          <mxGeometry x="60" y="120" width="150" height="64" as="geometry" />
        </mxCell>
        <mxCell id="n-check" value="Check?" style="rhombus;fillColor=#FFF4E5;" vertex="1" parent="1">
          <mxGeometry x="300" y="120" width="150" height="92" as="geometry" />
        </mxCell>
        <mxCell id="n-done" value="Done" style="rounded=1;fillColor=#14161A;fontColor=#FFFFFF;" vertex="1" parent="1">
          <mxGeometry x="540" y="120" width="150" height="64" as="geometry" />
        </mxCell>
        <mxCell id="e-0" value="yes" style="edgeStyle=orthogonalEdgeStyle;dashed=1;" edge="1" parent="1" source="n-check" target="n-done">
          <mxGeometry relative="1" as="geometry" />
        </mxCell>
        <mxCell id="e-ghost" value="dangling" style="edgeStyle=orthogonalEdgeStyle;" edge="1" parent="1" source="n-input" target="n-missing">
          <mxGeometry relative="1" as="geometry" />
        </mxCell>
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>"""
    spec, repairs = spec_from_drawio(xml)
    assert spec.title == "Edited flow"
    assert [node.label for node in spec.nodes] == ["Input data", "Check?", "Done"]
    assert [node.type for node in spec.nodes] == ["start", "decision", "end"]
    assert len(spec.edges) == 1
    assert spec.edges[0].style == "dashed"
    assert spec.edges[0].label == "yes"
    assert any("无效连接" in item for item in repairs)

    result = parse_and_lint(xml)
    assert result["quality"]["score"] < 100
    assert result["quality"]["repairs"] == repairs
    ET.fromstring(result["drawio_xml"])


def test_barycenter_optimizer_reduces_crossings_deterministically():
    plan = {
        "title": "Crossing graph",
        "layout": "LR",
        "nodes": [
            {"id": "a", "label": "A"}, {"id": "b", "label": "B"},
            {"id": "m1", "label": "M1"}, {"id": "m2", "label": "M2"},
            {"id": "x", "label": "X"}, {"id": "y", "label": "Y"},
        ],
        "edges": [
            {"from": "a", "to": "m2"}, {"from": "b", "to": "m1"},
            {"from": "m1", "to": "y"}, {"from": "m2", "to": "x"},
        ],
    }
    spec, _ = spec_from_plan(plan)
    optimized, metrics = optimize_spec(spec)
    assert metrics["crossings_before"] > metrics["crossings_after"]
    assert metrics["crossings_after"] == 0
    assert metrics["improved"] is True
    # Deterministic: rerunning on the optimised spec yields the same ordering.
    second, second_metrics = optimize_spec(optimized)
    assert [n.id for n in second.nodes] == [n.id for n in optimized.nodes]
    assert second_metrics["crossings_after"] == 0
    assert "<svg" in compile_svg(optimized)


def test_figures_api_parse_and_optimize():
    with TestClient(app) as client:
        bad = client.post("/api/v1/figures/parse", json={"xml": "<broken"})
        assert bad.status_code == 422

        parsed = client.post("/api/v1/figures/parse", json={"xml": compile_drawio(sample_spec())})
        assert parsed.status_code == 200
        body = parsed.json()
        assert body["success"] is True
        assert body["fidelity"]["exact"] is True
        assert body["quality"]["passed"] is True

        optimized = client.post("/api/v1/figures/optimize", json={"spec": sample_spec().dump()})
        assert optimized.status_code == 200
        assert optimized.json()["quality"]["passed"] is True
        assert optimized.json()["metrics"]["crossings_after"] == 0
