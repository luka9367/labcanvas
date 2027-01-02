"""Deterministic FigureSpec → PPTX compiler: one 16:9 slide of editable shapes."""

from __future__ import annotations

import io
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from app.domain.figure.compiler import compute_layout
from app.domain.figure.spec import FigureSpec

SLIDE_WIDTH_EMU = 12_192_000   # 13.333 in (16:9)
SLIDE_HEIGHT_EMU = 6_858_000   # 7.5 in
PX_TO_EMU = 9_525             # 96 dpi
MARGIN_PX = 40
TITLE_BAND_PX = 70
FONT = "Inter"


def _rgb(hex_color: str) -> RGBColor:
    value = (hex_color or "#000000").lstrip("#")
    if len(value) != 6:
        value = "14161A"
    return RGBColor.from_string(value.upper())


def _add_arrow(line: Any) -> None:
    ln = line._get_or_add_ln()
    if ln.find(qn("a:tailEnd")) is None:
        tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
        ln.append(tail)


def _set_text(shape: Any, *, text: str, size: int, bold: bool, color: RGBColor, subtitle: str = "") -> None:
    frame = shape.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = Emu(45_720)
    frame.margin_right = Emu(45_720)
    frame.margin_top = Emu(22_860)
    frame.margin_bottom = Emu(22_860)
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    run = paragraph.add_run()
    run.text = text
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    if subtitle:
        sub = frame.add_paragraph()
        sub.alignment = PP_ALIGN.CENTER
        sub_run = sub.add_run()
        sub_run.text = subtitle[:48]
        sub_run.font.name = FONT
        sub_run.font.size = Pt(max(8, size - 4))
        sub_run.font.color.rgb = RGBColor.from_string("8C8580")


def compile_pptx(spec: FigureSpec) -> bytes:
    """Render the shared layered layout into an editable PowerPoint slide."""
    layout = compute_layout(spec)
    prs = Presentation()
    prs.slide_width = Emu(SLIDE_WIDTH_EMU)
    prs.slide_height = Emu(SLIDE_HEIGHT_EMU)
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    usable_w = SLIDE_WIDTH_EMU - 2 * MARGIN_PX * PX_TO_EMU
    usable_h = SLIDE_HEIGHT_EMU - (TITLE_BAND_PX + MARGIN_PX) * PX_TO_EMU
    scale = min(usable_w / max(1, layout.width * PX_TO_EMU), usable_h / max(1, layout.height * PX_TO_EMU), 1.0)
    scale *= 0.94  # breathing room
    offset_x = int((SLIDE_WIDTH_EMU - layout.width * PX_TO_EMU * scale) / 2)
    offset_y = TITLE_BAND_PX * PX_TO_EMU + int(
        max(0, (usable_h - layout.height * PX_TO_EMU * scale) / 2)
    )

    def to_emu_x(px: int) -> Emu:
        return Emu(offset_x + int(px * PX_TO_EMU * scale))

    def to_emu_y(px: int) -> Emu:
        return Emu(offset_y + int(px * PX_TO_EMU * scale))

    title_box = slide.shapes.add_textbox(
        Emu(MARGIN_PX * PX_TO_EMU), Emu(int(22 * PX_TO_EMU)),
        Emu(SLIDE_WIDTH_EMU - 2 * MARGIN_PX * PX_TO_EMU), Emu(int(48 * PX_TO_EMU)),
    )
    title_box.text_frame.word_wrap = True
    paragraph = title_box.text_frame.paragraphs[0]
    run = paragraph.add_run()
    run.text = layout.title
    run.font.name = FONT
    run.font.size = Pt(22)
    run.font.bold = True
    run.font.color.rgb = _rgb(spec.style.ink)

    nodes_by_id = {node.id: node for node in spec.nodes}
    for node in spec.nodes:
        box = layout.boxes[node.id]
        if node.type == "decision":
            shape = slide.shapes.add_shape(
                MSO_SHAPE.DIAMOND, to_emu_x(box.x), to_emu_y(box.y),
                Emu(int(box.w * PX_TO_EMU * scale)), Emu(int(box.h * PX_TO_EMU * scale)),
            )
            shape.fill.solid()
            shape.fill.fore_color.rgb = _rgb("#FFF4E5")
            shape.line.color.rgb = _rgb("#D9822B")
            shape.line.width = Pt(1.2)
            _set_text(shape, text=box.label, size=11, bold=True, color=_rgb("#7A4A13"))
        else:
            is_start = node.type == "start"
            is_end = node.type == "end"
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE if is_start or is_end else MSO_SHAPE.RECTANGLE,
                to_emu_x(box.x), to_emu_y(box.y),
                Emu(int(box.w * PX_TO_EMU * scale)), Emu(int(box.h * PX_TO_EMU * scale)),
            )
            if is_start or is_end:
                shape.adjustments[0] = 0.24
            shape.fill.solid()
            shape.fill.fore_color.rgb = _rgb("#EEF1FF" if is_start else (spec.style.ink if is_end else "#FFFFFF"))
            shape.line.color.rgb = _rgb(spec.style.accent if is_start else (spec.style.ink if is_end else spec.style.line))
            shape.line.width = Pt(1.2)
            _set_text(
                shape,
                text=box.label,
                size=12,
                bold=is_start or is_end,
                color=_rgb(spec.style.ink if not is_end else "#FFFFFF"),
                subtitle=box.subtitle,
            )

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
        connector = slide.shapes.add_connector(
            MSO_CONNECTOR.STRAIGHT, to_emu_x(int(x1)), to_emu_y(int(y1)), to_emu_x(int(x2)), to_emu_y(int(y2))
        )
        connector.line.color.rgb = _rgb("#8C8580")
        connector.line.width = Pt(1.4)
        if edge.style == "dashed":
            connector.line._get_or_add_ln().append(
                connector.line._get_or_add_ln().makeelement(qn("a:prstDash"), {"val": "dash"})
            )
        _add_arrow(connector.line)
        if edge.label:
            label = slide.shapes.add_textbox(
                Emu((offset_x + int((x1 + x2) / 2 * PX_TO_EMU * scale)) - 480_600),
                Emu((offset_y + int((y1 + y2) / 2 * PX_TO_EMU * scale)) - 120_000),
                Emu(961_200), Emu(240_000),
            )
            label.text_frame.word_wrap = False
            label_paragraph = label.text_frame.paragraphs[0]
            label_paragraph.alignment = PP_ALIGN.CENTER
            label_run = label_paragraph.add_run()
            label_run.text = edge.label[:30]
            label_run.font.name = FONT
            label_run.font.size = Pt(9)
            label_run.font.color.rgb = _rgb("#6B7280")

    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def pptx_summary(data: bytes) -> dict[str, Any]:
    """Read back the generated deck to prove it is a valid PowerPoint file."""
    prs = Presentation(io.BytesIO(data))
    slide = prs.slides[0]
    texts = []
    for shape in slide.shapes:
        if shape.has_text_frame and shape.text_frame.text.strip():
            texts.append(shape.text_frame.text.strip())
    return {
        "slide_width_emu": prs.slide_width,
        "slide_height_emu": prs.slide_height,
        "shape_count": len(slide.shapes),
        "texts": texts,
    }
