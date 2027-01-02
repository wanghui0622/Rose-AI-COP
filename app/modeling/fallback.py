from __future__ import annotations

import re

from app.demos.assignment import ASSIGNMENT_DEMO, build_assignment_ir
from app.demos.rostering import ROSTERING_DEMO, build_rostering_ir
from app.modeling.base import ModelingDraft


ROSTER_KEYWORDS = ("护士", "排班", "值班", "班次", "roster", "shift", "nurse", "护理")
ASSIGN_KEYWORDS = ("分配", "指派", "assignment", "任务分配", "人员分配", "匹配")


class FallbackModeler:
    """无 LLM 密钥时的确定性建模器，覆盖内置演示场景。"""

    name = "fallback"

    def available(self) -> bool:
        return True

    def build(self, problem_text: str) -> ModelingDraft:
        text = (problem_text or "").strip()
        lowered = text.lower()
        notes: list[str] = [
            "当前未接入真实大模型，已使用确定性演示建模器。",
            "请在求解前人工审阅变量、约束与目标。",
        ]

        if _matches(text, lowered, ("任务分配", "人员分配", "assignment")) or (
            _matches(text, lowered, ASSIGN_KEYWORDS) and not _matches(text, lowered, ("护士", "排班", "班次", "nurse", "roster"))
        ):
            ir = build_assignment_ir()
            notes.append("已识别为任务分配场景，使用内置五人五项成本矩阵。")
            return ModelingDraft(ir=ir, source="fallback", notes=notes)

        if _matches(text, lowered, ROSTER_KEYWORDS):
            nurses = _extract_count(text, r"(\d+)\s*(名|个)?\s*(护士|护理人员|人)") or 6
            days = _extract_count(text, r"(\d+)\s*天") or 7
            ir = build_rostering_ir(nurses=nurses, days=days)
            notes.append(f"已识别为护士排班场景，参数：{nurses} 名护士、{days} 天。")
            return ModelingDraft(ir=ir, source="fallback", notes=notes)

        ir = build_assignment_ir()
        notes.append(
            "未能从文本中识别具体业务。已生成任务分配演示模型供审阅。"
            "配置 ROSE_LLM_API_KEY 后，平台可对更一般的自然语言问题生成模型。"
        )
        ir["metadata"] = {**ir.get("metadata", {}), "unrecognized_prompt": text[:500]}
        return ModelingDraft(ir=ir, source="fallback", notes=notes)


def _matches(text: str, lowered: str, keywords: tuple[str, ...]) -> bool:
    return any(keyword in text or keyword in lowered for keyword in keywords)


def _extract_count(text: str, pattern: str) -> int | None:
    match = re.search(pattern, text)
    if not match:
        return None
    try:
        return int(match.group(1))
    except (TypeError, ValueError):
        return None


def demo_prompt(demo_id: str) -> str:
    if demo_id == ROSTERING_DEMO["id"]:
        return ROSTERING_DEMO["example_prompt"]
    if demo_id == ASSIGNMENT_DEMO["id"]:
        return ASSIGNMENT_DEMO["example_prompt"]
    raise KeyError(demo_id)
