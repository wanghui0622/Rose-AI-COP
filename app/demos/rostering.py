from __future__ import annotations

from typing import Any

from app.ir.schema import OptimizationModelIR


SHIFT_LABELS = {
    "early": "早班",
    "late": "中班",
    "night": "夜班",
    "off": "休息",
}
WORK_SHIFTS = ("early", "late", "night")
ALL_SHIFTS = ("early", "late", "night", "off")

ROSTERING_DEMO = {
    "id": "nurse_rostering",
    "name": "护士排班",
    "summary": "为病区护士安排早班、中班、夜班与休息，满足覆盖、休息衔接与工时均衡。",
    "example_prompt": "请为 6 名护士安排未来 7 天的班次。每天早班至少 2 人、中班至少 1 人、夜班至少 1 人。每位护士每天只能上一个班。夜班后第二天不能上早班。每人每周最多上 5 天班，连续夜班不超过 2 天。希望各护士上班天数尽量均衡。",
    "default_params": {"nurses": 6, "days": 7},
}


def _var(nurse: int, day: int, shift: str) -> str:
    return f"n{nurse}_d{day}_{shift}"


def build_rostering_ir(nurses: int = 6, days: int = 7) -> dict[str, Any]:
    nurses = max(3, min(int(nurses), 12))
    days = max(3, min(int(days), 14))
    max_work_days = min(5, days)
    # 6 人 * 5 天 = 30 个班次；每天覆盖 2+1+1=4，7 天共 28，留出休息与夜班衔接余量。
    coverage = {"early": 2, "late": 1, "night": 1}

    variables: list[dict[str, Any]] = []
    constraints: list[dict[str, Any]] = []

    for nurse in range(nurses):
        for day in range(days):
            for shift in ALL_SHIFTS:
                variables.append(
                    {
                        "name": _var(nurse, day, shift),
                        "kind": "bool",
                        "description": f"护士{nurse + 1} 第{day + 1}天 {SHIFT_LABELS[shift]}",
                    }
                )

    for nurse in range(nurses):
        load_name = f"load_n{nurse}"
        variables.append(
            {
                "name": load_name,
                "kind": "int",
                "domain": {"min": 0, "max": days},
                "description": f"护士{nurse + 1} 上班天数",
            }
        )
        work_terms = [
            {"var": _var(nurse, day, shift), "coeff": 1}
            for day in range(days)
            for shift in WORK_SHIFTS
        ]
        constraints.append(
            {
                "id": f"load_n{nurse}",
                "kind": "linear",
                "terms": work_terms + [{"var": load_name, "coeff": -1}],
                "sense": "==",
                "rhs": 0,
                "description": f"统计护士{nurse + 1} 的上班天数",
            }
        )
        constraints.append(
            {
                "id": f"max_work_n{nurse}",
                "kind": "linear",
                "terms": [{"var": load_name, "coeff": 1}],
                "sense": "<=",
                "rhs": max_work_days,
                "description": f"护士{nurse + 1} 最多上班 {max_work_days} 天",
            }
        )

    variables.append(
        {
            "name": "max_load",
            "kind": "int",
            "domain": {"min": 0, "max": days},
            "description": "所有护士中的最大上班天数",
        }
    )
    variables.append(
        {
            "name": "min_load",
            "kind": "int",
            "domain": {"min": 0, "max": days},
            "description": "所有护士中的最小上班天数",
        }
    )
    constraints.append(
        {
            "id": "max_load_def",
            "kind": "max_equality",
            "target": "max_load",
            "vars": [f"load_n{nurse}" for nurse in range(nurses)],
            "description": "最大上班天数等于各护士上班天数的最大值",
        }
    )
    constraints.append(
        {
            "id": "min_load_def",
            "kind": "min_equality",
            "target": "min_load",
            "vars": [f"load_n{nurse}" for nurse in range(nurses)],
            "description": "最小上班天数等于各护士上班天数的最小值",
        }
    )
    variables.append(
        {
            "name": "load_gap",
            "kind": "int",
            "domain": {"min": 0, "max": days},
            "description": "最大与最小上班天数之差",
        }
    )
    constraints.append(
        {
            "id": "load_gap_def",
            "kind": "linear",
            "terms": [
                {"var": "max_load", "coeff": 1},
                {"var": "min_load", "coeff": -1},
                {"var": "load_gap", "coeff": -1},
            ],
            "sense": "==",
            "rhs": 0,
            "description": "工时差距 = 最大上班天数 - 最小上班天数",
        }
    )

    for nurse in range(nurses):
        for day in range(days):
            constraints.append(
                {
                    "id": f"one_shift_n{nurse}_d{day}",
                    "kind": "exactly_one",
                    "literals": [_var(nurse, day, shift) for shift in ALL_SHIFTS],
                    "description": f"护士{nurse + 1} 第{day + 1}天恰好一个班次（含休息）",
                }
            )
            if day + 1 < days:
                constraints.append(
                    {
                        "id": f"night_then_not_early_n{nurse}_d{day}",
                        "kind": "implication",
                        "if_lit": _var(nurse, day, "night"),
                        "then_lit": f"not:{_var(nurse, day + 1, 'early')}",
                        "description": f"护士{nurse + 1} 第{day + 1}天夜班后，次日不能上早班",
                    }
                )
        for day in range(days - 2):
            constraints.append(
                {
                    "id": f"max_two_nights_n{nurse}_d{day}",
                    "kind": "linear",
                    "terms": [
                        {"var": _var(nurse, day + offset, "night"), "coeff": 1}
                        for offset in range(3)
                    ],
                    "sense": "<=",
                    "rhs": 2,
                    "description": f"护士{nurse + 1} 从第{day + 1}天起连续三天夜班不超过 2 次",
                }
            )

    for day in range(days):
        for shift, need in coverage.items():
            constraints.append(
                {
                    "id": f"cover_d{day}_{shift}",
                    "kind": "linear",
                    "terms": [{"var": _var(nurse, day, shift), "coeff": 1} for nurse in range(nurses)],
                    "sense": ">=",
                    "rhs": need,
                    "description": f"第{day + 1}天{SHIFT_LABELS[shift]}至少 {need} 人",
                }
            )

    ir = {
        "name": f"{nurses} 名护士 {days} 天排班",
        "description": ROSTERING_DEMO["summary"],
        "variables": variables,
        "constraints": constraints,
        "objectives": [
            {
                "sense": "minimize",
                "terms": [
                    {"var": "load_gap", "coeff": 10},
                    {"var": "max_load", "coeff": 1},
                ],
                "description": "优先均衡各护士上班天数，其次压低最高工时",
            }
        ],
        "metadata": {
            "scenario": "nurse_rostering",
            "nurses": nurses,
            "days": days,
            "shifts": SHIFT_LABELS,
            "coverage": coverage,
        },
    }
    OptimizationModelIR.model_validate(ir)
    return ir
