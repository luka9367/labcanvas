"""draw.io XML ↔ FigureSpec round-trip parsing and barycenter layout optimisation."""

from __future__ import annotations

import html
import re
from collections import defaultdict
from typing import Any

from defusedxml import ElementTree as SafeET

from app.domain.figure.compiler import _assign_layers, compile_drawio, compile_svg
from app.domain.figure.quality import lint_figure
from app.domain.figure.spec import FigureSpec, sanitize_id, spec_from_plan

MAX_XML_BYTES = 2_000_000
MAX_VERTICES = 80
TAG_RE = re.compile(r"<[^>]+>")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _clean_value(raw: str | None) -> str:
    text = html.unescape(raw or "")
    text = TAG_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_style(style: str | None) -> dict[str, str]:
    result: dict[str, str] = {}
    for part in (style or "").split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            key, value = part.split("=", 1)
            result.setdefault(key.strip().lower(), value.strip().lower())
        else:
            result.setdefault(part.lower(), "")
    return result


def _node_type_from_style(style: dict[str, str], ink: str = "#14161a") -> str:
    shape = style.get("shape", "")
    if "rhombus" in shape or "rhombus" in style:
        return "decision"
    fill = style.get("fillcolor", "")
    if fill == "#eef1ff" or style.get("fontstyle") == "1" and fill != ink:
        return "start"
    if fill == ink.lower() or fill == "#ffffff" and style.get("fontcolor") == "#ffffff":
        return "end"
    if "rounded=1" in style:
        return "start"
    return "process"


def _strip_prefix(raw: str) -> str:
    value = (raw or "").strip()
    if value.startswith("n-"):
        value = value[2:]
    return sanitize_id(value, "node")


def spec_from_drawio(xml_text: str) -> tuple[FigureSpec, list[str]]:
    """Parse draw.io XML back into a normalised FigureSpec, recording every repair."""
    if not xml_text or not xml_text.strip():
        raise ValueError("XML 内容为空")
    if len(xml_text.encode("utf-8")) > MAX_XML_BYTES:
        raise ValueError("XML 超过 2MB 上限")
    try:
        root = SafeET.fromstring(xml_text)
    except Exception as exc:
        raise ValueError(f"无法解析 draw.io XML：{exc}") from exc

    repairs: list[str] = []
    diagram_name = ""
    dx = 0
    dy = 0
    for element in root.iter():
        tag = _local(element.tag)
        if tag == "diagram" and element.attrib.get("name"):
            diagram_name = element.attrib["name"].strip()
        elif tag == "mxGraphModel":
            try:
                dx = int(float(element.attrib.get("dx") or 0))
                dy = int(float(element.attrib.get("dy") or 0))
            except ValueError:
                dx = dy = 0

    vertices: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    title = diagram_name
    for element in root.iter():
        if _local(element.tag) != "mxCell":
            continue
        attrib = element.attrib
        cell_id = attrib.get("id", "")
        if cell_id in ("0", "1"):
            continue
        value = _clean_value(attrib.get("value"))
        if cell_id == "figure-title" or attrib.get("style", "").startswith("text;html=1;"):
            if value and not title:
                title = value
            continue
        style = _parse_style(attrib.get("style"))
        geom = next((child for child in element if _local(child.tag) == "mxGeometry"), None)
        geometry = {}
        if geom is not None:
            for key in ("x", "y", "width", "height"):
                try:
                    geometry[key] = float(geom.attrib.get(key, 0))
                except ValueError:
                    geometry[key] = 0.0
        if attrib.get("edge") == "1" or "edgeStyle" in style or (
            attrib.get("source") and attrib.get("target")
        ):
            edges.append({
                "source": _strip_prefix(attrib.get("source") or ""),
                "target": _strip_prefix(attrib.get("target") or ""),
                "label": value,
                "style": "dashed" if "dashed" in style or "dotted" in style else "solid",
            })
        elif attrib.get("vertex") == "1" or value:
            vertices.append({
                "raw_id": cell_id,
                "id": _strip_prefix(cell_id or f"n{len(vertices) + 1}"),
                "label": value,
                "type": _node_type_from_style(style),
                "x": geometry.get("x", 0.0),
                "y": geometry.get("y", 0.0),
            })

    if len(vertices) > MAX_VERTICES:
        raise ValueError(f"节点数量超过 {MAX_VERTICES} 上限，无法回导")

    # Deduplicate identifiers while preserving deterministic ordering.
    seen: set[str] = set()
    id_map: dict[str, str] = {}
    unique_vertices: list[dict[str, Any]] = []
    for index, vertex in enumerate(vertices):
        clean = vertex["id"]
        if clean in seen:
            clean = sanitize_id(f"{clean}-{index + 1}", f"n{index + 1}")
            repairs.append(f"重复节点 ID {vertex['id']} 已重命名为 {clean}")
        seen.add(clean)
        id_map[vertex["raw_id"]] = clean
        id_map[vertex["id"]] = clean
        unique_vertices.append({**vertex, "id": clean})

    if not unique_vertices:
        raise ValueError("未在 XML 中找到任何可回导的节点")

    # Infer layout direction from geometry spread (falling back to model dimensions).
    xs = [item["x"] for item in unique_vertices]
    ys = [item["y"] for item in unique_vertices]
    x_spread = max(xs) - min(xs) if xs else 0
    y_spread = max(ys) - min(ys) if ys else 0
    direction = "TB" if (y_spread > x_spread * 1.2) or (dy > dx * 1.3 and x_spread == y_spread) else "LR"
    unique_vertices.sort(key=lambda item: (item["y"], item["x"]) if direction == "TB" else (item["x"], item["y"]))

    plan = {
        "title": title or "Imported Figure",
        "layout": direction,
        "nodes": [
            {"id": item["id"], "label": item["label"], "type": item["type"]}
            for item in unique_vertices
        ],
        "edges": [
            {
                "from": id_map.get(edge["source"], sanitize_id(edge["source"], "")),
                "to": id_map.get(edge["target"], sanitize_id(edge["target"], "")),
                "label": edge["label"],
                "style": edge["style"],
            }
            for edge in edges
        ],
    }
    spec, plan_repairs = spec_from_plan(plan, "")
    repairs.extend(plan_repairs)
    if len(edges) != len(spec.edges):
        repairs.append(f"已忽略 {len(edges) - len(spec.edges)} 条无效或重复连接")
    return spec, repairs


