"""
Modos operacionais do Jarvis.

Objetivo:
- dar ao runtime um estado operacional explicito
- persistir o modo atual fora do prompt
- permitir que GUI, policy engine e workflows consultem a mesma fonte
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from .config import get as get_config


class OperationMode(str, Enum):
    OBSERVE = "observe"
    RESEARCH = "research"
    DRAFT = "draft"
    EXECUTE = "execute"
    ADMIN = "admin"


@dataclass(frozen=True)
class ModeSpec:
    mode: OperationMode
    label_pt: str
    short_label: str
    description_pt: str
    color: str


MODE_SPECS: dict[OperationMode, ModeSpec] = {
    OperationMode.OBSERVE: ModeSpec(
        mode=OperationMode.OBSERVE,
        label_pt="Observador",
        short_label="OBSERVADOR",
        description_pt="Somente leitura e analise",
        color="#4fbfa8",
    ),
    OperationMode.RESEARCH: ModeSpec(
        mode=OperationMode.RESEARCH,
        label_pt="Analista",
        short_label="ANALISTA",
        description_pt="Pesquisa controlada e verificacao de informacoes",
        color="#00e5ff",
    ),
    OperationMode.DRAFT: ModeSpec(
        mode=OperationMode.DRAFT,
        label_pt="Preparo",
        short_label="PREPARO",
        description_pt="Preparar artefatos sem executar irreversiveis",
        color="#ffaa00",
    ),
    OperationMode.EXECUTE: ModeSpec(
        mode=OperationMode.EXECUTE,
        label_pt="Operador",
        short_label="OPERADOR",
        description_pt="Operacoes aprovadas e workflows ativos",
        color="#00ff9c",
    ),
    OperationMode.ADMIN: ModeSpec(
        mode=OperationMode.ADMIN,
        label_pt="Administrador",
        short_label="ADMINISTRADOR",
        description_pt="Manutencao do proprio Jarvis e da policy",
        color="#ff3366",
    ),
}


DEFAULT_MODE = OperationMode.OBSERVE
STATE_PATH = Path.home() / "Jarvis" / "cache" / "mode_state.json"
MODE_ORDER = [
    OperationMode.OBSERVE,
    OperationMode.RESEARCH,
    OperationMode.DRAFT,
    OperationMode.EXECUTE,
    OperationMode.ADMIN,
]


def get_mode_spec(mode: OperationMode | str) -> ModeSpec:
    mode_enum = mode if isinstance(mode, OperationMode) else OperationMode(str(mode))
    return MODE_SPECS[mode_enum]


class ModeController:
    def __init__(self, path: Path = STATE_PATH):
        self.path = path
        cfg = get_config()
        try:
            self.current_mode = OperationMode(cfg.default_mode)
        except Exception:
            self.current_mode = DEFAULT_MODE
        self.load()

    def load(self) -> OperationMode:
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                raw = str(data.get("current_mode", DEFAULT_MODE.value)).strip().lower()
                self.current_mode = OperationMode(raw)
        except Exception:
            self.current_mode = DEFAULT_MODE
        return self.current_mode

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"current_mode": self.current_mode.value}
        self.path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")

    def set_mode(self, mode: OperationMode | str) -> OperationMode:
        mode_enum = mode if isinstance(mode, OperationMode) else OperationMode(str(mode).strip().lower())
        self.current_mode = mode_enum
        self.save()
        return self.current_mode

    def cycle_mode(self) -> OperationMode:
        idx = MODE_ORDER.index(self.current_mode)
        next_mode = MODE_ORDER[(idx + 1) % len(MODE_ORDER)]
        return self.set_mode(next_mode)

    def spec(self) -> ModeSpec:
        return get_mode_spec(self.current_mode)

    def summary_pt(self) -> str:
        return self.spec().description_pt
