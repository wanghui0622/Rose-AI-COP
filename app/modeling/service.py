from __future__ import annotations

from typing import Any

from app.config import llm_enabled
from app.demos.assignment import ASSIGNMENT_DEMO, build_assignment_ir
from app.demos.rostering import ROSTERING_DEMO, build_rostering_ir
from app.ir.validate import validate_ir
from app.modeling.base import ModelingDraft
from app.modeling.fallback import FallbackModeler
from app.modeling.graph import run_modeling_graph
from app.modeling.llm import LLMModeler


class ModelingService:
    def __init__(self) -> None:
        self.fallback = FallbackModeler()
        self.llm = LLMModeler()

    def status(self) -> dict[str, Any]:
        real_llm = llm_enabled()
        return {
            "orchestrator": "langchain-langgraph",
            "llm_enabled": real_llm,
            "active_modeler": "llm" if real_llm else "demo_llm",
            "chat_model": "openai-compatible" if real_llm else "langchain-demo",
            "fallback_available": True,
        }

    def from_text(self, problem_text: str) -> ModelingDraft:
        try:
            return run_modeling_graph(problem_text)
        except Exception as exc:
            draft = self.fallback.build(problem_text)
            draft.notes = [f"LangChain 建模链路失败，已回退到演示建模器：{exc}"] + draft.notes
            return self._validated(draft)

    def from_demo(self, demo_id: str, params: dict[str, Any] | None = None) -> ModelingDraft:
        params = params or {}
        if demo_id == "nurse_rostering":
            prompt = ROSTERING_DEMO["example_prompt"]
            if params:
                prompt = f"请为 {int(params.get('nurses', 6))} 名护士安排 {int(params.get('days', 7))} 天排班。"
            try:
                draft = run_modeling_graph(prompt)
                draft.notes = ["已通过 LangChain 演示链路加载护士排班场景。"] + draft.notes
                return draft
            except Exception:
                ir = build_rostering_ir(
                    nurses=int(params.get("nurses", 6)),
                    days=int(params.get("days", 7)),
                )
                return self._validated(ModelingDraft(ir=ir, source="demo", notes=["已加载内置护士排班演示模型。"]))
        if demo_id == "task_assignment":
            try:
                draft = run_modeling_graph(ASSIGNMENT_DEMO["example_prompt"])
                draft.notes = ["已通过 LangChain 演示链路加载任务分配场景。"] + draft.notes
                return draft
            except Exception:
                return self._validated(
                    ModelingDraft(ir=build_assignment_ir(), source="demo", notes=["已加载内置任务分配演示模型。"])
                )
        raise KeyError(f"未知演示场景: {demo_id}")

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