def _count_crossings(spec: FigureSpec) -> int:
    """Count order inversions on edges spanning different adjacent layers."""
    layers = _assign_layers(spec)
    columns: dict[int, list[str]] = defaultdict(list)
    for node in spec.nodes:
        columns[layers[node.id]].append(node.id)
    pos = {node_id: index for column in columns.values() for index, node_id in enumerate(column)}
    crossings = 0
    edge_list = [edge for edge in spec.edges if edge.source in pos and edge.target in pos]
    for i, first in enumerate(edge_list):
        for second in edge_list[i + 1 :]:
            if first.source == second.source or first.target == second.target:
                continue
            la, lb = layers[first.source], layers[second.source]
            if la == lb or layers[first.target] == layers[second.target]:
                continue
            if la > lb:
                first, second = second, first
            if pos[first.source] < pos[second.source] and pos[first.target] > pos[second.target]:
                crossings += 1
    return crossings


def _barycenter_order(spec: FigureSpec, forward: bool = True) -> dict[int, list[str]]:
    layers = _assign_layers(spec)
    columns: dict[int, list[str]] = defaultdict(list)
    for node in spec.nodes:
        columns[layers[node.id]].append(node.id)
    keys = sorted(columns)
    neighbors: dict[str, list[str]] = defaultdict(list)
    for edge in spec.edges:
        if edge.source not in layers or edge.target not in layers:
            continue
        if forward:
            neighbors[edge.target].append(edge.source)
        else:
            neighbors[edge.source].append(edge.target)

    order = {key: list(columns[key]) for key in keys}
    pos = {node_id: index for column in order.values() for index, node_id in enumerate(column)}
    sweep = keys if forward else list(reversed(keys))
    for layer_idx in sweep:
        if layer_idx == (keys[0] if forward else keys[-1]):
            continue
        scored = []
        for node_id in order[layer_idx]:
            adjacent = [pos[item] for item in neighbors[node_id] if item in pos]
            mean = sum(adjacent) / len(adjacent) if adjacent else pos[node_id]
            scored.append((mean, pos[node_id], node_id))
        scored.sort()
        order[layer_idx] = [item[2] for item in scored]
        pos = {node_id: index for column in order.values() for index, node_id in enumerate(column)}
    return order


def _with_order(spec: FigureSpec, order: dict[int, list[str]]) -> FigureSpec:
    layers = _assign_layers(spec)
    by_id = {node.id: node for node in spec.nodes}
    ordered_ids = [node_id for layer in sorted(order) for node_id in order[layer]]
    ordered_ids.extend(node.id for node in spec.nodes if node.id not in set(ordered_ids))
    nodes = [by_id[node_id] for node_id in ordered_ids if node_id in by_id]
    return spec.model_copy(update={
        "nodes": nodes,
        "layout": spec.layout.model_copy(update={"direction": spec.layout.direction}),
    })


def optimize_spec(spec: FigureSpec) -> tuple[FigureSpec, dict[str, Any]]:
    """Deterministic 2-pass barycenter ordering that minimises edge crossings."""
    before = _count_crossings(spec)
    candidates = [_with_order(spec, _barycenter_order(spec, True)), _with_order(spec, _barycenter_order(spec, False))]
    candidates.append(_with_order(candidates[0], _barycenter_order(candidates[0], False)))
    best = min(candidates, key=lambda item: (_count_crossings(item), [node.id for node in item.nodes]))
    after = _count_crossings(best)
    return best, {
        "crossings_before": before,
        "crossings_after": after,
        "improved": after < before,
        "order_changed": [node.id for node in spec.nodes] != [node.id for node in best.nodes],
    }


def parse_and_lint(xml_text: str) -> dict[str, Any]:
    """Parse edited XML, recompile deterministically and return quality + fidelity."""
    spec, repairs = spec_from_drawio(xml_text)
    compiled = compile_drawio(spec)
    svg = compile_svg(spec)
    parsed_again, _ = spec_from_drawio(compiled)
    fidelity = {
        "exact": (
            [n.id for n in spec.nodes] == [n.id for n in parsed_again.nodes]
            and [(e.source, e.target, e.label, e.style) for e in spec.edges]
            == [(e.source, e.target, e.label, e.style) for e in parsed_again.edges]
        ),
        "node_count": len(spec.nodes),
        "edge_count": len(spec.edges),
    }
    return {
        "spec": spec.dump(),
        "repairs": repairs,
        "fidelity": fidelity,
        "quality": lint_figure(spec, compiled, svg, repairs),
        "drawio_xml": compiled,
        "svg": svg,
    }
