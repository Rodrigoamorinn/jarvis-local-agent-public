"""
Loader do security_config.toml. Cacheado em memoria, recarregavel.

Uso:
    from security.config import CFG
    print(CFG.shell_deny_patterns)

    # apos editar o TOML:
    from security.config import reload
    reload()
"""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

try:
    import tomllib  # 3.11+
    def _load(p: Path) -> Dict[str, Any]:
        with open(p, "rb") as f:
            return tomllib.load(f)
except ImportError:
    import tomli as tomllib  # type: ignore
    def _load(p: Path) -> Dict[str, Any]:
        with open(p, "rb") as f:
            return tomllib.load(f)


CONFIG_PATH = Path(__file__).parent / "security_config.toml"


@dataclass
class SecurityConfig:
    mode: str = "strict"
    verbal_confirm_ttl_seconds: int = 8
    require_verbal_for_destructive: bool = True
    audit_log_path: str = "~/Jarvis/logs/security_audit.log"

    shell_deny_patterns: List[str] = field(default_factory=list)
    shell_review_patterns: List[str] = field(default_factory=list)
    shell_allow_commands: List[str] = field(default_factory=list)

    domains_allow: List[str] = field(default_factory=list)
    domains_deny: List[str] = field(default_factory=list)

    action_categories: Dict[str, str] = field(default_factory=dict)

    meta_output_dir: str = "Jarvis/skills/learned"
    meta_require_double_confirm: bool = True
    meta_learned_prefix: str = "learned_"
    meta_max_triggers: int = 10
    meta_max_steps: int = 15
    meta_max_size_kb: int = 8
    default_mode: str = "observe"

    @property
    def audit_log(self) -> Path:
        return Path(os.path.expanduser(self.audit_log_path))


def _parse(data: Dict[str, Any]) -> SecurityConfig:
    p = data.get("policy", {})
    sh = data.get("shell", {})
    dm = data.get("domains", {})
    ac = data.get("actions", {}).get("categories", {})
    ms = data.get("meta_skill", {})
    md = data.get("modes", {})

    return SecurityConfig(
        mode=p.get("mode", "strict"),
        verbal_confirm_ttl_seconds=int(p.get("verbal_confirm_ttl_seconds", 8)),
        require_verbal_for_destructive=bool(p.get("require_verbal_for_destructive", True)),
        audit_log_path=p.get("audit_log_path", "~/Jarvis/logs/security_audit.log"),

        shell_deny_patterns=list(sh.get("deny_patterns", [])),
        shell_review_patterns=list(sh.get("review_patterns", [])),
        shell_allow_commands=list(sh.get("allow_commands", [])),

        domains_allow=list(dm.get("allow_list", [])),
        domains_deny=list(dm.get("deny_list", [])),

        action_categories=dict(ac),

        meta_output_dir=ms.get("output_dir", "Jarvis/skills/learned"),
        meta_require_double_confirm=bool(ms.get("require_double_confirm", True)),
        meta_learned_prefix=ms.get("learned_prefix", "learned_"),
        meta_max_triggers=int(ms.get("max_triggers_per_skill", 10)),
        meta_max_steps=int(ms.get("max_action_steps", 15)),
        meta_max_size_kb=int(ms.get("max_skill_size_kb", 8)),
        default_mode=md.get("default_mode", "observe"),
    )


_CFG: SecurityConfig | None = None


def reload() -> SecurityConfig:
    global _CFG
    if not CONFIG_PATH.exists():
        # fallback seguro: mode strict, tudo vazio = quase tudo cai em review
        _CFG = SecurityConfig()
        return _CFG
    _CFG = _parse(_load(CONFIG_PATH))
    return _CFG


def get() -> SecurityConfig:
    if _CFG is None:
        return reload()
    return _CFG


# conveniencia: acesso direto
CFG = get()
