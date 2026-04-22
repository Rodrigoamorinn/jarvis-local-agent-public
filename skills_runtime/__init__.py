"""
Jarvis Skills Runtime
---------------------
Executa skills declarativas em TOML com confirmacao explicita
para acoes sensiveis (login, envio de formularios, shell, etc.)
"""

from .runner import SkillRunner, listar_skills, carregar_skill  # noqa: F401
from .types import SkillResult, ConfirmResult  # noqa: F401

__all__ = [
    "SkillRunner",
    "listar_skills",
    "carregar_skill",
    "SkillResult",
    "ConfirmResult",
]
