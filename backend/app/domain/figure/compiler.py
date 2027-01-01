"""Deterministic layout + draw.io XML / SVG compilers for FigureSpec."""

from __future__ import annotations

import html
from collections import defaultdict, deque
from dataclasses import dataclass

from app.domain.figure.spec import FigureSpec, FigureNode


@dataclass(frozen=True)
class Box:
    id: str
    x: int
    y: int
    w: int
    h: int
    label: str
    subtitle: str
    type: str


@dataclass(frozen=True)
class LayoutResult:
    boxes: dict[str, Box]
    width: int
    height: int
    title: str


def _node_size(node: FigureNode) -> tuple[int, int]:
    length = len(node.label)
    if node.type == "decision":
        return (max(150, min(210, 24 * length + 60)), 92)
    width = max(150, min(248, 18 * length + 56))
    height = 76 if length > 18 or node.subtitle else 64
    if node.type in ("start", "end"):
        height = max(height, 64)
    return (width, height)


def _assign_layers(spec: FigureSpec) -> dict[str, int]:
    node_ids = [node.id for node in spec.nodes]
    outgoing: dict[str, list[str]] = defaultdict(list)
    indegree: dict[str, int] = {node_id: 0 for node_id in node_ids}
    for edge in spec.edges:
        outgoing[edge.source].append(edge.target)
        indegree[edge.target] = indegree.get(edge.target, 0) + 1

    layers: dict[str, int] = {node_id: 0 for node_id in node_ids}
    queue = deque(node_id for node_id in node_ids if indegree[node_id] == 0)
    visited = 0
    while queue:
        current = queue.popleft()
        visited += 1
        for target in outgoing.get(current, []):
            layers[target] = max(layers.get(target, 0), layers[current] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)

    # Remaining nodes participate in cycles: place them in deterministic trailing layers.
    remaining = [node_id for node_id in node_ids if indegree.get(node_id, 0) > 0]
    if remaining:
        base = (max(layers.values(), default=0) + 1)
        for index, node_id in enumerate(remaining):
            layers[node_id] = base + (index // 3)
    return layers


def compute_layout(spec: FigureSpec) -> LayoutResult:
    """Compute non-overlapping layered coordinates shared by all renderers."""
    layers = _assign_layers(spec)
    nodes_by_id = {node.id: node for node in spec.nodes}
    columns: dict[int, list[FigureNode]] = defaultdict(list)
    for node in spec.nodes:
        columns[layers[node.id]].append(node)
    layer_indices = sorted(columns)

    if spec.layout.direction == "TB":
        row_heights = {idx: max(_node_size(node)[1] for node in columns[idx]) for idx in layer_indices}
        total_height = sum(row_heights.values()) + spec.layout.sibling_gap * max(0, len(layer_indices) - 1)
        max_row_width = max(
            sum(_node_size(node)[0] for node in columns[idx]) + spec.layout.sibling_gap * max(0, len(columns[idx]) - 1)
            for idx in layer_indices
        )
        width = max(720, max_row_width + spec.layout.margin_x * 2)
        height = total_height + spec.layout.margin_y + 70
        boxes: dict[str, Box] = {}
        y = spec.layout.margin_y
        for idx in layer_indices:
            row = columns[idx]
            row_width = sum(_node_size(node)[0] for node in row) + spec.layout.sibling_gap * max(0, len(row) - 1)
            x = (width - row_width) // 2
            for node in row:
                w, h = _node_size(node)
                boxes[node.id] = Box(node.id, x, y, w, h, node.label, node.subtitle, node.type)
                x += w + spec.layout.sibling_gap
            y += row_heights[idx] + spec.layout.layer_gap
        return LayoutResult(boxes, width, y - spec.layout.layer_gap + 70, spec.title)

    column_widths = {idx: max(_node_size(node)[0] for node in columns[idx]) for idx in layer_indices}
    total_width = sum(column_widths.values()) + spec.layout.layer_gap * max(0, len(layer_indices) - 1)
    max_column_height = max(
        sum(_node_size(node)[1] for node in columns[idx]) + spec.layout.sibling_gap * max(0, len(columns[idx]) - 1)
        for idx in layer_indices
    )
    width = total_width + spec.layout.margin_x * 2
    height = max(360, max_column_height + spec.layout.margin_y + 70)
    boxes = {}
    x = spec.layout.margin_x
    for idx in layer_indices:
        col = columns[idx]
        col_height = sum(_node_size(node)[1] for node in col) + spec.layout.sibling_gap * max(0, len(col) - 1)
        y = spec.layout.margin_y + max(0, (height - spec.layout.margin_y - 70 - col_height) // 2)
        for node in col:
            w, h = _node_size(node)
            boxes[node.id] = Box(node.id, x, y, w, h, node.label, node.subtitle, node.type)
            y += h + spec.layout.sibling_gap
        x += column_widths[idx] + spec.layout.layer_gap
    return LayoutResult(boxes, width, height, spec.title)


def _drawio_style(box: Box, accent: str, ink: str, line: str) -> str:
    base = (
        "whiteSpace=wrap;html=1;align=center;verticalAlign=middle;"
        "fontFamily=Inter; fontSize=13; fontStyle=0; spacing=8;"
    )
    if box.type == "decision":
        return base + "rhombus;fillColor=#FFF4E5;strokeColor=#D9822B;fontColor=#7A4A13;"
    if box.type == "start":
        return base + f"rounded=1;arcSize=24;fillColor=#EEF1FF;strokeColor={accent};fontColor={ink};fontStyle=1;"
    if box.type == "end":
        return base + f"rounded=1;arcSize=24;fillColor={ink};strokeColor={ink};fontColor=#FFFFFF;fontStyle=1;"
    return base + f"rounded=0;fillColor=#FFFFFF;strokeColor={line};fontColor={ink};"


def cell_id(prefix: str, raw: str) -> str:
    return f"{prefix}-{raw}"


def compile_drawio(spec: FigureSpec) -> str:
    """Emit standards-compliant draw.io XML from a FigureSpec."""
    layout = compute_layout(spec)
    esc = html.escape
    cells = ['<mxCell id="0" />', '<mxCell id="1" parent="0" />']
    cells.append(
        f'<mxCell id="figure-title" value="{esc(layout.title, quote=True)}" '
        'style="text;html=1;align=left;verticalAlign=middle;fontFamily=Inter;fontSize=20;fontStyle=1;'
        f'fontColor={spec.style.ink};" vertex="1" parent="1">'
        '<mxGeometry x="60" y="28" width="720" height="40" as="geometry" /></mxCell>'
    )
    for node in spec.nodes:
        box = layout.boxes[node.id]
        style = _drawio_style(box, spec.style.accent, spec.style.ink, spec.style.line)
        cells.append(
            f'<mxCell id="{esc(cell_id("n", node.id), quote=True)}" '
            f'value="{esc(box.label, quote=True)}" style="{esc(style, quote=True)}" vertex="1" parent="1">'
            f'<mxGeometry x="{box.x}" y="{box.y}" width="{box.w}" height="{box.h}" as="geometry" />'
            '</mxCell>'
        )
    for index, edge in enumerate(spec.edges):
        dashed = "dashed=1;" if edge.style == "dashed" else ""
        edge_style = (
            "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;"
            "html=1;endArrow=block;endFill=1;strokeWidth=1.6;"
            f"strokeColor=#8C8580;fontFamily=Inter;fontSize=11;fontColor=#6B7280;{dashed}"
        )
        cells.append(
            f'<mxCell id="e-{index}" value="{esc(edge.label, quote=True)}" '
            f'style="{esc(edge_style, quote=True)}" edge="1" parent="1" '
            f'source="{esc(cell_id("n", edge.source), quote=True)}" '
            f'target="{esc(cell_id("n", edge.target), quote=True)}">'
            '<mxGeometry relative="1" as="geometry" /></mxCell>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<mxfile host="LabCanvas" version="{spec.schema_version}">\n'
        f'  <diagram name="{esc(layout.title, quote=True)}">\n'
        f'    <mxGraphModel dx="{layout.width}" dy="{layout.height}" grid="0" page="0" '
        f'pageWidth="{layout.width}" pageHeight="{layout.height}" background="#FFFFFF">\n'
        '      <root>\n'
        + '\n'.join(f'        {cell}' for cell in cells)
        + '\n      </root>\n    </mxGraphModel>\n  </diagram>\n</mxfile>\n'
    )


def _wrap_text(text: str, max_chars: int = 14) -> list[str]:
    text = text.strip()
    if not text:
        return []
    lines: list[str] = []
    current = ""
    for char in text:
        current += char
        if len(current) >= max_chars:
            lines.append(current)
            current = ""
    if current:
        lines.append(current)
    return lines[:3]


def compile_svg(spec: FigureSpec) -> str:
    """Emit a self-contained SVG preview/export from the same layout as draw.io XML."""
    layout = compute_layout(spec)
    esc = html.escape
    accent, ink, line = spec.style.accent, spec.style.ink, spec.style.line
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{layout.width}" height="{layout.height}" '
        f'viewBox="0 0 {layout.width} {layout.height}" role="img" aria-label="{esc(layout.title, quote=True)}">',
        '<defs><marker id="lc-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        'markerHeight="7" orient="auto-start-reverse"><path d="M 0 1 L 9 5 L 0 9 z" fill="#8C8580"/></marker></defs>',
        f'<rect width="{layout.width}" height="{layout.height}" fill="#FFFFFF"/>',
        f'<text x="60" y="54" font-family="Inter, sans-serif" font-size="20" font-weight="700" fill="{ink}">{esc(layout.title)}</text>',
        '<text x="60" y="74" font-family="Inter, sans-serif" font-size="10" letter-spacing="1.4" fill="#99948A">GENERATED BY LABCANVAS · DETERMINISTIC COMPILER</text>',
    ]
    # Edges under nodes
    for edge in spec.edges:
        src = layout.boxes.get(edge.source)
        dst = layout.boxes.get(edge.target)
        if src is None or dst is None:
            continue
        if spec.layout.direction == "TB":
            x1, y1 = src.x + src.w / 2, src.y + src.h
            x2, y2 = dst.x + dst.w / 2, dst.y
        else:
            x1, y1 = src.x + src.w, src.y + src.h / 2
            x2, y2 = dst.x, dst.y + dst.h / 2
        if x2 < x1:
            mid_y = min(y1, y2) - 24
            path = f"M {x1:.1f} {y1:.1f} C {(x1+x2)/2:.1f} {mid_y:.1f}, {(x1+x2)/2:.1f} {mid_y:.1f}, {x2:.1f} {y2:.1f}"
        else:
            cx = (x1 + x2) / 2
            path = f"M {x1:.1f} {y1:.1f} C {cx:.1f} {y1:.1f}, {cx:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
        dash = ' stroke-dasharray="6 4"' if edge.style == "dashed" else ""
        parts.append(
            f'<path d="{path}" fill="none" stroke="#8C8580" stroke-width="1.6" '
            f'marker-end="url(#lc-arrow)"{dash}/>'
        )
        if edge.label:
            lx, ly = (x1 + x2) / 2, (y1 + y2) / 2 - 8
            parts.append(
                f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" font-family="Inter, sans-serif" '
                f'font-size="10" fill="#6B7280">{esc(edge.label)}</text>'
            )

    # Nodes
    for node in spec.nodes:
        box = layout.boxes[node.id]
        cx, cy = box.x + box.w / 2, box.y + box.h / 2
        if node.type == "decision":
            points = f"{cx:.1f},{box.y} {box.x+box.w},{cy:.1f} {cx:.1f},{box.y+box.h} {box.x},{cy:.1f}"
            parts.append(f'<polygon points="{points}" fill="#FFF4E5" stroke="#D9822B" stroke-width="1.5"/>')
            text_color = "#7A4A13"
        else:
            if node.type == "start":
                fill, stroke, text_color, rx = "#EEF1FF", accent, ink, 14
            elif node.type == "end":
                fill, stroke, text_color, rx = ink, ink, "#FFFFFF", 14
            else:
                fill, stroke, text_color, rx = "#FFFFFF", line, ink, 4
            parts.append(
                f'<rect x="{box.x}" y="{box.y}" width="{box.w}" height="{box.h}" rx="{rx}" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
            )
        lines = _wrap_text(box.label, 13 if box.w < 190 else 16)
        start_y = cy - (len(lines) - 1) * 8
        for idx, line_text in enumerate(lines):
            parts.append(
                f'<text x="{cx:.1f}" y="{start_y + idx * 16:.1f}" text-anchor="middle" '
                f'dominant-baseline="middle" font-family="Inter, sans-serif" font-size="13" '
                f'font-weight="600" fill="{text_color}">{esc(line_text)}</text>'
            )
        if box.subtitle:
            parts.append(
                f'<text x="{cx:.1f}" y="{box.y + box.h - 12}" text-anchor="middle" '
                f'font-family="Inter, sans-serif" font-size="10" fill="#8C8580">{esc(box.subtitle[:48])}</text>'
            )

    parts.append('</svg>')
    return '\n'.join(parts)
