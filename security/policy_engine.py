"""
Policy engine unificado do Jarvis.

Camadas:
1. classificacao base (shell/url/file_write)
2. categoria de acao
3. restricao adicional por modo operacional
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .command_guard import RiskLevel, Verdict, classify
from .config import get as get_config
from .modes import OperationMode


@dataclass
class PolicyDecision:
    verdict: Verdict
    mode: OperationMode
    allowed: bool
    final_level: RiskLevel
    final_reason: str
    action_category: str


def resolve_action_category(action_name: Optional[str], kind: str, verdict: Optional[Verdict] = None) -> str:
    cfg = get_config()
    if action_name:
        explicit = cfg.action_categories.get(action_name)
        if explicit:
            return explicit

    if kind == "shell" and verdict is not None:
        if verdict.level == RiskLevel.GREEN:
            return "read_only"
        return "destructive"

    fallback = {
        "url": "read_only",
        "file_write": "write",
    }
    return fallback.get(kind, "unknown")


def _mode_blocks_category(mode: OperationMode, category: str) -> Optional[str]:
    if mode == OperationMode.OBSERVE:
        if category != "read_only":
            return "modo OBSERVE permite apenas leitura e analise"
    elif mode == OperationMode.RESEARCH:
        if category in {"destructive", "admin"}:
            return "modo RESEARCH bloqueia execucao destrutiva e manutencao"
    elif mode == OperationMode.DRAFT:
        if category in {"destructive", "admin"}:
            return "modo DRAFT permite preparar artefatos, nao executar destruicao"
    elif mode == OperationMode.EXECUTE:
        if category == "admin":
            return "modo EXECUTE nao modifica o proprio Jarvis"
    return None


def _mode_blocks_verdict(mode: OperationMode, verdict: Verdict, category: str) -> Optional[str]:
    if verdict.level == RiskLevel.BLOCK:
        return verdict.reason

    if mode == OperationMode.OBSERVE:
        if verdict.category in {"file_write"}:
            return "modo OBSERVE bloqueia escrita em disco"
        if verdict.category == "url" and verdict.level != RiskLevel.GREEN:
            return "modo OBSERVE bloqueia acesso externo"
        if verdict.category == "shell" and verdict.level != RiskLevel.GREEN:
            return "modo OBSERVE bloqueia shell mutavel ou desconhecido"

    if mode == OperationMode.RESEARCH:
        if verdict.category == "shell" and verdict.level != RiskLevel.GREEN:
            return "modo RESEARCH so aceita shell somente-leitura"

    if mode == OperationMode.DRAFT:
        if verdict.category == "shell" and verdict.level != RiskLevel.GREEN:
            return "modo DRAFT nao executa shell mutavel"

    if mode == OperationMode.EXECUTE:
        return None

    if mode == OperationMode.ADMIN:
        return None

    return None


def evaluate_action(
    action: str,
    *,
    kind: str = "shell",
    action_name: Optional[str] = None,
    mode: OperationMode = OperationMode.OBSERVE,
) -> PolicyDecision:
    verdict = classify(action, kind=kind)
    category = resolve_action_category(action_name, kind, verdict)

    category_block = _mode_blocks_category(mode, category)
    if category_block:
        return PolicyDecision(
            verdict=verdict,
            mode=mode,
            allowed=False,
            final_level=RiskLevel.BLOCK,
            final_reason=category_block,
            action_category=category,
        )

    verdict_block = _mode_blocks_verdict(mode, verdict, category)
    if verdict_block:
        return PolicyDecision(
            verdict=verdict,
            mode=mode,
            allowed=False,
            final_level=RiskLevel.BLOCK,
            final_reason=verdict_block,
            action_category=category,
        )

    return PolicyDecision(
        verdict=verdict,
        mode=mode,
        allowed=(verdict.level != RiskLevel.BLOCK),
        final_level=verdict.level,
        final_reason=verdict.reason,
        action_category=category,
    )
