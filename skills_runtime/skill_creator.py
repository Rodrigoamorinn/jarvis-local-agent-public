"""
skill_creator - meta-skill. Cria uma skill a partir de comando de voz.

Fluxo (chamado pela action 'skill.create' no TOML do gatilho):

  1. Jarvis identifica o verbo ("aprenda isso", "anota isso", etc).
  2. Entra em modo interativo (via GUI/voz):
       - "O que eu devo aprender? Me diga o comando e a resposta."
  3. Usuario responde em 1 frase OU em 2 etapas:
       "quando eu disser 'bom dia jarvis', responda: eai boss, bom dia..."
  4. Parser extrai:
       - triggers (frases que disparam)
       - response template (o que falar)
       - nome da skill (slug derivado)
  5. Gera o TOML.
  6. Valida contra limites (security_config.meta_skill).
  7. Pede CONFIRMACAO DUPLA (GUI + voz) - meta skills sao destructive.
  8. Salva em ~/Jarvis/skills/learned/learned_<slug>.toml
  9. Da reload no registry.
 10. Fala: "Skill 'X' criada. Gatilho: Y. Quer testar agora?"

IMPORTANTE: esse modulo NAO depende de LLM pra parsear. E regex-first +
heuristicas. Pra parsing mais inteligente (oracoes complexas), roteia
pro LLM OPCIONALMENTE via callback llm_parse. Default = regex.
"""
from __future__ import annotations
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse


# importacao tardia pra evitar ciclo (security importa runner-ish stuff)
def _cfg():
    from security.config import get
    return get()


# ============================================================
# Parser de comando natural -> estrutura
# ============================================================

# padroes que extraem "quando eu disser X, responda Y"
# aceita variacoes em portugues do Brasil falado
_PADROES_TRIGGER_RESPONSE = [
    # "quando eu disser/falar X, (voce) responde/fala/diz Y"
    re.compile(
        r"(?:quando|se)\s+eu\s+(?:disser|falar|dizer)\s+[\"']?(?P<trig>.+?)[\"']?"
        r"\s*[,.:]?\s*(?:voce\s+)?(?:responde|responda|fala|diz|diga)\s*[\"']?(?P<resp>.+)",
        re.IGNORECASE | re.DOTALL,
    ),
    # "se eu disser X, (a resposta e) Y"
    re.compile(
        r"se\s+eu\s+(?:disser|falar)\s+[\"']?(?P<trig>.+?)[\"']?"
        r"\s*[,.]?\s*(?:a\s+resposta\s+e|a\s+resposta)\s*[\"']?(?P<resp>.+)",
        re.IGNORECASE | re.DOTALL,
    ),
    # "aprende que quando eu falar X, voce faz Y" (variante)
    re.compile(
        r"aprende?(?:\s+que)?\s+(?:quando|se)\s+eu\s+(?:disser|falar)\s+[\"']?(?P<trig>.+?)[\"']?"
        r"\s*[,.]?\s*(?:voce\s+)?(?:responde|fala|diz)\s*[\"']?(?P<resp>.+)",
        re.IGNORECASE | re.DOTALL,
    ),
]

_PADROES_TRIGGER_BROWSER = [
    re.compile(
        r"(?:quando|se)\s+eu\s+(?:disser|falar|dizer)\s+[\"']?(?P<trig>.+?)[\"']?"
        r"\s*[,.:]?\s*(?:voce\s+)?(?:abra|abre|abrir)\s+(?:o\s+)?(?:safari|navegador|browser)"
        r"(?:\s+(?:com|em))?\s*(?P<dest>.+)",
        re.IGNORECASE | re.DOTALL,
    ),
]

# verbos que disparam o modo de criacao (os gatilhos da propria meta-skill)
GATILHOS_META = [
    "aprenda isso",
    "aprende isso",
    "anota isso",
    "anote isso",
    "salva nos seus skills",
    "salva isso nos seus skills",
    "cria uma skill",
    "crie uma skill",
    "cria um skill",
    "memoriza isso",
]


