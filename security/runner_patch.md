# Patch do `skills_runtime/runner.py`

As mudanças abaixo são as edições **mínimas** necessárias em `runner.py` pra plugar:

1. `command_guard` — antes de rodar `shell`
2. `domain_whitelist` — antes de rodar `browser.open`
3. `double_confirm` — substitui confirmação simples em ações destrutivas
4. `response.speak` — nova action
5. `skill.create` — nova action (meta-skill)

## 1. Imports (topo do arquivo, depois dos imports existentes)

```python
# --- seguranca ---
from security import command_guard, domain_whitelist, double_confirm
from security.config import get as _sec_cfg

# --- novos action types ---
from .response_speak import render_e_falar
from .skill_creator import criar_skill_interativo
```

## 2. No `SkillRunner.__init__`, aceitar callbacks de voz

```python
def __init__(self,
             confirm_gate: ConfirmGate,
             log_fn: Optional[Callable[[str, str], None]] = None,
             headless: bool = False,
             tts_say: Optional[Callable[[str], None]] = None,
             stt_listen: Optional[Callable[[float], str]] = None):
    self.confirm = confirm_gate
    self.log = log_fn or (lambda role, msg: None)
    self.browser: Optional[BrowserDriver] = None
    self.headless = headless
    self._tts_say = tts_say
    self._stt_listen = stt_listen
    self._browser_profile_dir: Optional[str] = None

    # configura double_confirm uma vez
    double_confirm.configurar(
        gui_ask=confirm_gate.pergunta,
        tts_say=tts_say,
        stt_listen=stt_listen,
    )
```

## 3. Em `_rodar_step`, substituir o branch `shell` por:

```python
if action == "shell":
    cmd = _interpolar(step.get("cmd", ""), ctx)
    if not cmd:
        raise ValueError("shell sem cmd")

    # --- command_guard ---
    v = command_guard.avaliar(
        cmd, actor=f"skill:{ctx.get('_skill_name','?')}"
    )
    if v.veredito is command_guard.Veredito.DENY:
        raise PermissionError(f"shell bloqueado: {v.motivo}")
    if v.veredito is command_guard.Veredito.REVIEW:
        ok = double_confirm.pedir(
            titulo="Comando shell sensivel",
            detalhe=cmd,
            motivo=v.motivo,
            actor=ctx.get("_skill_name"),
        )
        if not ok:
            raise PermissionError("usuario negou shell")

    out = subprocess.run(
        shlex.split(cmd), capture_output=True, text=True, timeout=30
    )
    saida = out.stdout.strip() or out.stderr.strip()
    ctx["_last_shell"] = saida
    return f"rc={out.returncode} saida={saida[:200]!r}"
```

## 4. Em `_browser_step`, no branch `open`:

```python
if kind == "open":
    url = _interpolar(step["url"], ctx)
    v = domain_whitelist.avaliar(
        url, actor=f"skill:{ctx.get('_skill_name','?')}"
    )
    if v.veredito is domain_whitelist.Veredito.DENY:
        raise PermissionError(f"url bloqueada: {v.motivo}")
    if v.veredito is domain_whitelist.Veredito.REVIEW:
        ok = double_confirm.pedir(
            titulo="Abrir URL fora da allow_list",
            detalhe=url,
            motivo=v.motivo,
            actor=ctx.get("_skill_name"),
            force_verbal=False,  # abrir url nao e destructive
        )
        if not ok:
            raise PermissionError("usuario negou browser.open")
    return b.open(url)
```

## 5. Em `_rodar_step`, adicionar os novos action types ANTES do `raise ValueError`:

```python
if action == "response.speak":
    return render_e_falar(step, ctx, tts_say=self._tts_say)

if action == "skill.create":
    comando = _interpolar(step.get("source_command", ""), ctx)
    if not comando:
        # fallback: usa a frase inteira que o usuario falou
        comando = str(ctx.get("_raw_user_input", ""))
    res = criar_skill_interativo(
        comando_usuario=comando,
        ask_gui=self.confirm.pergunta,
        tts_say=self._tts_say,
        stt_listen=self._stt_listen,
        log_fn=self.log,
    )
    if not res.ok:
        raise RuntimeError(f"skill_creator: {res.erro}")
    return f"skill criada em {res.path}"
```

## 6. No `jarvis_gui.py` (onde o SkillRunner é instanciado)

```python
self.skill_runner = SkillRunner(
    confirm_gate=self.confirm_gate,
    log_fn=self._log_chat,
    headless=False,
    tts_say=self.say,                    # callback TTS que ja existe
    stt_listen=self.escutar_frase,       # metodo STT bloqueante que
                                         # precisa ser criado se ainda nao existir
)
```

Se `escutar_frase(timeout: float) -> str` ainda não existir, implementa um
wrapper simples do Whisper que escuta por N segundos e retorna a transcrição.
Enquanto não existe, o `double_confirm` cai em modo só-GUI (ainda seguro).

## 7. Phrase trigger — adicionar na rota de comandos do `jarvis_gui.py`

Quando o usuário fala algo, antes de mandar pro LLM, checa gatilhos diretos:

```python
def rotear_fala(self, texto: str):
    texto_norm = texto.lower().strip()

    # 1. checa skills com trigger direto (match phrase / phrase_prefix)
    for skill in listar_skills_com_triggers():
        for frase in skill["triggers"]:
            if skill["match_type"] == "phrase_prefix":
                if texto_norm.startswith(frase):
                    resto = texto_norm[len(frase):].strip(" :,-")
                    ctx = {"comando_usuario": resto,
                           "_raw_user_input": texto}
                    self.skill_runner.executar(
                        carregar_skill(skill["name"]),
                        initial_context=ctx,
                        skip_initial_confirm=True,
                    )
                    return
            else:  # phrase (contains)
                if frase in texto_norm:
                    self.skill_runner.executar(
                        carregar_skill(skill["name"]),
                        skip_initial_confirm=True,
                    )
                    return

    # 2. fallback: rota normal pro LLM
    self.enviar_pro_llm(texto)
```

`listar_skills_com_triggers()` precisa ser uma extensão pequena no
`runner.listar_skills()` que também lê o bloco `[skill.triggers]` quando
existe. Segue na próxima seção.

## 8. Extensão de `listar_skills` pra expor triggers

No `runner.py`:

```python
def listar_skills(skills_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    base = Path(skills_dir or SKILLS_DIR_DEFAULT)
    if not base.exists():
        return []
    out = []
    for p in sorted(base.rglob("*.toml")):
        if any(part.startswith("_") for part in p.relative_to(base).parts[:-1]):
            continue
        try:
            data = _load_toml(p)
            meta = data.get("skill", {})
            triggers_block = meta.get("triggers", {})
            out.append({
                "name": meta.get("name", p.stem),
                "description": meta.get("description", ""),
                "path": str(p),
                "version": meta.get("version", ""),
                "triggers": triggers_block.get("phrases", []),
                "match_type": triggers_block.get("match_type", "phrase"),
            })
        except Exception as e:
            out.append({"name": p.stem, "description": f"[ERRO: {e}]",
                        "path": str(p), "version": "", "triggers": [],
                        "match_type": "phrase"})
    return out
```
