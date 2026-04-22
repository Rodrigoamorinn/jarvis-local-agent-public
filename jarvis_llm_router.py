"""Camada unica de acesso a LLM do Jarvis, agora direta no Ollama local."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional


OLLAMA_BASE_URL = os.environ.get("JARVIS_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_CHAT = f"{OLLAMA_BASE_URL}/v1/chat/completions"  # formato OpenAI compat nativo

DEFAULT_MODEL = "ollama/qwen2.5:7b"
DEFAULT_TIMEOUT_S = 90
DEFAULT_MAX_TOKENS = 1500
DEFAULT_TEMPERATURE = 0.3

# Aliases pra escrita rapida
MODEL_ALIASES: Dict[str, str] = {
    "qwen": "ollama/qwen2.5:7b",
    "qwen7b": "ollama/qwen2.5:7b",
    "gpt4": "ollama/qwen2.5:7b",
    "gpt4o": "ollama/qwen2.5:7b",
    "mini": "ollama/qwen2.5:7b",
}


# ---------- Helpers internos ----------

def _log(msg: str) -> None:
    """Log curto pra stderr (nao suja stdout de quem consome resposta)."""
    sys.stderr.write(f"[llm_router] {msg}\n")
    sys.stderr.flush()


def _http_post_json(url: str, payload: dict, timeout_s: int, headers: Optional[Dict[str, str]] = None) -> dict:
    """POST JSON simples. Raise em erro. Retorna dict."""
    body = json.dumps(payload).encode("utf-8")
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=body, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def _http_get_ok(url: str, timeout_s: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def ollama_is_up() -> bool:
    """Verifica se o Ollama responde (fallback)."""
    return _http_get_ok(f"{OLLAMA_BASE_URL}/api/tags", timeout_s=1.5)


def list_available_models() -> list:
    """Retorna os modelos expostos pelo Ollama local."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = data.get("models") or []
        return [m.get("name", "") for m in models if m.get("name")]
    except Exception:
        return []


# ---------- API publica: resolucao de modelo ----------

def resolve_model(model: Optional[str]) -> str:
    """Expande alias curto pro formato provider/model. Passa adiante se ja estiver."""
    if not model:
        return DEFAULT_MODEL
    m = model.strip()
    if m in MODEL_ALIASES:
        return MODEL_ALIASES[m]
    # ja esta no formato certo se contem '/'
    if "/" in m:
        return m
    # sem barra e sem alias: assume ollama local
    return f"ollama/{m}"


# ---------- API publica: chamada principal ----------

def call_llm(
    prompt: str,
    *,
    model: Optional[str] = None,
    system: Optional[str] = None,
    temperature: float = DEFAULT_TEMPERATURE,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    json_mode: bool = False,
    timeout_s: int = DEFAULT_TIMEOUT_S,
    extra_messages: Optional[list] = None,
) -> Dict[str, Any]:
    """
    Chamada nao-streaming ao LLM via Ollama local.

    Parametros
    ----------
    prompt : str
        User message.
    model : str, opcional
        'provider/model' ou alias curto ('qwen', 'claude', etc). Default: DEFAULT_MODEL.
    system : str, opcional
        System prompt.
    temperature : float
        Default 0.3. Use 0.1 pra parsing estruturado.
    max_tokens : int
        Default 1500.
    json_mode : bool
        Se True, pede response_format JSON ao provider (quando suportado).
    timeout_s : int
        Timeout total da request. Default 90s.
    extra_messages : list, opcional
        Mensagens adicionais antes do prompt (historico de conversa).

    Retorno
    -------
    dict com:
        - "content": str  (texto da resposta)
        - "model": str    (modelo que respondeu)
        - "usage": dict   ({prompt_tokens, completion_tokens, total_tokens})
        - "route": str    ("ollama_local")
        - "raw": dict     (body completo da resposta, pra debug)

    Raise
    -----
    RuntimeError : se o Ollama local nao estiver respondendo
    """
    model_full = resolve_model(model)

    # Monta mensagens no formato OpenAI
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    if extra_messages:
        messages.extend(extra_messages)
    messages.append({"role": "user", "content": prompt})

    payload: Dict[str, Any] = {
        "model": model_full,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    if not model_full.startswith("ollama/"):
        raise RuntimeError(
            f"O modelo '{model_full}' nao e suportado no modo local atual. "
            f"Use um modelo ollama/*."
        )

    if not ollama_is_up():
        raise RuntimeError(
            "O Ollama local nao esta respondendo. "
            "Verifica: curl http://127.0.0.1:11434/api/tags"
        )

    _log(f"Ollama local -> {model_full}")
    # Ollama tem endpoint OpenAI-compat em /v1/chat/completions, mas o nome do
    # modelo la e sem prefixo (ex: "qwen2.5:7b", nao "ollama/qwen2.5:7b").
    ollama_model = model_full.split("/", 1)[1]
    payload_ollama = dict(payload)
    payload_ollama["model"] = ollama_model
    t0 = time.time()
    data = _http_post_json(OLLAMA_CHAT, payload_ollama, timeout_s)
    dt = time.time() - t0
    return _extract_response(data, model_full, route="ollama_local", elapsed_s=dt)


def _extract_response(data: dict, model_full: str, route: str, elapsed_s: float) -> Dict[str, Any]:
    """Normaliza resposta OpenAI-compat pro formato do router."""
    content = ""
    try:
        choices = data.get("choices") or []
        if choices:
            msg = choices[0].get("message") or {}
            content = msg.get("content", "") or ""
    except Exception:
        pass

    usage = data.get("usage") or {}
    return {
        "content": content,
        "model": data.get("model", model_full),
        "usage": usage,
        "route": route,
        "elapsed_s": round(elapsed_s, 2),
        "raw": data,
    }


# ---------- API publica: open-interpreter ----------

def configure_interpreter(interp, model: Optional[str] = None) -> str:
    """
    Configura open-interpreter pra usar Ollama direto.
    """
    model_full = resolve_model(model)

    if not model_full.startswith("ollama/"):
        raise RuntimeError(
            f"O modelo '{model_full}' nao e suportado no modo local atual. "
            f"Use um modelo ollama/*."
        )
    ollama_model = model_full.split("/", 1)[1]
    interp.llm.model = f"ollama/{ollama_model}"  # formato nativo do open-interpreter
    interp.llm.api_base = OLLAMA_BASE_URL
    _log(f"open-interpreter -> Ollama direto ({ollama_model})")
    return model_full


# ---------- CLI de teste ----------

if __name__ == "__main__":
    # Uso: python jarvis_llm_router.py ["prompt aqui"]
    print("=== Status ===")
    print(f"  Ollama up: {ollama_is_up()}")
    print(f"  Modelos:   {list_available_models()}")
    print()

    prompt = sys.argv[1] if len(sys.argv) > 1 else "Diga apenas: funcionou."
    print(f"=== Prompt ===\n{prompt}\n")

    try:
        resp = call_llm(prompt, temperature=0.1, max_tokens=80)
        print("=== Resposta ===")
        print(f"  route:   {resp['route']}")
        print(f"  model:   {resp['model']}")
        print(f"  elapsed: {resp['elapsed_s']}s")
        print(f"  usage:   {resp['usage']}")
        print(f"  content: {resp['content']}")
    except Exception as e:
        print(f"ERRO: {type(e).__name__}: {e}")
        sys.exit(1)