@dataclass
class SkillDraft:
    name: str
    description: str
    triggers: List[str] = field(default_factory=list)
    response_template: str = ""
    action_type: str = "response.speak"
    browser_urls: List[str] = field(default_factory=list)
    workspace_mode: str = ""
    raw_command: str = ""                 # o que o user falou
    warnings: List[str] = field(default_factory=list)


def _slugify(texto: str, max_len: int = 40) -> str:
    t = unicodedata.normalize("NFKD", texto)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-zA-Z0-9]+", "_", t.lower()).strip("_")
    return t[:max_len] or "skill_sem_nome"


def _limpa(s: str) -> str:
    s = (s or "").strip()
    # tira pontuacao e aspas sobrantes nas pontas (incluindo ':' apos 'responda:')
    for ch in ['"', "'", "\u201c", "\u201d", ":", ",", ".", ";", "-"]:
        s = s.strip(ch).strip()
    # remove filler words no comeco
    s = re.sub(r"^(entao|ai|por\s+favor|tipo)[\s,]+", "", s, flags=re.I)
    return s.strip()


def _expandir_variacoes_trigger(frase: str) -> List[str]:
    """
    Expande a frase em variacoes comuns de fala.
    'bom dia jarvis' -> ['bom dia jarvis', 'eai jarvis bom dia', ...]
    """
    base = _limpa(frase).lower()
    variacoes = {base}
    # se comeca com 'jarvis' ou termina com 'jarvis', gera variante inversa
    if "jarvis" in base:
        if base.startswith("jarvis "):
            variacoes.add(base[7:] + " jarvis")
        elif base.endswith(" jarvis"):
            variacoes.add("jarvis " + base[:-7])
    # adiciona saudacoes comuns na frente
    for prefix in ("eai ", "e ai ", ""):
        variacoes.add(prefix + base)
    return [v.strip() for v in sorted(variacoes) if v.strip()]


def _normalizar_url(url: str) -> str:
    bruto = _limpa(url).strip().strip(".,;)")
    if not bruto:
        return ""
    if not re.match(r"^[a-z]+://", bruto, flags=re.I):
        bruto = "https://" + bruto.lstrip("/")
    parsed = urlparse(bruto)
    host = (parsed.netloc or "").lower().strip()
    if not host:
        return ""
    path = parsed.path or ""
    if parsed.query:
        path += "?" + parsed.query
    if parsed.fragment:
        path += "#" + parsed.fragment
    return f"{parsed.scheme.lower()}://{host}{path}"


def _extrair_urls(texto: str) -> List[str]:
    matches = re.findall(
        r"(https?://[^\s,;]+|www\.[^\s,;]+|[a-z0-9.-]+\.[a-z]{2,}(?:/[^\s,;]*)?)",
        texto or "",
        flags=re.IGNORECASE,
    )
    urls: List[str] = []
    vistos: set[str] = set()
    for item in matches:
        normalizada = _normalizar_url(item)
        if not normalizada or normalizada in vistos:
            continue
        vistos.add(normalizada)
        urls.append(normalizada)
    return urls


