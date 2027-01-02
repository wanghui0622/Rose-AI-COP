from app.modeling.demo_llm import DemoChatModel
from app.modeling.graph import run_modeling_graph
from app.modeling.service import ModelingService
from langchain_core.messages import HumanMessage


def test_demo_chat_model_returns_ir_json():
    message = DemoChatModel().invoke([HumanMessage(content="请为 5 名护士安排 6 天排班")])
    assert "nurse_rostering" in message.content
    assert "variables" in message.content


def test_langgraph_pipeline_builds_valid_rostering_model():
    draft = run_modeling_graph("请为 6 名护士安排 7 天排班")
    assert draft.source == "demo_llm"
    assert draft.ir["metadata"]["scenario"] == "nurse_rostering"
    assert draft.ir["metadata"]["orchestrator"] == "langchain-langgraph"
    assert draft.ir["metadata"]["validation"]["ok"] is True


def test_modeling_service_from_text_uses_langchain_demo_model():
    draft = ModelingService().from_text("请完成五项任务分配")
    assert draft.ir["metadata"]["scenario"] == "task_assignment"
    assert draft.source == "demo_llm"


def test_modeling_service_from_demo_assignment_stays_assignment():
    draft = ModelingService().from_demo("task_assignment")
    assert draft.ir["metadata"]["scenario"] == "task_assignment"
    status = ModelingService().status()
    assert status["orchestrator"] == "langchain-langgraph"
    assert status["chat_model"] == "langchain-demo"
