"""
audit.py — Log auditavel de toda acao que passa pelo runner.

Formato: JSONL em ~/Jarvis/logs/audit.jsonl
Uma linha por evento. Nunca apaga, so append.

Campos:
  ts            — timestamp ISO 8601
  user          — usuario local
  intent        — o que o usuario pediu (texto original)
  declared      — o que o Jarvis declarou que ia fazer
  category      — shell / url / file_write
  command       — comando/URL efetivo
  level         — green / yellow / red / block
  confirmed     — bool (true se passou por double_confirm)
  executed      — bool (true se chegou a executar)
  exit_code     — codigo de saida (se shell)
  error         — mensagem de erro se falhou
  duration_ms   — tempo de execucao

Uso:
  from jarvis.security.audit import log_event
  log_event(intent="...", declared="...", ...)
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


def _audit_file() -> Path:
    from .config import get as get_config
    cfg = get_config()
    path = cfg.audit_log
    if path.suffix == "":
        return path / "audit.jsonl"
    return path


def _audit_dir() -> Path:
    return _audit_file().parent


def _ensure_dir() -> None:
    _audit_dir().mkdir(parents=True, exist_ok=True)


def log_event(
    *,
    intent: str,
    declared: str,
    category: str,
    command: str,
    level: str,
    confirmed: Optional[bool] = None,
    executed: bool = False,
    exit_code: Optional[int] = None,
    error: Optional[str] = None,
    duration_ms: Optional[int] = None,
    extra: Optional[dict[str, Any]] = None,
) -> None:
    """Escreve um evento no log auditavel."""
    _ensure_dir()

    event = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "user": os.environ.get("USER", "unknown"),
        "intent": intent[:500],
        "declared": declared[:500],
        "category": category,
        "command": command[:500],
        "level": level,
        "confirmed": confirmed,
        "executed": executed,
        "exit_code": exit_code,
        "error": error[:500] if error else None,
        "duration_ms": duration_ms,
    }
    if extra:
        event["extra"] = extra

    try:
        with _audit_file().open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except Exception as e:
        # Fallback: log nao deve quebrar a execucao
        print(f"[AUDIT] Falha ao gravar log: {e}")


def read_last(n: int = 50) -> list[dict[str, Any]]:
    """Le os ultimos N eventos."""
    audit_file = _audit_file()
    if not audit_file.exists():
        return []
    with audit_file.open("r", encoding="utf-8") as f:
        lines = f.readlines()
    events = []
    for line in lines[-n:]:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def count_by_level(since_hours: int = 24) -> dict[str, int]:
    """Conta eventos por nivel nas ultimas N horas."""
    audit_file = _audit_file()
    if not audit_file.exists():
        return {}
    cutoff = time.time() - (since_hours * 3600)
    counts: dict[str, int] = {}
    with audit_file.open("r", encoding="utf-8") as f:
        for line in f:
            try:
                ev = json.loads(line)
                ts = datetime.fromisoformat(ev["ts"]).timestamp()
                if ts < cutoff:
                    continue
                lvl = ev.get("level", "unknown")
                counts[lvl] = counts.get(lvl, 0) + 1
            except Exception:
                continue
    return counts


# ---------- CLI de leitura ----------

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "count":
        print(json.dumps(count_by_level(), indent=2))
    else:
        for ev in read_last(20):
            print(json.dumps(ev, ensure_ascii=False, indent=2))
