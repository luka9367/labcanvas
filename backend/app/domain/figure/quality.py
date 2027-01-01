"""Deterministic quality linting for compiled FigureSpec artifacts."""

from __future__ import annotations

from typing import Any

from defusedxml import ElementTree as SafeET

from app.domain.figure.compiler import compute_layout
from app.domain.figure.spec import FigureSpec


def _rect_overlap(a, b, margin: int = 2) -> bool:
    return not (
        a.x + a.w + margin <= b.x
        or b.x + b.w + margin <= a.x
        or a.y + a.h + margin <= b.y
        or b.y + b.h + margin <= a.y
    )


def lint_figure(
    spec: FigureSpec,
    drawio_xml: str,
    svg: str = "",
    repairs: list[str] | None = None,
) -> dict[str, Any]:
    repairs = repairs or []
    checks: list[dict[str, str]] = []
    issues: list[str] = []
    score = 100

    xml_valid = True
    try:
        SafeET.fromstring(drawio_xml)
    except Exception as exc:
        xml_valid = False
        score -= 50
        issues.append(f"draw.io XML 解析失败：{exc}")
    checks.append({
        "id": "xml_valid",
        "label": "draw.io XML 结构有效",
        "status": "pass" if xml_valid else "fail",
        "detail": "可被标准 XML 解析器打开" if xml_valid else "XML 存在语法错误",
    })

    node_ids = {node.id for node in spec.nodes}
    dangling_edges = sum(1 for edge in spec.edges if edge.source not in node_ids or edge.target not in node_ids)
    if dangling_edges:
        score -= dangling_edges * 15
        issues.append(f"{dangling_edges} 条边引用了不存在的节点")
    checks.append({
        "id": "graph_integrity",
        "label": "节点与连接完整",
        "status": "pass" if dangling_edges == 0 else "fail",
        "detail": f"{len(spec.nodes)} 个节点 · {len(spec.edges)} 条连接",
    })

    layout = compute_layout(spec)
    boxes = list(layout.boxes.values())
    overlaps = 0
    for i, first in enumerate(boxes):
        for second in boxes[i + 1 :]:
            if _rect_overlap(first, second):
                overlaps += 1
    if overlaps:
        score -= overlaps * 15
        issues.append(f"检测到 {overlaps} 处节点重叠")
    checks.append({
        "id": "overlap",
        "label": "无节点重叠",
        "status": "pass" if overlaps == 0 else "fail",
        "detail": "确定性分层布局" if overlaps == 0 else f"{overlaps} 处重叠",
    })

    empty_labels = sum(1 for node in spec.nodes if not node.label.strip())
    if empty_labels:
        score -= empty_labels * 10
        issues.append(f"{empty_labels} 个节点缺少标签")
    label_coverage = (len(spec.nodes) - empty_labels) / max(1, len(spec.nodes))
    checks.append({
        "id": "labels",
        "label": "节点标签完整",
        "status": "pass" if empty_labels == 0 else "warn",
        "detail": f"覆盖率 {label_coverage:.0%}",
    })

    out_of_bounds = sum(
        1 for box in boxes
        if box.x < 0 or box.y < 0 or box.x + box.w > layout.width or box.y + box.h > layout.height
    )
    if out_of_bounds:
        score -= out_of_bounds * 5
        issues.append(f"{out_of_bounds} 个节点超出画布边界")
    checks.append({
        "id": "bounds",
        "label": "布局位于画布内",
        "status": "pass" if out_of_bounds == 0 else "warn",
        "detail": f"{layout.width} × {layout.height}",
    })

    if repairs:
        score -= min(6, len(repairs) * 2)
        issues.extend(repairs)
        checks.append({
            "id": "repairs",
            "label": "自动修复记录",
            "status": "warn",
            "detail": f"{len(repairs)} 项结构修复",
        })

    if svg and ("<svg" not in svg or "</svg>" not in svg):
        score -= 20
        issues.append("SVG 产物结构异常")

    score = max(0, min(100, score))
    passed = xml_valid and overlaps == 0 and dangling_edges == 0 and empty_labels == 0 and score >= 85
    return {
        "score": score,
        "passed": passed,
        "xml_valid": xml_valid,
        "node_count": len(spec.nodes),
        "edge_count": len(spec.edges),
        "overlaps": overlaps,
        "dangling_edges": dangling_edges,
        "label_coverage": round(label_coverage, 3),
        "repairs": repairs,
        "issues": issues,
        "checks": checks,
        "layout": {"width": layout.width, "height": layout.height, "direction": spec.layout.direction},
    }
