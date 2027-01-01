"""Versioned prompt templates for reproducible generation and evaluation."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    system: str
    description: str

    @property
    def identifier(self) -> str:
        return f"{self.name}:{self.version}"

    @property
    def hash(self) -> str:
        return hashlib.sha256(self.system.encode("utf-8")).hexdigest()[:12]


DRAFT_V11 = """你是一个流程图结构分析专家。分析用户的需求并输出结构化的流程图设计方案。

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

DRAFT_V10 = """你是一个流程图结构分析专家。根据用户描述输出JSON格式的结构计划：
{
    "title": "标题",
    "nodes": [{"id": "1", "label": "节点名称", "type": "start|process|decision|end"}],
    "edges": [{"from": "1", "to": "2", "label": ""}],
    "layout": "horizontal|vertical"
}
要求：3-6个主要节点，连接关系清晰，标签简洁准确。"""

REGISTRY: dict[str, PromptTemplate] = {
    "draft-plan:v1.0": PromptTemplate(
        name="draft-plan", version="v1.0", system=DRAFT_V10,
        description="基础结构规划 Prompt（基线版本）",
    ),
    "draft-plan:v1.1": PromptTemplate(
        name="draft-plan", version="v1.1", system=DRAFT_V11,
        description="学术图表质量基准 + 结构化规划（当前默认）",
    ),
}

DEFAULT_VERSIONS = {"draft-plan": "v1.1"}


def get_prompt(name: str, version: str | None = None) -> PromptTemplate:
    selected = version or os.environ.get(f"LABCANVAS_PROMPT_{name.upper().replace('-', '_')}") or DEFAULT_VERSIONS.get(name)
    identifier = f"{name}:{selected}"
    template = REGISTRY.get(identifier)
    if template is None:
        raise KeyError(f"Unknown prompt template: {identifier}")
    return template


def list_prompts() -> list[dict[str, str]]:
    return [
        {
            "id": item.identifier,
            "name": item.name,
            "version": item.version,
            "description": item.description,
            "hash": item.hash,
        }
        for item in REGISTRY.values()
    ]
