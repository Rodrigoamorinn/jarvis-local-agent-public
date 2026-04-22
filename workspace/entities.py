"""
Operacoes de entidades do workspace local.

Este modulo cria artefatos locais padronizados para o Jarvis operar como
workspace manager, em vez de apenas contar arquivos soltos.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(text: str, max_len: int = 64) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    text = re.sub(r"-{2,}", "-", text)
    return (text or "item")[:max_len].strip("-") or "item"


def short_ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def title_from_slug(value: str) -> str:
    return value.replace("-", " ").strip().title() or "Untitled"


@dataclass(frozen=True)
class WorkspaceArtifact:
    kind: str
    path: Path
    title: str
    created_at: str
    metadata: dict[str, Any]

    def to_summary(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "path": str(self.path),
            "title": self.title,
            "created_at": self.created_at,
            "metadata": self.metadata,
        }


class WorkspaceEntityStore:
    def __init__(self, root: Path):
        self.root = root

    def _write_json(self, path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def _write_text(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.rstrip() + "\n", encoding="utf-8")

    def ensure_templates(self) -> None:
        playbooks = self.root / "playbooks"
        playbooks.mkdir(parents=True, exist_ok=True)

        templates: dict[str, str] = {
            "research_brief_template.md": (
                "# Research Brief\n\n"
                "## Objective\n- Define o que precisa ser respondido.\n\n"
                "## Key Questions\n- Quais dados faltam?\n- Quais riscos precisam de validacao?\n\n"
                "## Sources\n- Liste condados, sites, docs e evidencias.\n\n"
                "## Findings\n- Resuma fatos confirmados.\n\n"
                "## Risks\n- Liste riscos, incertezas e bloqueios.\n\n"
                "## Next Actions\n- Proximos passos recomendados.\n"
            ),
            "due_diligence_template.md": (
                "# Due Diligence Packet\n\n"
                "## Property Snapshot\n- Address\n- Parcel / APN\n- County\n\n"
                "## Auction Context\n- Auction id\n- Sale date\n- Opening bid\n\n"
                "## Risk Review\n- Title / lien\n- Occupancy\n- Condition\n- Access\n\n"
                "## Decision\n- Go / No-go / Escalate\n"
            ),
            "task_schema_example.json": json.dumps(
                {
                    "id": "task-20260420-120000-example",
                    "title": "Review county deed process",
                    "status": "open",
                    "priority": "medium",
                    "created_at": utc_now_iso(),
                    "updated_at": utc_now_iso(),
                    "tags": ["county", "research"],
                    "owner": "jarvis",
                    "notes": "",
                    "links": [],
                },
                ensure_ascii=False,
                indent=2,
            ),
        }

        for name, content in templates.items():
            path = playbooks / name
            if not path.exists():
                self._write_text(path, content)

    def create_task(
        self,
        title: str,
        *,
        priority: str = "medium",
        tags: list[str] | None = None,
        notes: str = "",
        owner: str = "jarvis",
    ) -> WorkspaceArtifact:
        created_at = utc_now_iso()
        task_id = f"task-{short_ts()}-{slugify(title, max_len=32)}"
        payload = {
            "id": task_id,
            "title": title.strip() or title_from_slug(task_id),
            "status": "open",
            "priority": priority,
            "created_at": created_at,
            "updated_at": created_at,
    "tags": tags or ["workspace"],
            "owner": owner,
            "notes": notes,
            "links": [],
        }
        path = self.root / "tasks" / f"{task_id}.json"
        self._write_json(path, payload)
        return WorkspaceArtifact("task", path, payload["title"], created_at, payload)

    def update_task_status(self, task_ref: str, status: str) -> WorkspaceArtifact | None:
        status = status.strip().lower()
        for path in sorted((self.root / "tasks").glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            task_id = str(payload.get("id", ""))
            title = str(payload.get("title", ""))
            if task_ref in (task_id, path.stem, slugify(title)):
                payload["status"] = status
                payload["updated_at"] = utc_now_iso()
                self._write_json(path, payload)
                return WorkspaceArtifact("task", path, title or path.stem, payload["updated_at"], payload)
        return None

    def list_tasks(self, *, limit: int = 8, status: str | None = None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        base = self.root / "tasks"
        for path in sorted(base.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if status and str(payload.get("status", "")).strip().lower() != status.lower():
                continue
            payload["_path"] = str(path)
            out.append(payload)
            if len(out) >= limit:
                break
        return out

    def create_research_brief(
        self,
        subject: str,
        *,
        category: str = "general",
        objective: str = "",
    ) -> WorkspaceArtifact:
        created_at = utc_now_iso()
        brief_slug = slugify(subject, max_len=40)
        path = self.root / "research" / f"{short_ts()}-{brief_slug}.md"
        title = subject.strip() or title_from_slug(brief_slug)
        body = (
            f"# Research Brief - {title}\n\n"
            f"- Created: {created_at}\n"
            f"- Category: {category}\n"
            f"- Owner: Jarvis\n\n"
            "## Objective\n"
            f"{objective.strip() or f'Build a research brief for {title}.'}\n\n"
            "## Key Questions\n"
            "- What is already known?\n"
            "- What still needs verification?\n"
            "- Which sources should be prioritized?\n\n"
            "## Findings\n"
            "- Pending research.\n\n"
            "## Risks\n"
            "- Add title, auction, access, occupancy, and data-quality risks here.\n\n"
            "## Next Actions\n"
            "- Gather county sources.\n"
            "- Capture auction evidence.\n"
            "- Convert findings into tasks or decisions.\n"
        )
        self._write_text(path, body)
        return WorkspaceArtifact(
            "research_brief",
            path,
            title,
            created_at,
            {"subject": title, "category": category},
        )

    def create_record(self, kind: str, name: str, *, notes: str = "") -> WorkspaceArtifact:
        created_at = utc_now_iso()
        safe_kind = kind.strip().lower()
        if safe_kind not in {"county", "auction", "property"}:
            raise ValueError(f"Unsupported record kind: {kind}")

        record_id = f"{safe_kind}-{short_ts()}-{slugify(name, max_len=32)}"
        payload = {
            "id": record_id,
            "kind": safe_kind,
            "name": name.strip() or title_from_slug(record_id),
            "created_at": created_at,
            "updated_at": created_at,
            "status": "active",
            "notes": notes,
            "links": [],
            "tags": ["workspace", safe_kind],
        }
        folder = {
            "county": "counties",
            "auction": "auctions",
            "property": "properties",
        }[safe_kind]
        path = self.root / folder / f"{record_id}.json"
        self._write_json(path, payload)
        return WorkspaceArtifact(safe_kind, path, payload["name"], created_at, payload)

    def recent_artifacts(self, *, limit: int = 6) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for folder, kind in (
            ("tasks", "task"),
            ("research", "research_brief"),
            ("counties", "county"),
            ("auctions", "auction"),
            ("properties", "property"),
            ("reports", "report"),
            ("memory", "memory"),
        ):
            base = self.root / folder
            if not base.exists():
                continue
            for path in base.iterdir():
                if not path.is_file():
                    continue
                title = path.stem
                if path.suffix.lower() == ".json":
                    try:
                        payload = json.loads(path.read_text(encoding="utf-8"))
                        title = str(payload.get("title") or payload.get("name") or path.stem)
                    except Exception:
                        title = path.stem
                rows.append(
                    {
                        "kind": kind,
                        "path": str(path),
                        "title": title,
                        "mtime": path.stat().st_mtime,
                    }
                )
        rows.sort(key=lambda item: item["mtime"], reverse=True)
        return rows[:limit]
