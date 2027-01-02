from app.demos.assignment import build_assignment_ir
from app.demos.rostering import build_rostering_ir
from app.ir.validate import validate_ir


def test_demo_irs_are_valid():
    assert validate_ir(build_rostering_ir()).ok
    assert validate_ir(build_assignment_ir()).ok


def test_missing_variable_reference_is_rejected():
    ir = build_assignment_ir()
    ir["constraints"][0]["left"] = "not_exists"
    result = validate_ir(ir)
    assert not result.ok
    assert any("不存在" in issue.message for issue in result.issues)


def test_duplicate_variable_is_rejected():
    ir = {
        "name": "dup",
        "variables": [
            {"name": "x", "kind": "bool"},
            {"name": "x", "kind": "bool"},
        ],
        "constraints": [],
    }
    result = validate_ir(ir)
    assert not result.ok
