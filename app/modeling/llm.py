from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT_SECONDS, llm_enabled
from app.ir.schema import OptimizationModelIR
from app.modeling.base import ModelingDraft


SYSTEM_PROMPT = """你是约束优化建模助手。把业务问题转成 JSON 中间表示（IR），不要输出 Markdown。
IR 必须能被 OR-Tools CP-SAT 求解，所有系数和定义域必须是整数。

JSON Schema 要点：
{
  "name": "模型名",
  "description": "业务说明",
  "variables": [
    {"name": "x", "kind": "bool", "description": "..."},
    {"name": "y", "kind": "int", "domain": {"min": 0, "max": 10}, "description": "..."},
    {"name": "iv", "kind": "interval", "start": "s", "size": 3, "end": "e", "optional": false}
  ],
  "constraints": [
    {"id": "c1", "kind": "linear", "terms": [{"var": "x", "coeff": 1}], "sense": "<=", "rhs": 3, "description": "..."},
    {"id": "c2", "kind": "exactly_one", "literals": ["a", "b"], "description": "..."},
    {"id": "c3", "kind": "all_different", "vars": ["y", "z"], "description": "..."},
    {"id": "c4", "kind": "implication", "if_lit": "a", "then_lit": "not:b", "description": "..."},
    {"id": "c5", "kind": "equality", "left": "y", "right_const": 1, "description": "..."},
    {"id": "c6", "kind": "no_overlap", "intervals": ["iv"], "description": "..."}
  ],
  "objectives": [
    {"sense": "minimize", "terms": [{"var": "y", "coeff": 1}], "description": "..."}
  ],
  "metadata": {"scenario": "custom"}
}

支持的约束 kind：linear, all_different, exactly_one, at_most_one, at_least_one,
implication, equality, no_overlap, cumulative, element, table, max_equality,
min_equality, abs_equality。
变量名只用字母、数字、下划线。约束必须可满足且规模适合演示（变量建议不超过 400）。
只输出一个 JSON 对象。"""


class LLMModeler:
    name = "llm"

    def available(self) -> bool:
        return llm_enabled()

    def build(self, problem_text: str) -> ModelingDraft:
        if not self.available():
            raise RuntimeError("未配置 LLM API Key")

        payload = {
            "model": LLM_MODEL,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": problem_text},
            ],
        }
        headers = {
            "Authorization": f"Bearer {LLM_API_KEY}",
            "Content-Type": "application/json",
        }
        url = f"{LLM_BASE_URL}/chat/completions"
        with httpx.Client(timeout=LLM_TIMEOUT_SECONDS) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

        content = data["choices"][0]["message"]["content"]
        ir = _extract_json(content)
        OptimizationModelIR.model_validate(ir)
        return ModelingDraft(
            ir=ir,
            source="llm",
            notes=["已由大模型生成结构化模型，必须经过校验与人工审阅后才能求解。"],
            raw_model_output=content,
        )


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    return json.loads(text)
