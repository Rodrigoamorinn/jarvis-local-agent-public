"""
response.speak - action type que o Jarvis fala um template.

Template suporta placeholders:
    {date}       2026-04-19
    {date_pt}    19 de abril de 2026
    {time}       10:23
    {time_pt}    10 e 23
    {weekday}    Saturday
    {weekday_pt} Sabado
    {hour}       10
    {minute}     23
    {part_of_day} manha/tarde/noite/madrugada
    + qualquer var do contexto da skill

Exemplo em TOML:

    [[step]]
    action = "response.speak"
    template = "Eai boss, bom dia! Hoje e {date_pt}, sao {time_pt} da {part_of_day}."

Integracao: importar do runner.py e adicionar no _rodar_step:

    if action == "response.speak":
        from .response_speak import render_e_falar
        return render_e_falar(step, ctx, tts_say=self._tts_say)

O runner precisa expor self._tts_say (callback injetado pela GUI).
"""
from __future__ import annotations
import datetime as dt
import re
from typing import Any, Callable, Dict, Optional


_MESES_PT = {
    1: "janeiro", 2: "fevereiro", 3: "março", 4: "abril",
    5: "maio", 6: "junho", 7: "julho", 8: "agosto",
    9: "setembro", 10: "outubro", 11: "novembro", 12: "dezembro",
}
_DIAS_PT = {
    0: "Segunda", 1: "Terça", 2: "Quarta", 3: "Quinta",
    4: "Sexta", 5: "Sábado", 6: "Domingo",
}


def _parte_do_dia(h: int) -> str:
    if 5 <= h < 12: return "manhã"
    if 12 <= h < 18: return "tarde"
    if 18 <= h < 23: return "noite"
    return "madrugada"


def _time_pt(h: int, m: int) -> str:
    """10:23 -> 'dez e vinte e tres'. Versao simples: 'dez e vinte e tres'
    ou fallback '10 e 23'."""
    if m == 0:
        return f"{h} em ponto"
    if m == 30:
        return f"{h} e meia"
    return f"{h} e {m:02d}"


def render(template: str, ctx: Dict[str, Any]) -> str:
    now = dt.datetime.now()
    variaveis = {
        "date": now.strftime("%Y-%m-%d"),
        "date_pt": f"{now.day} de {_MESES_PT[now.month]} de {now.year}",
        "time": now.strftime("%H:%M"),
        "time_pt": _time_pt(now.hour, now.minute),
        "weekday": now.strftime("%A"),
        "weekday_pt": _DIAS_PT[now.weekday()],
        "hour": now.hour,
        "minute": now.minute,
        "part_of_day": _parte_do_dia(now.hour),
        **{k: v for k, v in ctx.items() if not k.startswith("_")},
    }
    try:
        return template.format(**variaveis)
    except KeyError as e:
        # placeholder faltando - devolve template bruto, logamos no runner
        return template


def _limpar_texto_para_fala_local(texto: str) -> str:
    texto = re.sub(r'```[\s\S]*?```', '', texto)
    texto = texto.replace('**', '').replace('*', '').replace('#', '')
    texto = texto.replace('`', '').replace('_', ' ')
    texto = re.sub(r'\s+', ' ', texto).strip()
    return texto


def render_e_falar(step: Dict[str, Any],
                    ctx: Dict[str, Any],
                    tts_say: Optional[Callable[[str], None]] = None) -> str:
    """
    Renderiza e fala o template. Retorna o texto gerado pro log.
    tts_say = callback pra GUI. Se None, so retorna (util em testes).
    """
    template = str(step.get("template", ""))
    if not template:
        raise ValueError("response.speak sem 'template'")
    texto = _limpar_texto_para_fala_local(render(template, ctx))
    if tts_say:
        try:
            tts_say(texto)
        except Exception as e:
            return f"[falha tts: {e}] {texto[:80]}"
    return texto
