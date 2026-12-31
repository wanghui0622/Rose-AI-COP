from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


VarKind = Literal["bool", "int", "interval"]
ConstraintKind = Literal[
    "linear",
    "all_different",
    "exactly_one",
    "at_most_one",
    "at_least_one",
    "implication",
    "equality",
    "no_overlap",
    "cumulative",
    "element",
    "table",
    "max_equality",
    "min_equality",
    "abs_equality",
]
Sense = Literal["<=", ">=", "=="]
ObjectiveSense = Literal["minimize", "maximize"]


class Domain(BaseModel):
    min: Optional[int] = None
    max: Optional[int] = None
    values: Optional[list[int]] = None


class Variable(BaseModel):
    name: str
    kind: VarKind
    domain: Optional[Domain] = None
    description: str = ""
    start: Optional[str] = None
    size: Optional[int] = None
    size_var: Optional[str] = None
    end: Optional[str] = None
    optional: bool = False
    presence: Optional[str] = None


class LinearTerm(BaseModel):
    var: str
    coeff: int = 1


class Constraint(BaseModel):
    id: str
    kind: ConstraintKind
    description: str = ""
    terms: Optional[list[LinearTerm]] = None
    sense: Optional[Sense] = None
    rhs: Optional[int] = None
    vars: Optional[list[str]] = None
    literals: Optional[list[str]] = None
    if_lit: Optional[str] = None
    then_lit: Optional[str] = None
    left: Optional[str] = None
    right: Optional[str] = None
    right_const: Optional[int] = None
    intervals: Optional[list[str]] = None
    demands: Optional[list[int]] = None
    demand_vars: Optional[list[str]] = None
    capacity: Optional[int] = None
    capacity_var: Optional[str] = None
    index: Optional[str] = None
    array: Optional[list[str]] = None
    array_consts: Optional[list[int]] = None
    target: Optional[str] = None
    tuples: Optional[list[list[int]]] = None
    expr_var: Optional[str] = None


class Objective(BaseModel):
    sense: ObjectiveSense
    terms: list[LinearTerm]
    description: str = ""


class OptimizationModelIR(BaseModel):
    name: str
    description: str = ""
    variables: list[Variable]
    constraints: list[Constraint]
    objectives: list[Objective] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("模型名称不能为空")
        return value.strip()
