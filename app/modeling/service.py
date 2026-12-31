from __future__ import annotations

from typing import Any

from app.config import llm_enabled
from app.demos.assignment import build_assignment_ir
from app.demos.rostering import build_rostering_ir
from app.ir.validate import validate_ir
from app.modeling.base import ModelingDraft
from app.modeling.fallback import FallbackModeler
from app.modeling.llm import LLMModeler


class ModelingService:
    def __init__(self) -> None:
        self.fallback = FallbackModeler()
        self.llm = LLMModeler()

    def status(self) -> dict[str, Any]:
        return {
            "llm_enabled": llm_enabled(),
            "active_modeler": "llm" if self.llm.available() else "fallback",
            "fallback_available": True,
        }

    def from_text(self, problem_text: str) -> ModelingDraft:
        notes: list[str] = []
        if self.llm.available():
            try:
                draft = self.llm.build(problem_text)
                return self._validated(draft)
            except Exception as exc:
                notes.append(f"大模型建模失败，已回退到演示建模器：{exc}")
        draft = self.fallback.build(problem_text)
        draft.notes = notes + draft.notes
        return self._validated(draft)

    def from_demo(self, demo_id: str, params: dict[str, Any] | None = None) -> ModelingDraft:
        params = params or {}
        if demo_id == "nurse_rostering":
            ir = build_rostering_ir(
                nurses=int(params.get("nurses", 6)),
                days=int(params.get("days", 7)),
            )
            notes = ["已加载内置护士排班演示模型。"]
        elif demo_id == "task_assignment":
            ir = build_assignment_ir()
            notes = ["已加载内置任务分配演示模型。"]
        else:
            raise KeyError(f"未知演示场景: {demo_id}")
        return self._validated(ModelingDraft(ir=ir, source="demo", notes=notes))

    def from_ir(self, ir: dict[str, Any], source: str = "manual") -> ModelingDraft:
        return self._validated(ModelingDraft(ir=ir, source=source, notes=["已接收结构化模型。"]))

    def _validated(self, draft: ModelingDraft) -> ModelingDraft:
        result = validate_ir(draft.ir)
        if result.model is not None:
            draft.ir = result.model.model_dump()
        if not result.ok:
            draft.notes.append("模型未通过 IR 校验，需修订后才能提交求解。")
        else:
            draft.notes.append("模型已通过 IR 结构与引用校验。")
        draft.ir.setdefault("metadata", {})
        draft.ir["metadata"]["validation"] = result.as_dict()
        return draft


modeling_service = ModelingService()
