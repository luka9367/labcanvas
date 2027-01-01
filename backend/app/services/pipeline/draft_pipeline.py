"""Draft mode pipeline - deterministic FigureSpec compiler for editable wireframes."""

import json
import re
from typing import AsyncGenerator, Dict, Any

from app.domain.figure.compiler import compile_drawio, compile_svg
from app.domain.figure.quality import lint_figure
from app.domain.figure.spec import spec_from_plan
from app.services.pipeline.base import BasePipeline, PipelineContext, PipelineResult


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
            artifact = self.compile(plan, context.prompt)
            return PipelineResult(
                success=True,
                message="Draft generated successfully",
                data={**artifact, "plan": plan, "mode": "draft"},
            )
        except Exception as e:
            return PipelineResult(success=False, message=f"Draft generation failed: {str(e)}")

    async def execute_stream(self, context: PipelineContext) -> AsyncGenerator[str, None]:
        yield json.dumps({"step": "planning", "message": "Analyzing requirements..."})
        try:
            plan = await self._generate_plan(context)
            yield json.dumps({"step": "planning_complete", "plan": plan})
            yield json.dumps({"step": "compiling", "message": "Compiling FigureSpec and validating layout..."})
            artifact = self.compile(plan, context.prompt)
            yield json.dumps({
                "step": "complete",
                **artifact,
                "plan": plan,
                "mode": "draft",
            })
        except Exception as e:
            yield json.dumps({"step": "error", "message": str(e)})

    async def _generate_xml(self, context: PipelineContext, plan: Dict[str, Any]) -> str:
        """Compatibility helper: compile plan to draw.io XML."""
        return self.compile(plan, context.prompt)["xml"]

    async def _generate_plan(self, context: PipelineContext) -> Dict[str, Any]:
        """Generate structure plan from prompt."""
        system_prompt = """你是一个流程图结构分析专家。分析用户的需求并输出结构化的流程图设计方案。

设计时必须达到以下质量基准（参考优秀学术论文插图样张）：
- 视觉质量：高分辨率、线条清晰锐利
- 信息密度：高密度但不拥挤，包含3-6个主要模块，每个模块有详细子组件
- 模块数量：丰富的节点和流程框图，模块间有清晰的连接关系和数据流
- 色彩还原度：专业学术配色（蓝色、黄色、灰色、绿色、粉色等）
- 整体风格：学术论文图表风格，清晰的分块和边框
- 布局构图：清晰的分栏或分块布局，流程逻辑明确，留白合理
- 文字清晰度：所有标签必须清晰可读，字号层次分明

输出JSON格式：
{
    "title": "流程图标题",
    "nodes": [
        {"id": "1", "label": "节点名称", "type": "start|process|decision|end"}
    ],
    "edges": [
        {"from": "1", "to": "2", "label": "连接标签"}
    ],
    "layout": "horizontal|vertical",
    "style": "简洁描述风格"
}"""

        user_prompt = context.prompt
        if context.reference_image:
            ref_desc = await self._get_reference_analysis(context)
            if ref_desc:
                user_prompt = f"参考图片风格描述：{ref_desc}\n\n基于以上参考风格，{context.prompt}"

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        try:
            response = await self.llm.chat_completion(
                messages,
                temperature=0.3,
            )
            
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
            print(f"Plan generation error: {e}")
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
    
