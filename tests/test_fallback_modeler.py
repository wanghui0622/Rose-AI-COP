from app.modeling.fallback import FallbackModeler
from app.modeling.service import ModelingService


def test_fallback_detects_rostering_and_parses_counts():
    draft = FallbackModeler().build("请为 5 名护士安排 6 天排班")
    assert draft.ir["metadata"]["scenario"] == "nurse_rostering"
    assert draft.ir["metadata"]["nurses"] == 5
    assert draft.ir["metadata"]["days"] == 6


def test_fallback_detects_assignment():
    draft = FallbackModeler().build("请完成五项任务分配")
    assert draft.ir["metadata"]["scenario"] == "task_assignment"


def test_assignment_prompt_with_duty_task_is_not_rostering():
    from app.demos.assignment import ASSIGNMENT_DEMO

    draft = FallbackModeler().build(ASSIGNMENT_DEMO["example_prompt"])
    assert draft.ir["metadata"]["scenario"] == "task_assignment"


def test_modeling_service_validates_demo():
    draft = ModelingService().from_demo("nurse_rostering")
    assert draft.ir["metadata"]["validation"]["ok"] is True
