"""
Gerente do workspace local do Jarvis.

Cria a estrutura base e expoe estatisticas leves para a GUI.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .entities import WorkspaceArtifact, WorkspaceEntityStore

WORKSPACE_ROOT = Path.home() / "Jarvis" / "workspace"
WORKSPACE_DIRS = [
    "inbox",
    "tasks",
    "research",
    "counties",
    "auctions",
    "properties",
    "playbooks",
    "reports",
    "memory",
    "audit",
]


class WorkspaceManager:
    def __init__(self, root: Path = WORKSPACE_ROOT):
        self.root = root
        self.store = WorkspaceEntityStore(root)

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for name in WORKSPACE_DIRS:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self.store.ensure_templates()

    def _count_files(self, subdir: str, patterns: tuple[str, ...] = ("*.md", "*.json", "*.txt", "*.toml")) -> int:
        base = self.root / subdir
        if not base.exists():
            return 0
        total = 0
        for pat in patterns:
            total += sum(1 for _ in base.rglob(pat))
        return total

    def _task_summary(self) -> dict[str, int]:
        base = self.root / "tasks"
        out = {"open": 0, "in_progress": 0, "done": 0}
        if not base.exists():
            return out
        for p in base.rglob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            status = str(data.get("status", "open")).strip().lower()
            if status in out:
                out[status] += 1
            else:
                out["open"] += 1
        return out

    def stats(self) -> dict[str, Any]:
        self.ensure()
        tasks = self._task_summary()
        recent = self.store.recent_artifacts(limit=3)
        return {
            "root": str(self.root),
            "research_docs": self._count_files("research"),
            "reports": self._count_files("reports"),
            "memory_notes": self._count_files("memory"),
            "county_files": self._count_files("counties"),
            "auction_files": self._count_files("auctions"),
            "property_files": self._count_files("properties"),
            "task_open": tasks["open"],
            "task_in_progress": tasks["in_progress"],
            "task_done": tasks["done"],
            "recent": recent,
        }

    def create_task(
        self,
        title: str,
        *,
        priority: str = "medium",
        tags: list[str] | None = None,
        notes: str = "",
    ) -> WorkspaceArtifact:
        self.ensure()
        return self.store.create_task(title, priority=priority, tags=tags, notes=notes)

    def update_task_status(self, task_ref: str, status: str) -> WorkspaceArtifact | None:
        self.ensure()
        return self.store.update_task_status(task_ref, status)

    def list_tasks(self, *, limit: int = 8, status: str | None = None) -> list[dict[str, Any]]:
        self.ensure()
        return self.store.list_tasks(limit=limit, status=status)

    def create_research_brief(
        self,
        subject: str,
        *,
        category: str = "general",
        objective: str = "",
    ) -> WorkspaceArtifact:
        self.ensure()
        return self.store.create_research_brief(subject, category=category, objective=objective)

    def create_record(self, kind: str, name: str, *, notes: str = "") -> WorkspaceArtifact:
        self.ensure()
        return self.store.create_record(kind, name, notes=notes)

    def recent_artifacts(self, *, limit: int = 6) -> list[dict[str, Any]]:
        self.ensure()
        return self.store.recent_artifacts(limit=limit)
