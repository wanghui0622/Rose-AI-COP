from __future__ import annotations

from typing import Any

from app.ir.schema import OptimizationModelIR


WORKERS = ["陈晨", "刘洋", "王敏", "赵磊", "孙悦"]
TASKS = ["接口联调", "数据清洗", "值班支持", "模型评估", "文档复核"]
# 成本越低越合适；None 表示技能不匹配，禁止分配。
COST: list[list[int | None]] = [
    [4, 8, 9, 7, 6],
    [6, 3, 8, 5, 7],
    [9, 7, 2, 8, 4],
    [5, 6, 7, 3, 8],
    [7, 5, 6, 6, 2],
]
FORBIDDEN = {(0, 2), (2, 0), (4, 3)}

ASSIGNMENT_DEMO = {
    "id": "task_assignment",
    "name": "任务分配",
    "summary": "把五项任务分配给五名成员，每人一项、每项一人，避开技能不匹配，并最小化总成本。",
    "example_prompt": "请把接口联调、数据清洗、值班支持、模型评估、文档复核五项任务分配给陈晨、刘洋、王敏、赵磊、孙悦。每人只能承担一项任务，每项任务只能由一人负责。部分成员与任务技能不匹配，不能分配。目标是总成本最低。",
    "default_params": {},
}


def _x(worker: int, task: int) -> str:
    return f"x_w{worker}_t{task}"


def build_assignment_ir() -> dict[str, Any]:
    workers = len(WORKERS)
    tasks = len(TASKS)
    variables: list[dict[str, Any]] = []
    constraints: list[dict[str, Any]] = []
    objective_terms: list[dict[str, Any]] = []

    for worker in range(workers):
        for task in range(tasks):
            name = _x(worker, task)
            variables.append(
                {
                    "name": name,
                    "kind": "bool",
                    "description": f"{WORKERS[worker]} 承担 {TASKS[task]}",
                }
            )
            cost = COST[worker][task]
            if cost is None or (worker, task) in FORBIDDEN:
                constraints.append(
                    {
                        "id": f"forbid_w{worker}_t{task}",
                        "kind": "equality",
                        "left": name,
                        "right_const": 0,
                        "description": f"{WORKERS[worker]} 不能承担 {TASKS[task]}",
                    }
                )
            else:
                objective_terms.append({"var": name, "coeff": int(cost)})

    for worker in range(workers):
        constraints.append(
            {
                "id": f"worker_{worker}_one_task",
                "kind": "exactly_one",
                "literals": [_x(worker, task) for task in range(tasks)],
                "description": f"{WORKERS[worker]} 恰好承担一项任务",
            }
        )
    for task in range(tasks):
        constraints.append(
            {
                "id": f"task_{task}_one_worker",
                "kind": "exactly_one",
                "literals": [_x(worker, task) for worker in range(workers)],
                "description": f"{TASKS[task]} 恰好由一人负责",
            }
        )

    ir = {
        "name": "五人五项任务分配",
        "description": ASSIGNMENT_DEMO["summary"],
        "variables": variables,
        "constraints": constraints,
        "objectives": [
            {
                "sense": "minimize",
                "terms": objective_terms,
                "description": "最小化分配总成本",
            }
        ],
        "metadata": {
            "scenario": "task_assignment",
            "workers": WORKERS,
            "tasks": TASKS,
            "cost": COST,
            "forbidden": [list(pair) for pair in sorted(FORBIDDEN)],
        },
    }
    OptimizationModelIR.model_validate(ir)
    return ir
