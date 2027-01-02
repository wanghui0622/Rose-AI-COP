from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.ir.validate import validate_ir
from app.modeling.base import ModelingDraft
from app.modeling.llm import LLMModeler


class ModelingState(TypedDict, total=False):
    problem_text: str
    draft: dict[str, Any]
    error: str


def _generate(state: ModelingState) -> ModelingState:
    draft = LLMModeler().build(state["problem_text"])
    return {"draft": draft.as_dict()}


def _validate(state: ModelingState) -> ModelingState:
    draft_data = dict(state.get("draft") or {})
    ir = dict(draft_data.get("ir") or {})
    result = validate_ir(ir)
    if result.model is not None:
        ir = result.model.model_dump()
    notes = list(draft_data.get("notes") or [])
    if result.ok:
        notes.append("LangGraph 已完成 IR 校验。")
    else:
        notes.append("模型未通过 IR 校验，需修订后才能提交求解。")
    ir.setdefault("metadata", {})
    ir["metadata"]["validation"] = result.as_dict()
    ir["metadata"]["orchestrator"] = "langchain-langgraph"
    draft_data["ir"] = ir
    draft_data["notes"] = notes
    return {"draft": draft_data}


def build_modeling_graph():
    graph = StateGraph(ModelingState)
    graph.add_node("generate", _generate)
    graph.add_node("validate", _validate)
    graph.add_edge(START, "generate")
    graph.add_edge("generate", "validate")
    graph.add_edge("validate", END)
    return graph.compile()


_MODELING_GRAPH = None


def run_modeling_graph(problem_text: str) -> ModelingDraft:
    global _MODELING_GRAPH
    if _MODELING_GRAPH is None:
        _MODELING_GRAPH = build_modeling_graph()
    result = _MODELING_GRAPH.invoke({"problem_text": problem_text})
    draft_data = result.get("draft") or {}
    return ModelingDraft(
        ir=draft_data.get("ir") or {},
        source=draft_data.get("source") or "demo_llm",
        notes=list(draft_data.get("notes") or []),
        raw_model_output=draft_data.get("raw_model_output"),
    )
