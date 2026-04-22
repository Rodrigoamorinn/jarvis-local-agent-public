"""Tipos compartilhados do runtime de skills."""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class ConfirmResult(Enum):
    YES = "yes"
    NO = "no"
    ABORT = "abort"


@dataclass
class StepLog:
    step_index: int
    action: str
    summary: str
    ok: bool
    detail: str = ""


@dataclass
class SkillResult:
    skill_name: str
    ok: bool
    aborted: bool = False
    steps: List[StepLog] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)
    erro: Optional[str] = None
