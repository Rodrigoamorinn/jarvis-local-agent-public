"""
Fila local de aprovacoes do Jarvis.

Mantem um registro leve de acoes sensiveis em andamento e seu desfecho.
Serve de base para o approval center visual.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any


QUEUE_PATH = Path.home() / "Jarvis" / "cache" / "approval_queue.json"


def _load() -> list[dict[str, Any]]:
    if not QUEUE_PATH.exists():
        return []
    try:
        return json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(items: list[dict[str, Any]]) -> None:
    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUEUE_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def enqueue(*, actor: str, title: str, detail: str, reason: str, kind: str = "review") -> str:
    items = _load()
    approval_id = str(uuid.uuid4())
    items.append({
        "id": approval_id,
        "actor": actor,
        "title": title[:200],
        "detail": detail[:500],
        "reason": reason[:300],
        "kind": kind,
        "status": "pending",
        "created_at": int(time.time()),
        "resolved_at": None,
    })
    _save(items)
    return approval_id


def resolve(approval_id: str, status: str) -> None:
    items = _load()
    changed = False
    for item in items:
        if item.get("id") == approval_id:
            item["status"] = status
            item["resolved_at"] = int(time.time())
            changed = True
            break
    if changed:
        _save(items)


def list_items(limit: int = 50, status: str | None = None) -> list[dict[str, Any]]:
    items = _load()
    if status:
        items = [x for x in items if x.get("status") == status]
    items.sort(key=lambda x: (x.get("created_at") or 0), reverse=True)
    return items[:limit]


def count_pending() -> int:
    return len([x for x in _load() if x.get("status") == "pending"])