def parsear(comando: str,
            nome_explicito: Optional[str] = None,
            llm_parse: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None
            ) -> SkillDraft:
    """
    Transforma o comando bruto em um SkillDraft.
    Se regex falhar e llm_parse for fornecido, tenta LLM fallback.
    """
    comando = comando or ""

    # tira os gatilhos da meta-skill se estiverem no comeco
    cmd_limpo = comando.strip()
    for g in GATILHOS_META:
        if cmd_limpo.lower().startswith(g):
            cmd_limpo = cmd_limpo[len(g):].strip(" :,-")
            break

    draft = SkillDraft(name="", description="", raw_command=comando)

    # tenta cada padrao regex
    trig, resp = None, None
    browser_urls: List[str] = []
    for pat in _PADROES_TRIGGER_BROWSER:
        m = pat.search(cmd_limpo)
        if not m:
            continue
        trig = _limpa(m.group("trig"))
        browser_urls = _extrair_urls(m.group("dest"))
        if browser_urls:
            break
        trig = trig or None

    if browser_urls:
        nome = _slugify(nome_explicito or trig or "skill_browser")
        draft.name = nome
        draft.description = (
            f"Abre Safari com {len(browser_urls)} site(s) quando ouve "
            f"'{(trig or '')[:40]}'"
        )
        draft.triggers = _expandir_variacoes_trigger(trig) if trig else []
        draft.response_template = "Abrindo o Safari com os sites combinados."
        draft.action_type = "browser.open"
        draft.browser_urls = browser_urls
        draft.workspace_mode = "execute"
        mx = _cfg().meta_max_triggers
        if len(draft.triggers) > mx:
            draft.triggers = draft.triggers[:mx]
            draft.warnings.append(f"triggers truncados em {mx}")
        return draft

    for pat in _PADROES_TRIGGER_RESPONSE:
        m = pat.search(cmd_limpo)
        if m:
            trig = _limpa(m.group("trig"))
            resp = _limpa(m.group("resp"))
            break

    # fallback: LLM parse (opcional)
    if (not trig or not resp) and llm_parse is not None:
        try:
            res = llm_parse(cmd_limpo)
            if res:
                trig = trig or _limpa(str(res.get("trigger", "")))
                resp = resp or _limpa(str(res.get("response", "")))
        except Exception as e:
            draft.warnings.append(f"llm_parse falhou: {e}")

    if not trig:
        draft.warnings.append(
            "nao achei trigger. Formato esperado: "
            "'quando eu disser X, responda Y'."
        )
    if not resp:
        draft.warnings.append("nao achei resposta (response_template).")

    triggers = _expandir_variacoes_trigger(trig) if trig else []
    # respeita limite
    mx = _cfg().meta_max_triggers
    if len(triggers) > mx:
        triggers = triggers[:mx]
        draft.warnings.append(f"triggers truncados em {mx}")

    nome = _slugify(nome_explicito or (trig or "skill_aprendida"))
    draft.name = nome
    draft.description = (f"Responde '{(resp or '')[:40]}...' "
                         f"quando ouve '{(trig or '')[:40]}'")
    draft.triggers = triggers
    draft.response_template = resp or ""
    draft.workspace_mode = "research"
    return draft


# ============================================================
# Serializador TOML (manual - biblioteca python tomllib e read-only)
# ============================================================

def _toml_escape(s: str) -> str:
    """Escape p/ string basica TOML (multi-line aceita mais chars)."""
    return (s.replace("\\", "\\\\")
             .replace('"', '\\"')
             .replace("\n", "\\n"))


def to_toml(draft: SkillDraft, learned_prefix: str = "learned_") -> str:
    nome = f"{learned_prefix}{draft.name}" if not draft.name.startswith(learned_prefix) else draft.name
    triggers_fmt = ",\n    ".join(f'"{_toml_escape(t)}"' for t in draft.triggers)
    workspace_mode_line = ""
    if draft.workspace_mode:
        workspace_mode_line = f'workspace_mode   = "{_toml_escape(draft.workspace_mode)}"\n'

    if draft.action_type == "browser.open":
        open_steps = []
        for url in draft.browser_urls:
            open_steps.append(
                "\n".join([
                    "[[step]]",
                    'action = "browser.open"',
                    f'url    = "{_toml_escape(url)}"',
                ])
            )
        open_steps_fmt = "\n\n".join(open_steps)
        return f"""# ============================================================
#  SKILL APRENDIDA (learned_*) - gerada via meta-skill skill_creator
#  Gerada em: {time.strftime('%Y-%m-%d %H:%M:%S')}
#  Comando original: {draft.raw_command[:200]}
# ============================================================

[skill]
name             = "{nome}"
description      = "{_toml_escape(draft.description)}"
version          = "1.0.0"
auto_confirm     = false
{workspace_mode_line}requires_confirm = ["browser.open"]

[skill.triggers]
match_type = "phrase"
phrases = [
    {triggers_fmt}
]

[[step]]
action = "log"
msg    = "Skill aprendida '{nome}' disparada."

{open_steps_fmt}

[[step]]
action   = "response.speak"
template = \"\"\"{draft.response_template.replace('"""', '\\"\\"\\"')}\"\"\"
"""

    # template como multi-line pra manter legibilidade
    template_escaped = draft.response_template.replace('"""', '\\"\\"\\"')

    return f"""# ============================================================
#  SKILL APRENDIDA (learned_*) - gerada via meta-skill skill_creator
#  Gerada em: {time.strftime('%Y-%m-%d %H:%M:%S')}
#  Comando original: {draft.raw_command[:200]}
# ============================================================

[skill]
name             = "{nome}"
description      = "{_toml_escape(draft.description)}"
version          = "1.0.0"
auto_confirm     = true
{workspace_mode_line}requires_confirm = []

[skill.triggers]
match_type = "phrase"
phrases = [
    {triggers_fmt}
]

[[step]]
action = "log"
msg    = "Skill aprendida '{nome}' disparada."

[[step]]
action   = "response.speak"
template = \"\"\"{template_escaped}\"\"\"
"""


