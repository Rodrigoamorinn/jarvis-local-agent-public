"""
jarvis.security — Camada de governanca do Jarvis.

API publica:
  - classify(action, kind)         -> Verdict (RiskLevel + motivo)
  - require_confirmation(request)  -> bool
  - log_event(...)                 -> None
  - domain_whitelist.lookup(host)  -> "safe" | "restricted" | "blocked" | "unknown"

Uso basico no runner:
  from jarvis.security import classify, require_confirmation, log_event, RiskLevel
  from jarvis.security.double_confirm import ConfirmationRequest

  verdict = classify(cmd, kind="shell")
  if verdict.level == RiskLevel.BLOCK:
      log_event(..., executed=False)
      return "bloqueado"
  if verdict.level == RiskLevel.RED:
      ok = require_confirmation(ConfirmationRequest(
          action_summary=declared, command_preview=cmd, risk_reason=verdict.reason
      ))
      if not ok:
          log_event(..., confirmed=False, executed=False)
          return "cancelado"
  # executa
"""

from .command_guard import (
    RiskLevel,
    Verdict,
    classify,
    classify_shell,
    classify_url,
    classify_file_write,
)
from .double_confirm import ConfirmationRequest, require_confirmation
from .audit import log_event, read_last, count_by_level
from . import domain_whitelist
from .modes import OperationMode, ModeController, get_mode_spec
from .policy_engine import PolicyDecision, evaluate_action, resolve_action_category
from .approval_queue import enqueue as queue_approval, resolve as resolve_approval, list_items as list_approvals, count_pending as count_pending_approvals

__all__ = [
    "RiskLevel",
    "Verdict",
    "classify",
    "classify_shell",
    "classify_url",
    "classify_file_write",
    "ConfirmationRequest",
    "require_confirmation",
    "log_event",
    "read_last",
    "count_by_level",
    "domain_whitelist",
    "OperationMode",
    "ModeController",
    "get_mode_spec",
    "PolicyDecision",
    "evaluate_action",
    "resolve_action_category",
    "queue_approval",
    "resolve_approval",
    "list_approvals",
    "count_pending_approvals",
]
