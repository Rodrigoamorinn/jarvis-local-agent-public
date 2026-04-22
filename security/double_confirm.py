"""
double_confirm.py — Fluxo de confirmacao explicita pra acoes de risco.

Quando o command_guard retorna RED, o runner chama require_confirmation().
Ela:
  1. Fala o plano via TTS Felipe (se disponivel)
  2. Imprime o plano no terminal/orb
  3. Espera resposta do usuario (texto OU voz via Whisper)
  4. Retorna True se a resposta for afirmativa ("sim", "pode", "confirmo", "go")
  5. Retorna False em qualquer outro caso

Integra com: tts_xtts/server.py (voz) e whisper (STT).
Fallback: input() puro no terminal.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from typing import Optional

AFFIRMATIVE = {
    "sim", "s", "pode", "confirmo", "confirma", "confirmado",
    "vai", "go", "yes", "y", "ok", "okay", "manda", "faz",
    "pode ir", "pode fazer", "tudo bem", "beleza"
}

NEGATIVE = {
    "nao", "n", "no", "cancela", "cancelar", "para", "stop",
    "espera", "aguarda", "pera", "nao faz", "deixa"
}


@dataclass
class ConfirmationRequest:
    action_summary: str      # Uma linha descrevendo a acao
    command_preview: str     # Comando/URL que seria executado
    risk_reason: str         # Por que foi marcado como RED
    requires_voice: bool = False  # Forca confirmacao por voz (futuro)


def _speak(text: str) -> None:
    """Tenta falar via TTS Felipe. Silencia erro se nao disponivel."""
    try:
        # Endpoint padrao do tts_xtts/server.py
        import urllib.request
        import urllib.parse
        import json

        payload = json.dumps({"text": text, "voice": "felipe"}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11435/speak",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=2.0)
    except Exception:
        # TTS nao disponivel — continua sem voz
        pass


def _listen_text(prompt: str, timeout: Optional[float] = None) -> str:
    """Le resposta do usuario via stdin. Futuro: integrar Whisper."""
    try:
        sys.stdout.write(f"\n{prompt}\n>>> ")
        sys.stdout.flush()
        return input().strip().lower()
    except (EOFError, KeyboardInterrupt):
        return ""


def require_confirmation(request: ConfirmationRequest) -> bool:
    """
    Bloqueia ate receber confirmacao explicita do usuario.
    Retorna True se confirmou, False se negou ou timeout.
    """
    plan = (
        f"\n{'=' * 60}\n"
        f"[CONFIRMACAO NECESSARIA — ACAO DE RISCO]\n"
        f"{'=' * 60}\n"
        f"  Resumo: {request.action_summary}\n"
        f"  Comando: {request.command_preview}\n"
        f"  Motivo do risco: {request.risk_reason}\n"
        f"{'=' * 60}\n"
    )
    sys.stdout.write(plan)
    sys.stdout.flush()

    # Fala resumo curto
    spoken = f"Acao de risco. {request.action_summary}. Confirma?"
    _speak(spoken)

    # Le resposta
    answer = _listen_text(
        "Responde 'sim'/'pode' pra eu executar, ou 'nao'/'cancela' pra parar:"
    )

    if not answer:
        _speak("Sem resposta. Cancelei.")
        print("[CONFIRMACAO] Sem resposta — cancelado.")
        return False

    # Normaliza: primeira palavra
    first_word = answer.split()[0] if answer.split() else answer

    if first_word in AFFIRMATIVE or answer in AFFIRMATIVE:
        _speak("Confirmado. Executando.")
        print("[CONFIRMACAO] OK — executando.")
        return True

    if first_word in NEGATIVE or answer in NEGATIVE:
        _speak("Cancelado.")
        print("[CONFIRMACAO] Negado — cancelado.")
        return False

    _speak("Resposta nao reconhecida. Cancelando por seguranca.")
    print(f"[CONFIRMACAO] Resposta ambigua ('{answer}') — cancelado por seguranca.")
    return False


def pedir(
    *,
    titulo: str,
    detalhe: str,
    motivo: str,
    actor: str = "jarvis",
    force_verbal: bool = False,
) -> bool:
    """
    Compat wrapper usado pelos fluxos mais novos.

    Hoje faz a mesma confirmacao textual do require_confirmation().
    Mantemos esta funcao para estabilizar a API antes da integracao
    de um approval center visual completo.
    """
    req = ConfirmationRequest(
        action_summary=f"{actor}: {titulo}",
        command_preview=detalhe,
        risk_reason=motivo,
        requires_voice=force_verbal,
    )
    return require_confirmation(req)


# ---------- CLI de teste ----------

if __name__ == "__main__":
    req = ConfirmationRequest(
        action_summary="Baixar arquivo de URL externa",
        command_preview="curl -O https://example.com/data.csv",
        risk_reason="baixa dado de URL externa",
    )
    result = require_confirmation(req)
    print(f"\nResultado: {'EXECUTAR' if result else 'CANCELAR'}")
