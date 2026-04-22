"""
command_guard.py — Classificador de risco de acoes do Jarvis.

Todo comando/URL/acao passa por aqui ANTES de executar.
Retorna RiskLevel + motivo. Quem chama decide o que fazer com o resultado
(runner.py chama double_confirm quando nivel == RED).

Open-source safety layer.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass
from enum import Enum
from typing import Optional
from urllib.parse import urlparse

from . import domain_whitelist
from .config import get as get_config


class RiskLevel(str, Enum):
    GREEN = "green"      # Executa direto
    YELLOW = "yellow"    # Declara e executa
    RED = "red"          # Declara, pede confirmacao, so executa com "sim"
    BLOCK = "block"      # Nunca executa


@dataclass
class Verdict:
    level: RiskLevel
    reason: str
    category: str  # "shell" | "url" | "file_write" | "package" | "system" | "unknown"
    command_preview: str

    def __str__(self) -> str:
        return f"[{self.level.value.upper()}] {self.category}: {self.reason}"


# ---------- Regras de caminho ----------

BLOCKED_PATH_PATTERNS = [
    r"\.env(\b|$)",
    r"\.ssh/",
    r"\.gnupg/",
    r"credentials",
    r"private[_-]?key",
    r"\.pem(\b|$)",
    r"wallet",
    r"keychain",
    r"/System/",
    r"/Library/Keychains/",
]

USER_HOME_READ_OK = [
    os.path.expanduser("~/Documents"),
    os.path.expanduser("~/Desktop"),
    os.path.expanduser("~/Downloads"),
    os.path.expanduser("~/Jarvis"),
    os.path.expanduser("~/my-project"),
    "/tmp",
]


def _path_is_blocked(path: str) -> Optional[str]:
    for pat in BLOCKED_PATH_PATTERNS:
        if re.search(pat, path, re.IGNORECASE):
            return f"caminho casa com padrao sensivel: {pat}"
    return None


# ---------- Regras de comando shell ----------

RED_COMMAND_TOKENS = {
    # network / scraping
    "curl": "baixa dado de URL externa",
    "wget": "baixa arquivo de URL externa",
    "playwright": "automacao de navegador (scraping)",
    "selenium": "automacao de navegador (scraping)",
    # package install
    "pip": "instalacao de pacote Python",
    "pip3": "instalacao de pacote Python",
    "brew": "instalacao de pacote macOS",
    "npm": "instalacao de pacote Node",
    # system modification
    "launchctl": "modificacao de servicos do sistema",
    "defaults": "modificacao de preferencias do sistema",
    "sudo": "execucao com privilegios elevados",
    "chmod": "alteracao de permissao de arquivo",
    "chown": "alteracao de dono de arquivo",
    # deletion
    "rm": "remocao de arquivo (irreversivel)",
    "rmdir": "remocao de diretorio",
    "trash": "envio ao lixo",
    # messaging / external
    "osascript": "AppleScript (pode controlar apps externos)",
    "open": "abrir URL ou app",  # sera reclassificado se for `open -a App` (verde)
}

GREEN_COMMAND_TOKENS = {
    "ls", "cat", "head", "tail", "grep", "find", "ps", "df", "du",
    "which", "whoami", "pwd", "echo", "date", "uname", "uptime",
    "file", "stat", "wc", "sort", "uniq", "awk", "sed",
    "screencapture", "say",
}

YELLOW_COMMAND_TOKENS = {
    "touch": "cria arquivo vazio",
    "mkdir": "cria diretorio",
    "mv": "move arquivo dentro do filesystem do usuario",
    "cp": "copia arquivo",
    "ln": "cria symlink",
}


def classify_shell(command: str) -> Verdict:
    """Classifica um comando shell."""
    cmd = command.strip()
    if not cmd:
        return Verdict(RiskLevel.GREEN, "comando vazio", "shell", cmd)

    cfg = get_config()

    for pat in cfg.shell_deny_patterns:
        try:
            if re.search(pat, cmd, re.IGNORECASE):
                return Verdict(RiskLevel.BLOCK, f"bloqueado pela policy: {pat}", "shell", cmd[:120])
        except re.error:
            continue

    for pat in cfg.shell_review_patterns:
        try:
            if re.search(pat, cmd, re.IGNORECASE):
                return Verdict(RiskLevel.RED, f"revisao obrigatoria pela policy: {pat}", "shell", cmd[:120])
        except re.error:
            continue

    # Extrai o binario principal
    try:
        tokens = shlex.split(cmd)
    except ValueError:
        return Verdict(RiskLevel.RED, "comando mal formatado — revisar manual",
                       "shell", cmd[:120])

    if not tokens:
        return Verdict(RiskLevel.GREEN, "comando vazio", "shell", cmd)

    head = tokens[0]
    command_prefix = head if len(tokens) == 1 else f"{tokens[0]} {tokens[1]}"

    for allowed in cfg.shell_allow_commands:
        allowed_norm = allowed.strip()
        if not allowed_norm:
            continue
        if cmd == allowed_norm or cmd.startswith(allowed_norm + " "):
            return Verdict(RiskLevel.GREEN, "comando permitido pela policy", "shell", cmd)
        if command_prefix == allowed_norm:
            return Verdict(RiskLevel.GREEN, "comando permitido pela policy", "shell", cmd)

    # Excecao: `open -a AppName` (sem URL) e verde
    if head == "open":
        has_url = any(t.startswith(("http://", "https://", "ftp://")) for t in tokens[1:])
        if not has_url and "-a" in tokens[1:2]:
            return Verdict(RiskLevel.GREEN, "abrir app local", "shell", cmd)
        if has_url:
            return Verdict(RiskLevel.RED, "abrir URL externa", "shell", cmd)

    # Tokens vermelhos tem prioridade
    for token, reason in RED_COMMAND_TOKENS.items():
        if head == token or f" {token} " in f" {cmd} ":
            if token in ("rm", "rmdir") and any(
                blocked in cmd for blocked in [" -rf /", " / ", " ~/Library", " ~/Jarvis ", " ~/Jarvis/venv"]
            ):
                return Verdict(RiskLevel.BLOCK,
                               f"remocao destrutiva bloqueada: {reason}",
                               "shell", cmd)
            return Verdict(RiskLevel.RED, reason, "shell", cmd)

    # Tokens amarelos
    for token, reason in YELLOW_COMMAND_TOKENS.items():
        if head == token:
            return Verdict(RiskLevel.YELLOW, reason, "shell", cmd)

    # Tokens verdes
    if head in GREEN_COMMAND_TOKENS:
        return Verdict(RiskLevel.GREEN, "operacao somente-leitura", "shell", cmd)

    # Python/Node: depende do script
    if head in ("python", "python3", "node"):
        return Verdict(RiskLevel.RED,
                       "execucao de script — verificar conteudo antes",
                       "shell", cmd)

    # Default: desconhecido = vermelho
    return Verdict(RiskLevel.RED, f"comando desconhecido: {head}", "shell", cmd)


# ---------- URLs ----------

def classify_url(url: str) -> Verdict:
    """Classifica uma URL usando o domain_whitelist."""
    try:
        parsed = urlparse(url)
    except Exception:
        return Verdict(RiskLevel.RED, "URL invalida", "url", url)

    host = (parsed.hostname or "").lower()

    if host in ("localhost", "127.0.0.1", "::1"):
        return Verdict(RiskLevel.GREEN, "localhost", "url", url)

    status = domain_whitelist.lookup(host)

    if status == "blocked":
        return Verdict(RiskLevel.BLOCK,
                       f"{host} esta na lista de dominios bloqueados (ToS anti-scraping ou sensivel)",
                       "url", url)
    if status == "restricted":
        return Verdict(RiskLevel.RED,
                       f"{host} e dominio restrito (tax sale / legal) — confirmar antes",
                       "url", url)
    if status == "safe":
        return Verdict(RiskLevel.YELLOW,
                       f"{host} esta na whitelist segura",
                       "url", url)

    # Desconhecido = vermelho por padrao
    return Verdict(RiskLevel.RED,
                   f"{host} nao esta na whitelist — confirmar antes de acessar",
                   "url", url)


# ---------- Escrita de arquivo ----------

def classify_file_write(path: str) -> Verdict:
    """Classifica uma escrita de arquivo."""
    abs_path = os.path.abspath(os.path.expanduser(path))

    blocked = _path_is_blocked(abs_path)
    if blocked:
        return Verdict(RiskLevel.BLOCK, blocked, "file_write", abs_path)

    for ok in USER_HOME_READ_OK:
        if abs_path.startswith(ok):
            return Verdict(RiskLevel.YELLOW,
                           f"escrita em pasta do usuario: {ok}",
                           "file_write", abs_path)

    return Verdict(RiskLevel.RED,
                   f"escrita fora das pastas conhecidas: {abs_path}",
                   "file_write", abs_path)


# ---------- Entrada unificada ----------

def classify(action: str, *, kind: str = "shell") -> Verdict:
    """
    Classifica uma acao. `kind` pode ser 'shell', 'url', 'file_write'.
    """
    if kind == "shell":
        return classify_shell(action)
    if kind == "url":
        return classify_url(action)
    if kind == "file_write":
        return classify_file_write(action)
    return Verdict(RiskLevel.RED, f"kind desconhecido: {kind}", "unknown", action[:120])


# ---------- CLI de teste ----------

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("uso: python command_guard.py '<comando>' [kind=shell|url|file_write]")
        sys.exit(1)
    action = sys.argv[1]
    kind = sys.argv[2] if len(sys.argv) > 2 else "shell"
    v = classify(action, kind=kind)
    print(v)
