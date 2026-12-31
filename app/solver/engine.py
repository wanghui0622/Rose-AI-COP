from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ortools.sat.python import cp_model

from app.ir.schema import OptimizationModelIR
from app.solver.compiler import CompileError, compile_ir


STATUS_MAP = {
    cp_model.OPTIMAL: "OPTIMAL",
    cp_model.FEASIBLE: "FEASIBLE",
    cp_model.INFEASIBLE: "INFEASIBLE",
    cp_model.MODEL_INVALID: "MODEL_INVALID",
    cp_model.UNKNOWN: "UNKNOWN",
}


@dataclass
class SolveResult:
    status: str
    objective: float | None = None
    assignments: dict[str, int] = field(default_factory=dict)
    wall_time_seconds: float = 0.0
    time_limit_seconds: float = 0.0
    infeasibility_hints: list[dict[str, str]] = field(default_factory=list)
    message: str = ""
    stats: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "objective": self.objective,
            "assignments": self.assignments,
            "wall_time_seconds": self.wall_time_seconds,
            "time_limit_seconds": self.time_limit_seconds,
            "infeasibility_hints": self.infeasibility_hints,
            "message": self.message,
            "stats": self.stats,
        }


def solve_ir(
    ir: OptimizationModelIR | dict[str, Any],
    *,
    time_limit_seconds: float = 10.0,
    num_workers: int = 8,
) -> SolveResult:
    model_ir = ir if isinstance(ir, OptimizationModelIR) else OptimizationModelIR.model_validate(ir)
    try:
        compiled = compile_ir(model_ir, with_assumptions=False)
    except (CompileError, ValueError) as exc:
        return SolveResult(status="MODEL_INVALID", message=str(exc), time_limit_seconds=time_limit_seconds)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_seconds)
    solver.parameters.num_search_workers = int(num_workers)

    status_code = solver.Solve(compiled.model)
    status = STATUS_MAP.get(status_code, "UNKNOWN")
    result = SolveResult(
        status=status,
        wall_time_seconds=solver.WallTime(),
        time_limit_seconds=time_limit_seconds,
        stats={
            "conflicts": solver.NumConflicts(),
            "branches": solver.NumBranches(),
            "num_booleans": solver.NumBooleans() if hasattr(solver, "NumBooleans") else None,
        },
    )

    if status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result.assignments = {
            name: int(solver.Value(var))
            for name, var in compiled.variables.items()
        }
        if model_ir.objectives:
            result.objective = float(solver.ObjectiveValue())
        result.message = "求解完成"
        return result

    if status_code == cp_model.INFEASIBLE:
        result.message = "模型不可行"
        result.infeasibility_hints = _diagnose_infeasibility(model_ir, time_limit_seconds, num_workers)
        return result

    if status_code == cp_model.MODEL_INVALID:
        result.message = solver.SolutionInfo() or "CP-SAT 判定模型无效"
        return result

    result.message = "在时限内未找到可行解，可提高时限后重试"
    return result


def _diagnose_infeasibility(
    ir: OptimizationModelIR,
    time_limit_seconds: float,
    num_workers: int,
) -> list[dict[str, str]]:
    try:
        compiled = compile_ir(ir, with_assumptions=True)
    except (CompileError, ValueError):
        return [
            {
                "constraint_id": "",
                "description": "模型不可行，且无法构造诊断模型。",
                "kind": "",
            }
        ]
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = min(float(time_limit_seconds), 5.0)
    solver.parameters.num_search_workers = int(num_workers)
    assumption_literals = getattr(compiled, "assumption_literals", [])
    if assumption_literals:
        compiled.model.AddAssumptions(assumption_literals)
    status_code = solver.Solve(compiled.model)
    if status_code != cp_model.INFEASIBLE:
        return [
            {
                "constraint_id": "",
                "description": "主求解判定不可行，但诊断求解未能抽出冲突核。",
                "kind": "",
            }
        ]
    return _infeasibility_hints(solver, compiled, ir)


def _infeasibility_hints(solver: cp_model.CpSolver, compiled, ir: OptimizationModelIR) -> list[dict[str, str]]:
    hints: list[dict[str, str]] = []
    try:
        core = list(solver.SufficientAssumptionsForInfeasibility())
    except Exception:
        core = []

    constraint_by_id = {constraint.id: constraint for constraint in ir.constraints}
    seen: set[str] = set()
    for index in core:
        constraint_id = compiled.assumptions.get(index)
        if not constraint_id or constraint_id in seen:
            continue
        seen.add(constraint_id)
        constraint = constraint_by_id.get(constraint_id)
        hints.append(
            {
                "constraint_id": constraint_id,
                "description": (constraint.description if constraint else "") or constraint_id,
                "kind": constraint.kind if constraint else "",
            }
        )

    if not hints:
        hints.append(
            {
                "constraint_id": "",
                "description": "求解器未能抽出最小不可行核，请检查定义域与硬约束是否互相冲突。",
                "kind": "",
            }
        )
    return hints