# ============================================================
# Salvamento seguro + validacao
# ============================================================

@dataclass
class ResultadoSave:
    ok: bool
    path: Optional[Path] = None
    erro: Optional[str] = None
    aviso: List[str] = field(default_factory=list)


def validar(draft: SkillDraft) -> List[str]:
    """Retorna lista de erros. Vazio = OK."""
    errs = []
    cfg = _cfg()
    allowed_actions = {"response.speak", "browser.open"}
    if not draft.triggers:
        errs.append("sem triggers")
    if draft.action_type not in allowed_actions:
        errs.append(f"tipo de skill nao permitido: {draft.action_type}")
    if not draft.response_template and draft.action_type == "response.speak":
        errs.append("response.speak sem template")
    if draft.action_type == "browser.open":
        if not draft.browser_urls:
            errs.append("browser.open sem URLs")
        elif len(draft.browser_urls) > 5:
            errs.append("browser.open com URLs demais (max 5)")
    if len(draft.triggers) > cfg.meta_max_triggers:
        errs.append(f"muitos triggers ({len(draft.triggers)} > {cfg.meta_max_triggers})")
    # tamanho aproximado do TOML final
    size = len(to_toml(draft).encode("utf-8"))
    if size > cfg.meta_max_size_kb * 1024:
        errs.append(f"skill grande demais ({size}b)")
    # nao permite triggers triviais (pega qualquer frase)
    for t in draft.triggers:
        if len(t) < 4:
            errs.append(f"trigger curto demais: {t!r}")
    if draft.action_type == "browser.open":
        from security.domain_whitelist import lookup
        for url in draft.browser_urls:
            host = (urlparse(url).hostname or "").lower().strip()
            if not host:
                errs.append(f"url invalida: {url}")
                continue
            status = lookup(host)
            if status == "blocked":
                errs.append(f"dominio bloqueado: {host}")
            elif status == "unknown":
                errs.append(f"dominio fora da policy: {host}")
    errs.extend(_existing_conflicts(draft))
    return errs


def _existing_conflicts(draft: SkillDraft) -> List[str]:
    base = Path.home() / "Jarvis" / "skills"
    if not base.exists():
        return []
    nome_novo = f"{_cfg().meta_learned_prefix}{draft.name}".lower()
    trigger_set = {t.strip().lower() for t in draft.triggers if t.strip()}
    conflitos: List[str] = []

    try:
        import tomllib  # type: ignore
    except Exception:
        tomllib = None  # type: ignore

    if tomllib is None:
        return []

    for path in sorted(base.rglob("*.toml")):
        rel_parts = path.relative_to(base).parts[:-1]
        if any(part.startswith("_") for part in rel_parts):
            continue
        try:
            with path.open("rb") as fh:
                data = tomllib.load(fh)
        except Exception:
            continue
        meta = data.get("skill", {}) or {}
        existing_name = str(meta.get("name", path.stem)).strip().lower()
        if existing_name == nome_novo:
            conflitos.append(f"ja existe skill com esse nome: {existing_name}")
        trig_data = data.get("skill.triggers", {}) or data.get("triggers", {})
        if not trig_data:
            trig_data = (data.get("skill", {}) or {}).get("triggers", {}) or {}
        existing_triggers = {
            str(t).strip().lower()
            for t in (trig_data.get("phrases", []) or [])
            if str(t).strip()
        }
        overlap = sorted(trigger_set & existing_triggers)
        if overlap:
            conflitos.append(f"gatilho ja usado por outra skill: {overlap[0]}")
    return conflitos


