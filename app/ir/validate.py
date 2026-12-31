from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.ir.schema import Constraint, OptimizationModelIR, Variable


BOOL_KINDS = {"exactly_one", "at_most_one", "at_least_one", "implication"}
INTERVAL_KINDS = {"no_overlap", "cumulative"}


@dataclass
class ValidationIssue:
    path: str
    message: str
    severity: str = "error"

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message, "severity": self.severity}


@dataclass
class ValidationResult:
    ok: bool
    issues: list[ValidationIssue] = field(default_factory=list)
    model: OptimizationModelIR | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def parse_literal(token: str) -> tuple[str, bool]:
    raw = token.strip()
    if raw.startswith("not:"):
        return raw[4:], True
    if raw.startswith("~"):
        return raw[1:], True
    return raw, False


def validate_ir(payload: Any) -> ValidationResult:
    issues: list[ValidationIssue] = []
    try:
        model = payload if isinstance(payload, OptimizationModelIR) else OptimizationModelIR.model_validate(payload)
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", ()))
            issues.append(ValidationIssue(path=loc or "model", message=err.get("msg", "字段不合法")))
        return ValidationResult(ok=False, issues=issues)

    names: dict[str, Variable] = {}
    for index, var in enumerate(model.variables):
        path = f"variables[{index}]"
        if not var.name or not var.name.strip():
            issues.append(ValidationIssue(path, "变量名不能为空"))
            continue
        if var.name in names:
            issues.append(ValidationIssue(path, f"变量名重复: {var.name}"))
        names[var.name] = var
        issues.extend(_validate_variable(var, path))

    constraint_ids: set[str] = set()
    for index, constraint in enumerate(model.constraints):
        path = f"constraints[{index}]"
        if not constraint.id:
            issues.append(ValidationIssue(path, "约束 id 不能为空"))
        elif constraint.id in constraint_ids:
            issues.append(ValidationIssue(path, f"约束 id 重复: {constraint.id}"))
        constraint_ids.add(constraint.id)
        issues.extend(_validate_constraint(constraint, names, path))

    if len(model.objectives) > 1:
        issues.append(ValidationIssue("objectives", "v1 仅支持单个目标函数"))
    for index, objective in enumerate(model.objectives):
        path = f"objectives[{index}]"
        if not objective.terms:
            issues.append(ValidationIssue(path, "目标函数至少包含一项"))
        for term_index, term in enumerate(objective.terms):
            _require_numeric_var(names, term.var, f"{path}.terms[{term_index}]", issues)

    if not model.variables:
        issues.append(ValidationIssue("variables", "模型至少需要一个变量"))

    ok = not any(issue.severity == "error" for issue in issues)
    return ValidationResult(ok=ok, issues=issues, model=model if ok else model)


