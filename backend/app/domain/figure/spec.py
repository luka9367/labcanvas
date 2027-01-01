"""FigureSpec: typed intermediate representation for academic diagrams."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

NodeKind = Literal["start", "process", "decision", "end"]


class FigureNode(BaseModel):
    id: str
    label: str
    subtitle: str = ""
    type: NodeKind = "process"


class FigureEdge(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source: str = Field(alias="from")
    target: str = Field(alias="to")
    label: str = ""
    style: Literal["solid", "dashed"] = "solid"


class FigureLayout(BaseModel):
    direction: Literal["LR", "TB"] = "LR"
    layer_gap: int = 92
    sibling_gap: int = 36
    margin_x: int = 60
    margin_y: int = 110


class FigureStyle(BaseModel):
    theme: Literal["academic-light"] = "academic-light"
    accent: str = "#2D48F5"
    ink: str = "#14161A"
    line: str = "#C9C4BA"
    font: str = "Inter"


class FigureSpec(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    schema_version: Literal["1.0"] = Field(default="1.0", alias="schemaVersion")
    title: str = "Figure"
    nodes: list[FigureNode]
    edges: list[FigureEdge] = Field(default_factory=list)
    layout: FigureLayout = Field(default_factory=FigureLayout)
    style: FigureStyle = Field(default_factory=FigureStyle)
    meta: dict[str, Any] = Field(default_factory=dict)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True)


def sanitize_id(raw: Any, fallback: str) -> str:
    text = str(raw or "").strip()
    clean = re.sub(r"[^A-Za-z0-9_-]", "", text)[:48]
    if not clean:
        clean = fallback
    if clean in ("0", "1") or clean[0].isdigit():
        clean = f"n-{clean}"
    return clean


def normalize_node_type(raw: Any) -> NodeKind:
    value = str(raw or "process").strip().lower()
    if value in ("start", "begin", "input", "source", "terminal"):
        return "start"
    if value in ("end", "finish", "output", "sink"):
        return "end"
    if value in ("decision", "condition", "branch", "diamond"):
        return "decision"
    return "process"


def spec_from_plan(plan: dict[str, Any], prompt: str = "") -> tuple[FigureSpec, list[str]]:
    """Normalise and repair a planner output into a validated FigureSpec."""
    repairs: list[str] = []
    raw_nodes = plan.get("nodes") if isinstance(plan.get("nodes"), list) else []
    if not raw_nodes:
        raw_nodes = [
            {"id": "1", "label": "输入", "type": "start"},
            {"id": "2", "label": "处理", "type": "process"},
            {"id": "3", "label": "输出", "type": "end"},
        ]
        repairs.append("模型未返回节点，已使用基础三步模板修复")

    nodes: list[FigureNode] = []
    id_map: dict[str, str] = {}
    used_ids: set[str] = set()
    for index, raw in enumerate(raw_nodes[:24]):
        if not isinstance(raw, dict):
            continue
        original_id = str(raw.get("id") if raw.get("id") is not None else index + 1)
        clean_id = sanitize_id(original_id, f"n{index + 1}")
        if clean_id in used_ids:
            clean_id = f"{clean_id}-{index + 1}"
        used_ids.add(clean_id)
        id_map[original_id] = clean_id
        label = str(raw.get("label") or raw.get("name") or "").strip()[:120]
        if not label:
            label = f"Step {index + 1}"
            repairs.append(f"节点 {clean_id} 缺少标签，已补全")
        subtitle = str(raw.get("subtitle") or "").strip()[:160]
        nodes.append(
            FigureNode(
                id=clean_id,
                label=label,
                subtitle=subtitle,
                type=normalize_node_type(raw.get("type")),
            )
        )

    if not nodes:
        nodes = [FigureNode(id="n-start", label="Start", type="start")]
        repairs.append("未找到合法节点，已创建起始节点")

    node_ids = {node.id for node in nodes}
    edges: list[FigureEdge] = []
    seen_edges: set[tuple[str, str, str]] = set()
    raw_edges = plan.get("edges") if isinstance(plan.get("edges"), list) else []
    for raw in raw_edges[:60]:
        if not isinstance(raw, dict):
            continue
        source = id_map.get(str(raw.get("from") or ""), sanitize_id(raw.get("from"), ""))
        target = id_map.get(str(raw.get("to") or ""), sanitize_id(raw.get("to"), ""))
        if source not in node_ids or target not in node_ids:
            repairs.append(f"已忽略无效连接 {raw.get('from')} → {raw.get('to')}")
            continue
        if source == target:
            repairs.append(f"已忽略自环连接 {source}")
            continue
        label = str(raw.get("label") or "").strip()[:60]
        style = "dashed" if str(raw.get("style") or "").lower() in ("dashed", "dotted") else "solid"
        key = (source, target, label)
        if key in seen_edges:
            continue
        seen_edges.add(key)
        edges.append(FigureEdge(**{"from": source, "to": target, "label": label, "style": style}))

    layout_raw = str(plan.get("layout") or "").strip().lower()
    direction = "TB" if layout_raw in ("vertical", "tb", "top-down", "top_bottom", "vertical_layout") else "LR"
    title = str(plan.get("title") or "").strip()[:100] or prompt.strip().splitlines()[0][:60] or "Figure"
    spec = FigureSpec(title=title, nodes=nodes, edges=edges)
    spec.layout.direction = direction  # type: ignore[assignment]
    return spec, repairs