def salvar(draft: SkillDraft,
           output_dir: Optional[Path] = None,
           overwrite: bool = False) -> ResultadoSave:
    cfg = _cfg()
    base = Path(output_dir) if output_dir else Path.home() / cfg.meta_output_dir
    base.mkdir(parents=True, exist_ok=True)

    errs = validar(draft)
    if errs:
        return ResultadoSave(ok=False, erro="; ".join(errs))

    nome_arq = f"{cfg.meta_learned_prefix}{draft.name}.toml"
    path = base / nome_arq

    if path.exists() and not overwrite:
        return ResultadoSave(ok=False, erro=f"ja existe: {path}",
                             aviso=["use overwrite=True pra substituir"])

    toml = to_toml(draft, learned_prefix=cfg.meta_learned_prefix)
    path.write_text(toml, encoding="utf-8")
    return ResultadoSave(ok=True, path=path, aviso=draft.warnings)


# ============================================================
# Orquestrador - o que a action 'skill.create' chama
# ============================================================

def criar_skill_interativo(
        comando_usuario: str,
        ask_gui: Optional[Callable[[str, str, str], bool]] = None,
        tts_say: Optional[Callable[[str], None]] = None,
        stt_listen: Optional[Callable[[float], str]] = None,
        llm_parse: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
        log_fn: Optional[Callable[[str, str], None]] = None,
) -> ResultadoSave:
    """
    Orquestra a criacao ponta-a-ponta. Chamado pelo runner quando
    uma skill com action 'skill.create' e disparada.

    comando_usuario: o texto completo que o user falou DEPOIS do
                     gatilho meta ('aprenda isso, ...').

    Retorna ResultadoSave com path do .toml criado.
    """
    log = log_fn or (lambda r, m: None)
    log("sistema", f"skill_creator: parseando '{comando_usuario[:80]}...'")

    draft = parsear(comando_usuario, llm_parse=llm_parse)

    # se faltar campo, tenta perguntar
    if not draft.triggers and tts_say and stt_listen:
        try:
            tts_say("Qual frase eu devo aprender a reconhecer?")
            t = stt_listen(10.0)
            if t:
                draft = parsear(
                    f'quando eu disser "{t}", responda: {draft.response_template or "..."}',
                    llm_parse=llm_parse,
                )
        except Exception as e:
            log("erro", f"falha pedindo trigger: {e}")

    if not draft.response_template and tts_say and stt_listen:
        try:
            tts_say("Qual resposta eu devo dar?")
            r = stt_listen(15.0)
            draft.response_template = _limpa(r)
        except Exception as e:
            log("erro", f"falha pedindo resposta: {e}")

    # validacao final
    errs = validar(draft)
    if errs:
        msg = "Nao consegui criar a skill: " + "; ".join(errs)
        log("erro", msg)
        if tts_say:
            try: tts_say("Nao consegui criar a skill. Tente de novo.")
            except Exception: pass
        return ResultadoSave(ok=False, erro=msg)

    # preview pro usuario
    preview = (
        f"Skill: {draft.name}\n"
        f"Gatilhos: {', '.join(draft.triggers[:3])}\n"
        f"Resposta: {draft.response_template[:120]}..."
    )
    log("sistema", preview)

    # confirmacao dupla (GUI + voz) - sempre pra meta-skill
    from security import double_confirm
    ok = double_confirm.pedir(
        titulo="Criar skill aprendida",
        detalhe=preview,
        motivo="meta-skill gera codigo novo no disco",
        actor="skill_creator",
        force_verbal=_cfg().meta_require_double_confirm,
    )
    if not ok:
        log("sistema", "skill_creator: usuario nao confirmou")
        return ResultadoSave(ok=False, erro="usuario nao confirmou")

    # salva
    res = salvar(draft)
    if res.ok and tts_say:
        try:
            tts_say(f"Skill {draft.name} criada. Pode me testar.")
        except Exception:
            pass
    if not res.ok and tts_say:
        try: tts_say(f"Falha ao salvar: {res.erro}")
        except Exception: pass

    log("sistema", f"skill_creator resultado: {res}")
    return res
