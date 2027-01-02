from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ModelingDraft:
    ir: dict[str, Any]
    source: str
    notes: list[str] = field(default_factory=list)
    raw_model_output: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ir": self.ir,
            "source": self.source,
            "notes": self.notes,
            "raw_model_output": self.raw_model_output,
        }


class Modeler(Protocol):
    name: str

    def available(self) -> bool: ...

    def build(self, problem_text: str) -> ModelingDraft: ...
