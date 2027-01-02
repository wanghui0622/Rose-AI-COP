from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT_SECONDS, llm_enabled
from app.ir.schema import OptimizationModelIR
from app.modeling.base import ModelingDraft
from app.modeling.demo_llm import DemoChatModel


SYSTEM_PROMPT = """你是约束优化建模助手。把业务问题转成 JSON 中间表示（IR），不要输出 Markdown。
IR 必须能被 OR-Tools CP-SAT 求解，所有系数和定义域必须是整数。

JSON Schema 要点：
{{
  "name": "模型名",
  "description": "业务说明",
  "variables": [
    {{"name": "x", "kind": "bool", "description": "..."}},
    {{"name": "y", "kind": "int", "domain": {{"min": 0, "max": 10}}, "description": "..."}},
    {{"name": "iv", "kind": "interval", "start": "s", "size": 3, "end": "e", "optional": false}}
  ],
  "constraints": [
    {{"id": "c1", "kind": "linear", "terms": [{{"var": "x", "coeff": 1}}], "sense": "<=", "rhs": 3, "description": "..."}},
    {{"id": "c2", "kind": "exactly_one", "literals": ["a", "b"], "description": "..."}},
    {{"id": "c3", "kind": "all_different", "vars": ["y", "z"], "description": "..."}},
    {{"id": "c4", "kind": "implication", "if_lit": "a", "then_lit": "not:b", "description": "..."}},
    {{"id": "c5", "kind": "equality", "left": "y", "right_const": 1, "description": "..."}},
    {{"id": "c6", "kind": "no_overlap", "intervals": ["iv"], "description": "..."}}
  ],
  "objectives": [
    {{"sense": "minimize", "terms": [{{"var": "y", "coeff": 1}}], "description": "..."}}
  ],
  "metadata": {{"scenario": "custom"}}
}}

支持的约束 kind：linear, all_different, exactly_one, at_most_one, at_least_one,
implication, equality, no_overlap, cumulative, element, table, max_equality,
min_equality, abs_equality。
变量名只用字母、数字、下划线。约束必须可满足且规模适合演示（变量建议不超过 400）。
只输出一个 JSON 对象。"""


def build_chat_model():
    if llm_enabled():
        return ChatOpenAI(
            model=LLM_MODEL,
            api_key=LLM_API_KEY,
            base_url=LLM_BASE_URL,
            temperature=0,
            timeout=LLM_TIMEOUT_SECONDS,
        )
    return DemoChatModel()


def build_modeling_chain():
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SYSTEM_PROMPT),
            ("human", "{problem_text}"),
        ]
    )
    return prompt | build_chat_model() | StrOutputParser()


class LLMModeler:
    name = "llm"

    def available(self) -> bool:
        return True

    def using_real_llm(self) -> bool:
        return llm_enabled()

    def build(self, problem_text: str) -> ModelingDraft:
        content = build_modeling_chain().invoke({"problem_text": problem_text})
        parsed = _extract_payload(content)
        ir = parsed["ir"]
        OptimizationModelIR.model_validate(ir)
        if self.using_real_llm():
            notes = ["已由 LangChain 调用大模型生成结构化模型，必须经过校验与人工审阅后才能求解。"]
            source = "llm"
        else:
            notes = parsed.get("notes") or [
                "当前未配置真实大模型密钥，LangChain 演示模型已生成结构化结果。",
                "请在求解前人工审阅变量、约束与目标。",
            ]
            source = "demo_llm"
        return ModelingDraft(
            ir=ir,
            source=source,
            notes=notes,
            raw_model_output=content,
        )


def _extract_payload(content: str) -> dict[str, Any]:
    data = _extract_json(content)
    if "variables" in data and "constraints" in data:
        return {"ir": data, "notes": []}
    if "ir" in data and isinstance(data["ir"], dict):
        return {"ir": data["ir"], "notes": list(data.get("notes") or [])}
    raise ValueError("模型输出不是可识别的 IR JSON")


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    return json.loads(text)
