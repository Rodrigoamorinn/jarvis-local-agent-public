"""
Runtime de skills declarativas do Jarvis.

Objetivos:
- compatibilidade com a GUI atual
- suporte as skills TOML existentes
- integracao com camada de seguranca
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

try:
    import tomllib  # 3.11+
except ImportError:
    import tomli as tomllib  # type: ignore

JARVIS_ROOT = Path.home() / "Jarvis"
if str(JARVIS_ROOT) not in sys.path:
    sys.path.insert(0, str(JARVIS_ROOT))

from security import RiskLevel, classify, log_event, queue_approval, resolve_approval  # noqa: E402
from security.double_confirm import ConfirmationRequest, require_confirmation  # noqa: E402

from .browser_driver import BrowserDriver  # noqa: E402
from .keychain import get_segredo  # noqa: E402
from .response_speak import render_e_falar  # noqa: E402
from .skill_creator import criar_skill_interativo  # noqa: E402
from .types import SkillResult, StepLog  # noqa: E402


SKILLS_DIR_DEFAULT = JARVIS_ROOT / "skills"
DEFAULT_SENSITIVE_ACTIONS = {"browser.click", "shell", "submit", "skill.create"}


@dataclass
class ExecutionResult:
    ok: bool
    exit_code: Optional[int]
    stdout: str
    stderr: str
    level: str
    reason: str
    confirmed: Optional[bool]
    duration_ms: int


class _SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _interpolar(value: Any, ctx: Dict[str, Any]) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        return str(value)
    return value.format_map(_SafeFormatDict(ctx))


def _load_toml(path: Path) -> Dict[str, Any]:
    with path.open("rb") as f:
        return tomllib.load(f)


def _skill_paths(base: Path) -> List[Path]:
    out: List[Path] = []
    if not base.exists():
        return out
    for p in sorted(base.rglob("*.toml")):
        rel_parts = p.relative_to(base).parts[:-1]
        if any(part.startswith("_") for part in rel_parts):
            continue
        out.append(p)
    return out


def listar_skills(skills_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    base = Path(skills_dir or SKILLS_DIR_DEFAULT)
    out: List[Dict[str, Any]] = []
    for p in _skill_paths(base):
        try:
            data = _load_toml(p)
            meta = data.get("skill", {})
            triggers = meta.get("triggers", {})
            out.append({
                "name": meta.get("name", p.stem),
                "description": meta.get("description", ""),
                "path": str(p),
                "version": meta.get("version", ""),
                "triggers": triggers.get("phrases", []),
                "match_type": triggers.get("match_type", "phrase"),
            })
        except Exception as e:
            out.append({
                "name": p.stem,
                "description": f"[ERRO: {e}]",
                "path": str(p),
                "version": "",
                "triggers": [],
                "match_type": "phrase",
            })
    return out


def carregar_skill(nome_ou_path: str, skills_dir: Optional[Path] = None) -> Dict[str, Any]:
    base = Path(skills_dir or SKILLS_DIR_DEFAULT)
    p = Path(nome_ou_path).expanduser()
    if p.is_file():
        data = _load_toml(p)
        data["_path"] = str(p)
        return data

    candidatos = [base / f"{nome_ou_path}.toml", base / "learned" / f"{nome_ou_path}.toml"]
    for cand in candidatos:
        if cand.exists():
            data = _load_toml(cand)
            data["_path"] = str(cand)
            return data

    for item in _skill_paths(base):
        try:
            data = _load_toml(item)
        except Exception:
            continue
        if data.get("skill", {}).get("name") == nome_ou_path:
            data["_path"] = str(item)
            return data

    raise FileNotFoundError(nome_ou_path)


def safe_execute(
    command: str,
    *,
    intent: str,
    declared: str,
    kind: str = "shell",
    timeout: int = 60,
    env: Optional[Dict[str, str]] = None,
) -> ExecutionResult:
    start = time.time()
    verdict = classify(command, kind=kind)
    level = verdict.level

    if level == RiskLevel.BLOCK:
        log_event(
            intent=intent,
            declared=declared,
            category=verdict.category,
            command=verdict.command_preview,
            level=level.value,
            confirmed=None,
            executed=False,
            error=f"bloqueado: {verdict.reason}",
            duration_ms=int((time.time() - start) * 1000),
        )
        return ExecutionResult(False, None, "", f"[BLOQUEADO] {verdict.reason}", level.value, verdict.reason, None, int((time.time() - start) * 1000))

    confirmed: Optional[bool] = None
    approval_id: Optional[str] = None
    if level == RiskLevel.RED:
        approval_id = queue_approval(
            actor=intent,
            title=declared,
            detail=verdict.command_preview,
            reason=verdict.reason,
            kind=kind,
        )
        req = ConfirmationRequest(
            action_summary=declared,
            command_preview=verdict.command_preview,
            risk_reason=verdict.reason,
        )
        confirmed = require_confirmation(req)
        if not confirmed:
            if approval_id:
                resolve_approval(approval_id, "rejected")
            log_event(
                intent=intent,
                declared=declared,
                category=verdict.category,
                command=verdict.command_preview,
                level=level.value,
                confirmed=False,
                executed=False,
                duration_ms=int((time.time() - start) * 1000),
            )
            return ExecutionResult(False, None, "", "[CANCELADO PELO USUARIO]", level.value, verdict.reason, False, int((time.time() - start) * 1000))
        if approval_id:
            resolve_approval(approval_id, "approved")

    if kind != "shell":
        log_event(
            intent=intent,
            declared=declared,
            category=verdict.category,
            command=verdict.command_preview,
            level=level.value,
            confirmed=confirmed,
            executed=False,
            duration_ms=int((time.time() - start) * 1000),
        )
        return ExecutionResult(True, None, f"[{kind}] aprovado", "", level.value, verdict.reason, confirmed, int((time.time() - start) * 1000))

    exec_env = os.environ.copy()
    if env:
        exec_env.update(env)

    try:
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=exec_env,
        )
        duration_ms = int((time.time() - start) * 1000)
        log_event(
            intent=intent,
            declared=declared,
            category=verdict.category,
            command=verdict.command_preview,
            level=level.value,
            confirmed=confirmed,
            executed=True,
            exit_code=proc.returncode,
            error=proc.stderr[:500] if proc.returncode != 0 else None,
            duration_ms=duration_ms,
        )
        return ExecutionResult(proc.returncode == 0, proc.returncode, proc.stdout, proc.stderr, level.value, verdict.reason, confirmed, duration_ms)
    except subprocess.TimeoutExpired:
        duration_ms = int((time.time() - start) * 1000)
        log_event(
            intent=intent,
            declared=declared,
            category=verdict.category,
            command=verdict.command_preview,
            level=level.value,
            confirmed=confirmed,
            executed=True,
            exit_code=-1,
            error="timeout",
            duration_ms=duration_ms,
        )
        return ExecutionResult(False, -1, "", f"[TIMEOUT apos {timeout}s]", level.value, verdict.reason, confirmed, duration_ms)
    except Exception as e:
        duration_ms = int((time.time() - start) * 1000)
        log_event(
            intent=intent,
            declared=declared,
            category=verdict.category,
            command=verdict.command_preview,
            level=level.value,
            confirmed=confirmed,
            executed=True,
            error=str(e),
            duration_ms=duration_ms,
        )
        return ExecutionResult(False, None, "", f"[ERRO] {e}", level.value, verdict.reason, confirmed, duration_ms)


class SkillRunner:
    def __init__(
        self,
        confirm_gate,
        log_fn: Optional[Callable[[str, str], None]] = None,
        headless: bool = False,
        tts_say: Optional[Callable[[str], None]] = None,
        stt_listen: Optional[Callable[[float], str]] = None,
        event_fn: Optional[Callable[[str, str, Optional[str]], None]] = None,
    ):
        self.confirm = confirm_gate
        self.log = log_fn or (lambda role, msg: None)
        self.headless = headless
        self.browser: Optional[BrowserDriver] = None
        self._tts_say = tts_say
        self._stt_listen = stt_listen
        self._event_fn = event_fn
        self._browser_profile_dir: Optional[str] = None

    def _should_keep_browser_open(self, meta: Dict[str, Any]) -> bool:
        raw = str(meta.get("keep_browser_open", "true")).strip().lower()
        return (not self.headless) and raw not in {"0", "false", "no", "off", "nao"}

    def executar(
        self,
        data: Dict[str, Any],
        initial_context: Optional[Dict[str, Any]] = None,
        skip_initial_confirm: bool = False,
    ) -> SkillResult:
        meta = data.get("skill", {})
        steps = data.get("step", [])
        skill_name = str(meta.get("name", "skill_sem_nome"))
        ctx: Dict[str, Any] = dict(initial_context or {})
        ctx.setdefault("_skill_name", skill_name)
        result = SkillResult(skill_name=skill_name, ok=True, context=ctx)

        self._browser_profile_dir = self._resolve_browser_profile(meta)
        self.browser = None

        if not skip_initial_confirm and not bool(meta.get("auto_confirm", False)):
            ok = self.confirm.pergunta(
                "Executar skill",
                f"Rodar skill '{skill_name}' agora?",
                str(meta.get("description", "")),
            )
            if not ok:
                result.ok = False
                result.aborted = True
                result.erro = "usuario cancelou inicio da skill"
                return result

        try:
            for idx, step in enumerate(steps, 1):
                self._emit_event(
                    "step",
                    f"{skill_name}: step {idx}/{len(steps)} · {step.get('action', '?')}",
                    None,
                )
                resumo = self._rodar_step(step, ctx, meta)
                result.steps.append(StepLog(
                    step_index=idx,
                    action=str(step.get("action", "?")),
                    summary=str(resumo),
                    ok=True,
                ))
        except PermissionError as e:
            result.ok = False
            result.aborted = True
            result.erro = str(e)
        except Exception as e:
            result.ok = False
            result.erro = str(e)
        finally:
            if self.browser is not None:
                if self._should_keep_browser_open(meta):
                    try:
                        self.browser.show_on_desktop()
                        self._emit_event(
                            "browser",
                            "Navegador mantido aberto no desktop para acompanhamento.",
                            self._browser_preview(self.browser, skill_name, "desktop"),
                        )
                    except Exception:
                        pass
                else:
                    try:
                        self.browser.fechar()
                    except Exception:
                        pass
                self.browser = None

        return result

    def _resolve_browser_profile(self, meta: Dict[str, Any]) -> Optional[str]:
        profile = str(meta.get("browser_profile", "")).strip()
        if not profile:
            return None
        return str(JARVIS_ROOT / "browser-profiles" / profile)

    def _sensitive_actions(self, meta: Dict[str, Any]) -> set[str]:
        raw = meta.get("requires_confirm")
        if raw is None:
            return set(DEFAULT_SENSITIVE_ACTIONS)
        return {str(x) for x in raw}

    def _emit_event(self, kind: str, message: str, image_path: Optional[str] = None) -> None:
        if self._event_fn is None:
            return
        try:
            self._event_fn(kind, message, image_path)
        except Exception:
            pass

    def _browser_preview(self, b: BrowserDriver, skill_name: str, action: str) -> Optional[str]:
        try:
            safe_skill = "".join(ch.lower() if ch.isalnum() else "-" for ch in skill_name).strip("-") or "skill"
            safe_action = "".join(ch.lower() if ch.isalnum() else "-" for ch in action).strip("-") or "step"
            prefix = f"{safe_skill[:28]}-{safe_action[:20]}"
            return b.snapshot_temp(prefix=prefix)
        except Exception:
            return None

    def _ensure_browser(self) -> BrowserDriver:
        if self.browser is None:
            self.browser = BrowserDriver(
                headless=self.headless,
                profile_dir=self._browser_profile_dir,
            )
        return self.browser

    def _confirm_action(self, title: str, prompt: str, detail: str = "") -> None:
        approval_id = queue_approval(
            actor="skill-confirm",
            title=title,
            detail=detail or prompt,
            reason=prompt,
            kind="skill_action",
        )
        ok = self.confirm.pergunta(title, prompt, detail)
        if not ok:
            resolve_approval(approval_id, "rejected")
            raise PermissionError("usuario negou confirmacao")
        resolve_approval(approval_id, "approved")

    def _value_from(self, spec: str, ctx: Dict[str, Any]) -> str:
        if spec.startswith("keychain:"):
            return get_segredo(spec.split(":", 1)[1])
        if spec.startswith("env:"):
            return os.environ.get(spec.split(":", 1)[1], "")
        if spec.startswith("context:"):
            return str(ctx.get(spec.split(":", 1)[1], ""))
        return spec

    def _browser_step(self, kind: str, step: Dict[str, Any], ctx: Dict[str, Any]) -> str:
        b = self._ensure_browser()

        if kind == "open":
            url = _interpolar(step.get("url", ""), ctx)
            gate = safe_execute(
                url,
                intent=f"skill:{ctx.get('_skill_name','?')}",
                declared=f"abrir url {url}",
                kind="url",
                timeout=10,
            )
            if not gate.ok:
                raise PermissionError(gate.stderr or gate.reason)
            out = b.open(url)
            self._emit_event(
                "browser",
                f"Browser abriu {url}",
                None,
            )
            return out

        if kind == "fill":
            selector = _interpolar(step.get("selector", ""), ctx)
            if "value_from" in step:
                value = self._value_from(str(step["value_from"]), ctx)
            else:
                value = _interpolar(step.get("value", ""), ctx)
            out = b.fill(selector, value)
            self._emit_event(
                "browser",
                f"Preenchendo {selector}",
                None,
            )
            return out

        if kind == "click":
            selector = _interpolar(step.get("selector", ""), ctx)
            out = b.click(selector)
            self._emit_event(
                "browser",
                f"Clique em {selector}",
                None,
            )
            return out

        if kind == "press":
            key = _interpolar(step.get("key", ""), ctx)
            out = b.press(key)
            self._emit_event(
                "browser",
                f"Tecla {key}",
                None,
            )
            return out

        if kind == "wait_for":
            selector = _interpolar(step.get("selector", ""), ctx)
            timeout_ms = int(step.get("timeout_ms", 15000))
            out = b.wait_for(selector, timeout_ms=timeout_ms)
            self._emit_event(
                "browser",
                f"Aguardando {selector}",
                None,
            )
            return out

        if kind == "extract":
            selector = _interpolar(step.get("selector", ""), ctx)
            attr = step.get("attr")
            var_name = str(step.get("as", "_last_extract"))
            value = b.extract(selector, attr=attr)
            ctx[var_name] = value
            self._emit_event(
                "browser",
                f"Extracao de {selector}",
                self._browser_preview(b, str(ctx.get("_skill_name", "?")), "extract"),
            )
            return f"{var_name}={value[:120]!r}"

        if kind == "screenshot":
            path = os.path.expanduser(_interpolar(step.get("path", ""), ctx))
            gate = safe_execute(
                path,
                intent=f"skill:{ctx.get('_skill_name','?')}",
                declared=f"salvar screenshot em {path}",
                kind="file_write",
                timeout=10,
            )
            if not gate.ok:
                raise PermissionError(gate.stderr or gate.reason)
            out = b.screenshot(path)
            self._emit_event("browser", f"Screenshot salvo em {path}", path)
            return out

        raise ValueError(f"browser action desconhecida: {kind}")

    def _rodar_step(self, step: Dict[str, Any], ctx: Dict[str, Any], meta: Dict[str, Any]) -> str:
        action = str(step.get("action", "")).strip()
        sensitive = self._sensitive_actions(meta)

        if action in sensitive:
            detalhe = _interpolar(
                step.get("cmd") or step.get("url") or step.get("selector") or step.get("template") or "",
                ctx,
            )
            self._confirm_action("Confirmacao de acao sensivel", f"Permitir action '{action}'?", detalhe)

        if action == "log":
            msg = _interpolar(step.get("msg", ""), ctx)
            self.log("sistema", msg)
            self._emit_event("log", msg, None)
            return msg

        if action == "set_var":
            nome = str(step.get("name", ""))
            valor = _interpolar(step.get("value", ""), ctx)
            if not nome:
                raise ValueError("set_var sem name")
            ctx[nome] = valor
            self._emit_event("context", f"Contexto atualizado: {nome}", None)
            return f"{nome}={valor!r}"

        if action == "confirm":
            prompt = _interpolar(step.get("prompt", "Confirma este passo?"), ctx)
            detalhe = _interpolar(step.get("detail", ""), ctx)
            self._confirm_action("Confirmacao da skill", prompt, detalhe)
            self._emit_event("confirm", prompt, None)
            return "confirmado"

        if action.startswith("browser."):
            return self._browser_step(action.split(".", 1)[1], step, ctx)

        if action == "keychain.get":
            nome = _interpolar(step.get("name", ""), ctx)
            alias = str(step.get("as", nome or "_secret"))
            if not nome:
                raise ValueError("keychain.get sem name")
            ctx[alias] = get_segredo(nome)
            self._emit_event("secret", f"Segredo carregado para {alias}", None)
            return f"segredo '{alias}' carregado"

        if action == "response.speak":
            texto = render_e_falar(step, ctx, tts_say=self._tts_say)
            self.log("jarvis", texto)
            self._emit_event("voice", f"Jarvis falando: {texto[:80]}", None)
            return texto

        if action == "skill.create":
            comando = _interpolar(step.get("source_command", ""), ctx) or str(ctx.get("_raw_user_input", ""))
            res = criar_skill_interativo(
                comando_usuario=comando,
                ask_gui=self.confirm.pergunta,
                tts_say=self._tts_say,
                stt_listen=self._stt_listen,
                log_fn=self.log,
            )
            if not res.ok:
                raise RuntimeError(f"skill_creator: {res.erro}")
            self._emit_event("skill", f"Skill criada em {res.path}", None)
            return f"skill criada em {res.path}"

        if action == "shell":
            cmd = _interpolar(step.get("cmd", ""), ctx)
            if not cmd:
                raise ValueError("shell sem cmd")
            timeout = int(step.get("timeout_s", 60))
            env: Dict[str, str] = {}
            model = str(meta.get("model", "")).strip()
            if model:
                env["JARVIS_SKILL_MODEL"] = model
            res = safe_execute(
                cmd,
                intent=f"skill:{ctx.get('_skill_name','?')}",
                declared=f"executar shell da skill {ctx.get('_skill_name','?')}",
                kind="shell",
                timeout=timeout,
                env=env,
            )
            saida = (res.stdout or res.stderr or "").strip()
            ctx["_last_shell"] = saida
            if not res.ok:
                raise RuntimeError(saida or res.reason)
            self._emit_event("shell", f"Shell executado: {cmd[:70]}", None)
            return f"rc={res.exit_code} saida={saida[:200]!r}"

        if action == "submit":
            prompt = _interpolar(step.get("prompt", "Confirma envio final?"), ctx)
            detalhe = _interpolar(step.get("detail", ""), ctx)
            self._confirm_action("Submit final", prompt, detalhe)
            self._emit_event("submit", prompt, None)
            return "submit aprovado"

        raise ValueError(f"action desconhecida: {action}")
