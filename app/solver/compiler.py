from __future__ import annotations

from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from app.ir.schema import Constraint, OptimizationModelIR, Variable
from app.ir.validate import parse_literal, validate_ir


class CompileError(ValueError):
    pass


@dataclass
class CompiledModel:
    model: cp_model.CpModel
    variables: dict[str, cp_model.IntVar]
    intervals: dict[str, cp_model.IntervalVar]
    assumptions: dict[int, str] = field(default_factory=dict)
    ir: OptimizationModelIR | None = None


def compile_ir(ir: OptimizationModelIR, *, with_assumptions: bool = True) -> CompiledModel:
    validation = validate_ir(ir)
    if not validation.ok:
        messages = "; ".join(issue.message for issue in validation.issues)
        raise CompileError(f"模型未通过校验: {messages}")

    model = cp_model.CpModel()
    variables: dict[str, cp_model.IntVar] = {}
    intervals: dict[str, cp_model.IntervalVar] = {}

    for var in ir.variables:
        if var.kind in {"bool", "int"}:
            variables[var.name] = _new_numeric_var(model, var)

    for var in ir.variables:
        if var.kind == "interval":
            intervals[var.name] = _new_interval(model, var, variables)

    assumptions: dict[int, str] = {}
    for constraint in ir.constraints:
        enforcement = None
        if with_assumptions:
            enforcement = model.NewBoolVar(f"assume__{constraint.id}")
            assumptions[enforcement.Index()] = constraint.id
        _add_constraint(model, constraint, variables, intervals, enforcement)

    if ir.objectives:
        objective = ir.objectives[0]
        expr = sum(term.coeff * variables[term.var] for term in objective.terms)
        if objective.sense == "minimize":
            model.Minimize(expr)
        else:
            model.Maximize(expr)

    compiled = CompiledModel(
        model=model,
        variables=variables,
        intervals=intervals,
        assumptions=assumptions,
        ir=ir,
    )
    if with_assumptions and assumptions:
        index_to_var = {}
        # Re-bind assumption IntVars by scanning proto is unnecessary:
        # AddAssumptions needs the literals. Keep them on the compiled object.
        compiled.assumption_literals = [  # type: ignore[attr-defined]
            model.GetBoolVarFromProtoIndex(index) for index in assumptions
        ]
    else:
        compiled.assumption_literals = []  # type: ignore[attr-defined]
    return compiled


def _new_numeric_var(model: cp_model.CpModel, var: Variable) -> cp_model.IntVar:
    if var.kind == "bool":
        return model.NewBoolVar(var.name)
    domain = var.domain
    assert domain is not None
    if domain.values:
        return model.NewIntVarFromDomain(cp_model.Domain.FromValues(domain.values), var.name)
    assert domain.min is not None and domain.max is not None
    return model.NewIntVar(domain.min, domain.max, var.name)


def _new_interval(
    model: cp_model.CpModel,
    var: Variable,
    variables: dict[str, cp_model.IntVar],
) -> cp_model.IntervalVar:
    start = variables[var.start]  # type: ignore[index]
    end = variables[var.end]  # type: ignore[index]
    size: int | cp_model.IntVar
    if var.size_var:
        size = variables[var.size_var]
    else:
        size = int(var.size or 0)
    if var.optional:
        presence = variables[var.presence]  # type: ignore[index]
        return model.NewOptionalIntervalVar(start, size, end, presence, var.name)
    return model.NewIntervalVar(start, size, end, var.name)


def _literal(token: str, variables: dict[str, cp_model.IntVar]):
    name, negated = parse_literal(token)
    lit = variables[name]
    return lit.Not() if negated else lit


def _maybe_enforce(ct, enforcement):
    if enforcement is None:
        return ct
    return ct.OnlyEnforceIf(enforcement)


def _add_constraint(
    model: cp_model.CpModel,
    constraint: Constraint,
    variables: dict[str, cp_model.IntVar],
    intervals: dict[str, cp_model.IntervalVar],
    enforcement,
) -> None:
    kind = constraint.kind
    if kind == "linear":
        expr = sum(term.coeff * variables[term.var] for term in constraint.terms or [])
        rhs = int(constraint.rhs or 0)
        if constraint.sense == "<=":
            ct = model.Add(expr <= rhs)
        elif constraint.sense == ">=":
            ct = model.Add(expr >= rhs)
        else:
            ct = model.Add(expr == rhs)
        _maybe_enforce(ct, enforcement)
    elif kind == "all_different":
        ct = model.AddAllDifferent([variables[name] for name in constraint.vars or []])
        _maybe_enforce(ct, enforcement)
    elif kind == "exactly_one":
        lits = [_literal(token, variables) for token in (constraint.literals or constraint.vars or [])]
        ct = model.AddExactlyOne(lits)
        _maybe_enforce(ct, enforcement)
    elif kind == "at_most_one":
        lits = [_literal(token, variables) for token in (constraint.literals or constraint.vars or [])]
        ct = model.AddAtMostOne(lits)
        _maybe_enforce(ct, enforcement)
    elif kind == "at_least_one":
        lits = [_literal(token, variables) for token in (constraint.literals or constraint.vars or [])]
        ct = model.AddBoolOr(lits)
        _maybe_enforce(ct, enforcement)
    elif kind == "implication":
        ct = model.AddImplication(
            _literal(constraint.if_lit or "", variables),
            _literal(constraint.then_lit or "", variables),
        )
        _maybe_enforce(ct, enforcement)
    elif kind == "equality":
        left = variables[constraint.left or ""]
        if constraint.right:
            ct = model.Add(left == variables[constraint.right])
        else:
            ct = model.Add(left == int(constraint.right_const or 0))
        _maybe_enforce(ct, enforcement)
    elif kind == "no_overlap":
        ct = model.AddNoOverlap([intervals[name] for name in constraint.intervals or []])
        _maybe_enforce(ct, enforcement)
    elif kind == "cumulative":
        ivs = [intervals[name] for name in constraint.intervals or []]
        if constraint.demand_vars:
            demands = [variables[name] for name in constraint.demand_vars]
        else:
            demands = list(constraint.demands or [])
        capacity = variables[constraint.capacity_var] if constraint.capacity_var else int(constraint.capacity or 0)
        ct = model.AddCumulative(ivs, demands, capacity)
        _maybe_enforce(ct, enforcement)
    elif kind == "element":
        index = variables[constraint.index or ""]
        target = variables[constraint.target or ""]
        array = [variables[name] for name in constraint.array] if constraint.array else list(constraint.array_consts or [])
        ct = model.AddElement(index, array, target)
        _maybe_enforce(ct, enforcement)
    elif kind == "table":
        tuple_vars = [variables[name] for name in constraint.vars or []]
        ct = model.AddAllowedAssignments(tuple_vars, constraint.tuples or [])
        _maybe_enforce(ct, enforcement)
    elif kind == "max_equality":
        ct = model.AddMaxEquality(variables[constraint.target or ""], [variables[name] for name in constraint.vars or []])
        _maybe_enforce(ct, enforcement)
    elif kind == "min_equality":
        ct = model.AddMinEquality(variables[constraint.target or ""], [variables[name] for name in constraint.vars or []])
        _maybe_enforce(ct, enforcement)
    elif kind == "abs_equality":
        ct = model.AddAbsEquality(variables[constraint.target or ""], variables[constraint.expr_var or ""])
        _maybe_enforce(ct, enforcement)
    else:
        raise CompileError(f"不支持的约束类型: {kind}")