def _validate_variable(var: Variable, path: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if var.kind == "bool":
        if var.domain and (var.domain.values or var.domain.min not in (None, 0) or var.domain.max not in (None, 1)):
            issues.append(ValidationIssue(path, "布尔变量定义域固定为 {0,1}"))
    elif var.kind == "int":
        domain = var.domain
        if domain is None:
            issues.append(ValidationIssue(path, "整数变量必须声明 domain"))
        elif domain.values:
            if not domain.values:
                issues.append(ValidationIssue(path, "离散定义域不能为空"))
        elif domain.min is None or domain.max is None:
            issues.append(ValidationIssue(path, "整数变量需要 min/max 或 values"))
        elif domain.min > domain.max:
            issues.append(ValidationIssue(path, "定义域 min 不能大于 max"))
    elif var.kind == "interval":
        if not var.start or not var.end:
            issues.append(ValidationIssue(path, "区间变量必须引用 start 与 end"))
        if var.size is None and not var.size_var:
            issues.append(ValidationIssue(path, "区间变量必须声明 size 或 size_var"))
        if var.size is not None and var.size < 0:
            issues.append(ValidationIssue(path, "区间长度不能为负"))
        if var.optional and not var.presence:
            issues.append(ValidationIssue(path, "可选区间必须声明 presence 布尔变量"))
    return issues


def _validate_constraint(
    constraint: Constraint,
    names: dict[str, Variable],
    path: str,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    kind = constraint.kind

    if kind == "linear":
        if not constraint.terms:
            issues.append(ValidationIssue(path, "线性约束需要 terms"))
        if constraint.sense is None or constraint.rhs is None:
            issues.append(ValidationIssue(path, "线性约束需要 sense 与 rhs"))
        for term_index, term in enumerate(constraint.terms or []):
            _require_numeric_var(names, term.var, f"{path}.terms[{term_index}]", issues)
    elif kind == "all_different":
        _require_var_list(names, constraint.vars, path, issues, numeric=True, min_len=2)
    elif kind in {"exactly_one", "at_most_one", "at_least_one"}:
        literals = constraint.literals or constraint.vars
        if not literals:
            issues.append(ValidationIssue(path, f"{kind} 需要 literals"))
        else:
            for lit_index, lit in enumerate(literals):
                _require_bool_literal(names, lit, f"{path}.literals[{lit_index}]", issues)
    elif kind == "implication":
        if not constraint.if_lit or not constraint.then_lit:
            issues.append(ValidationIssue(path, "implication 需要 if_lit 与 then_lit"))
        else:
            _require_bool_literal(names, constraint.if_lit, f"{path}.if_lit", issues)
            _require_bool_literal(names, constraint.then_lit, f"{path}.then_lit", issues)
    elif kind == "equality":
        if not constraint.left:
            issues.append(ValidationIssue(path, "equality 需要 left"))
        else:
            _require_numeric_var(names, constraint.left, f"{path}.left", issues)
        if constraint.right:
            _require_numeric_var(names, constraint.right, f"{path}.right", issues)
        elif constraint.right_const is None:
            issues.append(ValidationIssue(path, "equality 需要 right 或 right_const"))
    elif kind == "no_overlap":
        _require_var_list(names, constraint.intervals, path, issues, kind="interval", min_len=1, field="intervals")
    elif kind == "cumulative":
        intervals = constraint.intervals or []
        _require_var_list(names, intervals, path, issues, kind="interval", min_len=1, field="intervals")
        if constraint.capacity is None and not constraint.capacity_var:
            issues.append(ValidationIssue(path, "cumulative 需要 capacity 或 capacity_var"))
        if constraint.capacity_var:
            _require_numeric_var(names, constraint.capacity_var, f"{path}.capacity_var", issues)
        demands = constraint.demands
        demand_vars = constraint.demand_vars
        if not demands and not demand_vars:
            issues.append(ValidationIssue(path, "cumulative 需要 demands 或 demand_vars"))
        if demands is not None and len(demands) != len(intervals):
            issues.append(ValidationIssue(path, "demands 数量必须与 intervals 一致"))
        if demand_vars is not None:
            if len(demand_vars) != len(intervals):
                issues.append(ValidationIssue(path, "demand_vars 数量必须与 intervals 一致"))
            for demand_index, name in enumerate(demand_vars):
                _require_numeric_var(names, name, f"{path}.demand_vars[{demand_index}]", issues)
    elif kind == "element":
        if not constraint.index or not constraint.target:
            issues.append(ValidationIssue(path, "element 需要 index 与 target"))
        else:
            _require_numeric_var(names, constraint.index, f"{path}.index", issues)
            _require_numeric_var(names, constraint.target, f"{path}.target", issues)
        if not constraint.array and not constraint.array_consts:
            issues.append(ValidationIssue(path, "element 需要 array 或 array_consts"))
        for arr_index, name in enumerate(constraint.array or []):
            _require_numeric_var(names, name, f"{path}.array[{arr_index}]", issues)
    elif kind == "table":
        _require_var_list(names, constraint.vars, path, issues, numeric=True, min_len=1)
        if not constraint.tuples:
            issues.append(ValidationIssue(path, "table 需要 tuples"))
        elif constraint.vars:
            width = len(constraint.vars)
            for tuple_index, row in enumerate(constraint.tuples):
                if len(row) != width:
                    issues.append(ValidationIssue(f"{path}.tuples[{tuple_index}]", "元组宽度必须等于变量数"))
    elif kind in {"max_equality", "min_equality"}:
        if not constraint.target:
            issues.append(ValidationIssue(path, f"{kind} 需要 target"))
        else:
            _require_numeric_var(names, constraint.target, f"{path}.target", issues)
        _require_var_list(names, constraint.vars, path, issues, numeric=True, min_len=1)
    elif kind == "abs_equality":
        if not constraint.target or not constraint.expr_var:
            issues.append(ValidationIssue(path, "abs_equality 需要 target 与 expr_var"))
        else:
            _require_numeric_var(names, constraint.target, f"{path}.target", issues)
            _require_numeric_var(names, constraint.expr_var, f"{path}.expr_var", issues)
    else:
        issues.append(ValidationIssue(path, f"不支持的约束类型: {kind}"))

    if kind in INTERVAL_KINDS:
        for interval_name in constraint.intervals or []:
            interval = names.get(interval_name)
            if interval and interval.kind == "interval":
                if interval.start:
                    _require_numeric_var(names, interval.start, f"{path}.interval.{interval_name}.start", issues)
                if interval.end:
                    _require_numeric_var(names, interval.end, f"{path}.interval.{interval_name}.end", issues)
                if interval.size_var:
                    _require_numeric_var(names, interval.size_var, f"{path}.interval.{interval_name}.size_var", issues)
                if interval.presence:
                    _require_bool_literal(names, interval.presence, f"{path}.interval.{interval_name}.presence", issues)

    return issues


def _require_var_list(
    names: dict[str, Variable],
    values: list[str] | None,
    path: str,
    issues: list[ValidationIssue],
    *,
    numeric: bool = False,
    kind: str | None = None,
    min_len: int = 1,
    field: str = "vars",
) -> None:
    if not values or len(values) < min_len:
        issues.append(ValidationIssue(path, f"{field} 至少需要 {min_len} 个变量"))
        return
    for index, name in enumerate(values):
        var = names.get(name)
        loc = f"{path}.{field}[{index}]"
        if var is None:
            issues.append(ValidationIssue(loc, f"引用了不存在的变量: {name}"))
            continue
        if kind and var.kind != kind:
            issues.append(ValidationIssue(loc, f"变量 {name} 必须是 {kind} 类型"))
        if numeric and var.kind == "interval":
            issues.append(ValidationIssue(loc, f"变量 {name} 不能是区间类型"))


def _require_numeric_var(
    names: dict[str, Variable],
    name: str,
    path: str,
    issues: list[ValidationIssue],
) -> None:
    var = names.get(name)
    if var is None:
        issues.append(ValidationIssue(path, f"引用了不存在的变量: {name}"))
    elif var.kind == "interval":
        issues.append(ValidationIssue(path, f"变量 {name} 不能是区间类型"))


def _require_bool_literal(
    names: dict[str, Variable],
    token: str,
    path: str,
    issues: list[ValidationIssue],
) -> None:
    name, _negated = parse_literal(token)
    var = names.get(name)
    if var is None:
        issues.append(ValidationIssue(path, f"引用了不存在的变量: {name}"))
    elif var.kind != "bool":
        issues.append(ValidationIssue(path, f"文字 {token} 必须引用布尔变量"))
