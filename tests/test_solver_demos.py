from app.demos.assignment import COST, FORBIDDEN, TASKS, WORKERS, build_assignment_ir
from app.demos.rostering import build_rostering_ir
from app.solver.engine import solve_ir


def test_rostering_solves():
    result = solve_ir(build_rostering_ir(nurses=6, days=7), time_limit_seconds=8)
    assert result.status in {"OPTIMAL", "FEASIBLE"}
    assert result.assignments
    for day in range(7):
        early = sum(result.assignments[f"n{nurse}_d{day}_early"] for nurse in range(6))
        late = sum(result.assignments[f"n{nurse}_d{day}_late"] for nurse in range(6))
        night = sum(result.assignments[f"n{nurse}_d{day}_night"] for nurse in range(6))
        assert early >= 2
        assert late >= 1
        assert night >= 1
        for nurse in range(6):
            chosen = sum(result.assignments[f"n{nurse}_d{day}_{shift}"] for shift in ("early", "late", "night", "off"))
            assert chosen == 1


def test_assignment_solves_and_respects_forbidden():
    result = solve_ir(build_assignment_ir(), time_limit_seconds=5)
    assert result.status in {"OPTIMAL", "FEASIBLE"}
    chosen = []
    for worker in range(len(WORKERS)):
        tasks = [task for task in range(len(TASKS)) if result.assignments[f"x_w{worker}_t{task}"] == 1]
        assert len(tasks) == 1
        chosen.append((worker, tasks[0]))
        assert (worker, tasks[0]) not in FORBIDDEN
    assert len({task for _worker, task in chosen}) == len(TASKS)
    total = sum(COST[worker][task] for worker, task in chosen)
    assert result.objective == total


def test_infeasible_model_returns_hints():
    ir = {
        "name": "conflict",
        "variables": [{"name": "x", "kind": "bool"}],
        "constraints": [
            {
                "id": "must_one",
                "kind": "equality",
                "left": "x",
                "right_const": 1,
                "description": "x 必须为 1",
            },
            {
                "id": "must_zero",
                "kind": "equality",
                "left": "x",
                "right_const": 0,
                "description": "x 必须为 0",
            },
        ],
    }
    result = solve_ir(ir, time_limit_seconds=3)
    assert result.status == "INFEASIBLE"
    ids = {hint["constraint_id"] for hint in result.infeasibility_hints}
    assert "must_one" in ids or "must_zero" in ids
