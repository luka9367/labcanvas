"""Draft mode pipeline - deterministic FigureSpec compiler for editable wireframes."""

import json
import logging
import re
from typing import AsyncGenerator, Dict, Any

from app.domain.figure.compiler import compile_drawio, compile_svg
from app.domain.prompt.registry import get_prompt
from app.domain.figure.quality import lint_figure
from app.domain.figure.spec import spec_from_plan
from app.services.pipeline.base import BasePipeline, PipelineContext, PipelineResult

logger = logging.getLogger(__name__)


class DraftPipeline(BasePipeline):
    """Draft mode: plan → FigureSpec (IR) → deterministic draw.io XML + SVG + quality lint."""

    @staticmethod
    def compile(plan: Dict[str, Any], prompt: str = "") -> Dict[str, Any]:
        spec, repairs = spec_from_plan(plan, prompt)
        drawio_xml = compile_drawio(spec)
        svg = compile_svg(spec)
        quality = lint_figure(spec, drawio_xml, svg, repairs)
        return {
            "xml": drawio_xml,
            "svg": svg,
            "figure_spec": spec.dump(),
            "quality_report": quality,
        }

    async def execute(self, context: PipelineContext) -> PipelineResult:
        try:
            plan = await self._generate_plan(context)
            template = get_prompt("draft-plan")
            artifact = self.compile(plan, context.prompt)
            artifact["quality_report"]["prompt_version"] = template.identifier
            artifact["quality_report"]["prompt_hash"] = template.hash
            return PipelineResult(
                success=True,
                message="Draft generated successfully",
                data={
                    **artifact, "plan": plan, "mode": "draft",
                    "prompt_version": template.identifier, "prompt_hash": template.hash,
                    "gateway": getattr(self, "plan_meta", {}),
                },
            )
        except Exception as e:
            return PipelineResult(success=False, message=f"Draft generation failed: {str(e)}")

    async def execute_stream(self, context: PipelineContext) -> AsyncGenerator[str, None]:
        yield json.dumps({"step": "planning", "message": "Analyzing requirements..."})
        try:
            plan = await self._generate_plan(context)
            template = get_prompt("draft-plan")
            gateway_meta = getattr(self, "plan_meta", {})
            yield json.dumps({
                "step": "planning_complete",
                "plan": plan,
                "prompt_version": template.identifier,
                "prompt_hash": template.hash,
                "gateway": gateway_meta,
            })
            yield json.dumps({"step": "compiling", "message": "Compiling FigureSpec and validating layout..."})
            artifact = self.compile(plan, context.prompt)
            artifact["quality_report"]["prompt_version"] = template.identifier
            artifact["quality_report"]["prompt_hash"] = template.hash
            yield json.dumps({
                "step": "complete",
                **artifact,
                "plan": plan,
                "mode": "draft",
                "prompt_version": template.identifier,
                "prompt_hash": template.hash,
                "gateway": gateway_meta,
            })
        except Exception as e:
            yield json.dumps({"step": "error", "message": str(e)})

    async def _generate_xml(self, context: PipelineContext, plan: Dict[str, Any]) -> str:
        """Compatibility helper: compile plan to draw.io XML."""
        return self.compile(plan, context.prompt)["xml"]

    async def _generate_plan(self, context: PipelineContext) -> Dict[str, Any]:
        """Generate structure plan from prompt."""
        system_prompt = get_prompt("draft-plan").system

        user_prompt = context.prompt
        if context.reference_image:
            ref_desc = await self._get_reference_analysis(context)
            if ref_desc:
                user_prompt = f"参考图片风格描述：{ref_desc}\n\n基于以上参考风格，{context.prompt}"

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        def _validate_plan(obj: Any) -> Dict[str, Any]:
            if not isinstance(obj, dict):
                raise ValueError("计划必须是 JSON 对象")
            nodes = obj.get("nodes")
            if not isinstance(nodes, list) or not nodes:
                raise ValueError("计划必须包含非空 nodes 数组")
            if not isinstance(obj.get("edges", []), list):
                raise ValueError("计划中的 edges 必须是数组")
            return obj

        try:
            if hasattr(self.llm, "generate_structured"):
                plan, meta = await self.llm.generate_structured(
                    messages, _validate_plan, max_repairs=1
                )
                self.plan_meta = meta
                return plan

            response = await self.llm.chat_completion(messages, temperature=0.3)
            content = await self.llm.extract_xml_from_response(response)
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                # Fallback: extract JSON from markdown
                json_match = re.search(r'```json\s*(.*?)\s*```', content, re.DOTALL)
                if json_match:
                    return json.loads(json_match.group(1))
                # Try to find any JSON-like structure
                json_match = re.search(r'\{.*\}', content, re.DOTALL)
                if json_match:
                    return json.loads(json_match.group(0))
                raise ValueError("Failed to parse plan JSON")
        except Exception as e:
            logger.warning("Plan generation error: %s", e)
            self.plan_meta = {"status": "fallback", "error": str(e)[:200]}
            # Return default plan
            return {
                "title": "流程图",
                "nodes": [
                    {"id": "1", "label": "开始", "type": "start"},
                    {"id": "2", "label": "处理", "type": "process"},
                    {"id": "3", "label": "结束", "type": "end"}
                ],
                "edges": [
                    {"from": "1", "to": "2", "label": ""},
                    {"from": "2", "to": "3", "label": ""}
                ],
                "layout": "horizontal",
                "style": "简洁风格"
            }
    
