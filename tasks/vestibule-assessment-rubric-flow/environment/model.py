"""Shared data model for the assessment prototype."""
from __future__ import annotations

from dataclasses import dataclass, field


class ValidationError(Exception):
    pass


@dataclass
class Question:
    id: str
    kind: str
    stem: str
    options: list = field(default_factory=list)
    answer_index: int | None = None
    rubric: list = field(default_factory=list)
    max_points: int = 0
    source_block: dict | None = None


@dataclass
class Test:
    id: str
    exam: str
    questions: list = field(default_factory=list)
