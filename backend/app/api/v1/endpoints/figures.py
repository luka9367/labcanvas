"""FigureSpec round-trip parsing, layout optimisation and PPTX export endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app.domain.figure.compiler import compile_drawio, compile_svg
from app.domain.figure.pptx_export import compile_pptx
from app.domain.figure.quality import lint_figure
from app.domain.figure.roundtrip import optimize_spec, parse_and_lint, spec_from_drawio
from app.domain.figure.spec import spec_from_plan

router = APIRouter()

PPTX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

router = APIRouter()


class FigureXmlRequest(BaseModel):
    xml: str = Field(..., min_length=1)


class FigureOptimizeRequest(BaseModel):
    spec: dict


@router.post("/parse")
async def parse_figure_xml(payload: FigureXmlRequest):
    """Import a hand-edited draw.io diagram back into FigureSpec with quality checks."""
    try:
        return {"success": True, **parse_and_lint(payload.xml)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/optimize")
async def optimize_figure(payload: FigureOptimizeRequest):
    """Apply barycenter crossing minimisation and recompile deterministic artifacts."""
    try:
        spec, repairs = spec_from_plan(payload.spec)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"FigureSpec 无效：{exc}") from exc
    optimized, metrics = optimize_spec(spec)
    drawio_xml = compile_drawio(optimized)
    svg = compile_svg(optimized)
    return {
        "success": True,
        "spec": optimized.dump(),
        "metrics": metrics,
        "repairs": repairs,
        "drawio_xml": drawio_xml,
        "svg": svg,
        "quality": lint_figure(optimized, drawio_xml, svg, repairs),
    }


@router.post("/pptx")
async def export_figure_pptx(payload: FigureXmlRequest):
    """Export an editable 16:9 PowerPoint slide compiled from draw.io XML."""
    try:
        spec, _repairs = spec_from_drawio(payload.xml)
        data = compile_pptx(spec)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=PPTX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="labcanvas-figure.pptx"'},
    )
