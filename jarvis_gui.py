#!/usr/bin/env python3
"""
============================================================
  JARVIS LOCAL - GUI v4 (MODO GADGET)
  Target: Mac mini M4 / qwen2.5:7b via Ollama
  Local-first AI assistant workspace

  ARQUITETURA v4:
  - Orb pequeno sempre-visivel (gadget no desktop)
  - Click no orb -> abre/fecha janela principal do chat
  - Drag no orb  -> reposiciona (posicao persistida)
  - Atalho global Ctrl+Alt+J -> toggle do chat

  VISUAL:
  - Orb HUD hibrido: particulas rotacionando + ondas + core
  - Janela de chat: fundo escuro + borda verde neon
  - Transparencia em ambas janelas
  - Reage ao microfone quando ativo

  Rodar:
      ~/Jarvis/venv/bin/python ~/Jarvis/jarvis_gui.py
============================================================
"""

import os
import re
import sys
import json
import math
import time
import random
import threading
import subprocess
import tempfile
import unicodedata
import queue
import shlex
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus, urlparse
from urllib.request import urlopen

# Permite importar ~/Jarvis/skills_runtime
_JARVIS_HOME = str(Path.home() / "Jarvis")
if _JARVIS_HOME not in sys.path:
    sys.path.insert(0, _JARVIS_HOME)

try:
    from skills_runtime import SkillRunner, listar_skills, carregar_skill
    from skills_runtime.confirm import ConfirmGate
    TEM_SKILLS = True
except Exception as _e:
    TEM_SKILLS = False
    _ERRO_SKILLS = str(_e)

try:
    from security import ModeController, OperationMode, get_mode_spec, count_pending_approvals, list_approvals, count_by_level
    TEM_SECURITY_CORE = True
except Exception as _sec_e:
    TEM_SECURITY_CORE = False
    _ERRO_SECURITY_CORE = str(_sec_e)

try:
    from workspace import WorkspaceManager
    TEM_WORKSPACE_CORE = True
except Exception as _ws_e:
    TEM_WORKSPACE_CORE = False
    _ERRO_WORKSPACE_CORE = str(_ws_e)

# Supervisor de processos: STOP nuclear (SIGTERM -> SIGKILL -> psutil children).
# Sem ele, o botao STOP so mata TTS mas deixa a thread da skill viva.
try:
    from process_supervisor import Supervisor, CancelledError
    SUPERVISOR = Supervisor()
    TEM_SUPERVISOR = True
except Exception as _sv_e:
    TEM_SUPERVISOR = False
    import sys as _sys
    _sys.stderr.write(
        f"[jarvis_gui] AVISO: process_supervisor indisponivel ({_sv_e!r}); "
        f"STOP vai usar so o fallback antigo.\n"
    )

try:
    import psutil
    TEM_PSUTIL = True
except Exception:
    TEM_PSUTIL = False

# ========== GUI ==========
try:
    import customtkinter as ctk
    import tkinter as tk
except ImportError:
    print("[ERRO] customtkinter nao instalado. Rode:")
    print("  ~/Jarvis/venv/bin/pip install customtkinter")
    sys.exit(1)

try:
    from PIL import Image, ImageOps, ImageTk
    TEM_PIL = True
except Exception:
    TEM_PIL = False

# Audio para reagir o orb (opcional)
try:
    import sounddevice as sd
    import numpy as np
    TEM_AUDIO = True
except ImportError:
    TEM_AUDIO = False

# Atalho global (opcional)
try:
    from pynput import keyboard as pk
    TEM_PYNPUT = True
except ImportError:
    TEM_PYNPUT = False


# ========== CONFIG ==========
CONFIG = {
    # ---- Paleta: preto + teal + verde neon ----
    'cor_fundo':        '#000000',
    'cor_fundo_chat':   '#020a08',
    'cor_orb_base':     '#1de9b6',
    'cor_orb_accent':   '#00e5ff',
    'cor_borda_chat':   '#00ff9c',
    'cor_borda_glow':   '#26ffb0',
    'cor_texto':        '#d8fff0',
    'cor_texto_dim':    '#4fbfa8',
    'cor_jarvis':       '#00ffb0',
    'cor_voce':         '#7be9ff',
    'cor_sistema':      '#4fbfa8',
    'cor_erro':         '#ff3366',

    # ---- Gadget (orb flutuante) ----
    'gadget_size':      130,
    'gadget_alpha':     0.88,
    'gadget_margin_x':  28,
    'gadget_margin_y':  80,

    # ---- Janela expandida (chat, square modern) ----
    # Layout quadrado, mais transparente, orb no topo = animacao de voz,
    # historico no meio com fade-out pra cima, input minimalista no fundo.
    'expanded_size':    672,       # janela quadrada (w == h); +20% sobre 560
    'expanded_alpha':   0.78,      # mais transparente (antes 0.95)
    'orb_fracao':       0.60,      # 60% do topo e animacao de voz
    'input_altura':     72,        # altura do rodape (input + divider)
    'fade_window':      10,        # ultimas N msgs tem gradient; antigas somem
    'max_mensagens':    40,        # buffer antes de descartar msgs antigas
    'cor_divider':      '#0a1e1a', # linha sutil acima do input (quase invisivel)
    # Legado (mantidos pra compat, nao usados mais no layout novo)
    'expanded_w':       480,
    'expanded_h':       720,

    # ---- Orb ----
    'orb_fps':          30,

    # ---- Persistencia da posicao do gadget ----
    'pos_file':         str(Path.home() / 'Jarvis' / 'orb_position.json'),

    # ---- TTS/STT ----
    # Voz padrao PT-BR (fallback se tts_engine.txt nao setar).
    # Algumas opcoes nativas do macOS: 'Luciana', 'Felipe', 'Luciana (Premium)'
    'voz_pt':           'Luciana',
    # Voz padrao para trechos em INGLES (roteamento automatico por idioma).
    # Opcoes nativas: 'Samantha', 'Allison', 'Ava', 'Karen', 'Tom', 'Alex'.
    # Premium (mais natural): 'Samantha (Premium)', 'Ava (Premium)'.
    'voz_en':           'Samantha',
    'taxa_fala':        185,
    'mic_segundos':     5,

    # ---- Velocidade e pausas da fala (pos-processamento via ffmpeg) ----
    # tts_speed: fator de velocidade. 1.0 = original. 1.15 = 15% mais rapido.
    #   atempo do ffmpeg preserva pitch/timbre (nao vira voz de esquilo).
    #   Range util: 1.0 a 1.30. Acima de 1.30 comeca a soar robotico.
    # tts_trim_silence: remove silencios longos entre frases e nas pontas.
    #   Resolve a pausa enorme que o XTTS deixa entre ponto final e proxima.
    # tts_gap_max_ms: maior silencio (ms) permitido entre sentencas.
    #   Silencios acima disso sao comprimidos pro valor indicado.
    'tts_speed':         1.20,
    'tts_trim_silence':  True,
    'tts_gap_max_ms':    250,   # max 250ms de pausa entre frases
    'tts_fillers':       False, # fillers aleatorios desligados por padrao
}


def _runtime_mode() -> str:
    """Modo de carga do Jarvis: lite abre rapido; full liga recursos pesados."""
    arq = Path.home() / "Jarvis" / "runtime_mode.txt"
    try:
        raw = arq.read_text(encoding="utf-8").strip().lower()
    except Exception:
        raw = "lite"
    if raw in {"full", "completo"}:
        return "full"
    return "lite"


RUNTIME_MODE = _runtime_mode()


# ========== FONTES ==========
# Fonte unica da UI: familia Roboto. Mantemos duas variantes:
#   - FONT_FAMILY       (Roboto)       -> todo texto normal, botoes, labels
#   - FONT_FAMILY_MONO  (Roboto Mono)  -> ticker de logs + janela do terminal
# Roboto Mono preserva alinhamento de colunas no log de execucao. Se a
# fonte nao estiver instalada, o Tk cai pro default do sistema automaticamente.
FONT_FAMILY      = "Roboto"
FONT_FAMILY_MONO = "Roboto Mono"


# ========== CONFIG LLM ==========
from interpreter import interpreter

# Router do Jarvis: abstrai Nexus + fallback pro Ollama direto.
# Ve ~/Jarvis/jarvis_llm_router.py pra detalhes.
try:
    from jarvis_llm_router import configure_interpreter as _cfg_interp
    _cfg_interp(interpreter, model="ollama/qwen2.5:7b")
except Exception as _e:
    # Fallback hard: mantem comportamento antigo se o router falhar.
    # Assim a GUI sobe mesmo que algo esteja errado com Nexus/router.
    import sys as _sys
    _sys.stderr.write(f"[jarvis_gui] llm_router indisponivel ({_e!r}); usando Ollama direto.\n")
    interpreter.llm.model = "ollama/qwen2.5:7b"
    interpreter.llm.api_base = "http://127.0.0.1:11434"

interpreter.llm.context_window = 8000
interpreter.llm.max_tokens = 1500
interpreter.llm.temperature = 0.3
interpreter.llm.supports_functions = False

interpreter.offline = True
interpreter.auto_run = False
interpreter.verbose = False

# ====== SYSTEM PROMPT GOVERNADO ======
# Carrega o SYSTEM_PROMPT.txt da raiz do Jarvis. Ele define o protocolo
# de 3 fases (DECLARACAO -> CLASSIFICACAO -> EXECUCAO) e as regras de
# risco VERDE/AMARELO/VERMELHO/BLOQUEADO. Fallback pra prompt minimo
# se o arquivo sumir (evita Jarvis subir em modo permissivo silencioso).
try:
    _SP_PATH = Path(__file__).resolve().parent / "SYSTEM_PROMPT.txt"
    interpreter.system_message = _SP_PATH.read_text(encoding="utf-8")
    print(f"[jarvis_gui] SYSTEM_PROMPT carregado: {_SP_PATH} "
          f"({len(interpreter.system_message)} chars)")
except Exception as _sp_e:
    import sys as _sys
    _sys.stderr.write(
        f"[jarvis_gui] AVISO: nao consegui ler SYSTEM_PROMPT.txt ({_sp_e!r}). "
        f"Usando prompt minimo governado.\n"
    )
    interpreter.system_message = (
        "Voce e o Jarvis. Para CADA pedido: declare o que vai fazer, "
        "classifique o risco (VERDE/AMARELO/VERMELHO/BLOQUEADO), e so "
        "execute VERMELHO com confirmacao explicita do usuario. "
        "Responda em portugues-BR (use [en]...[/en] para palavras em ingles)."
    )


# ========== LIMPEZA DE SAIDA ==========
REGEX_CJK = re.compile(r'[\u3000-\u9fff\uac00-\ud7af\u0400-\u04ff]')
# Tags de idioma: preservadas ate o momento da fala, entao usadas pra rotear voz.
# Formato: [en]...[/en] para trechos em ingles, [pt]...[/pt] para portugues.
REGEX_LANG_TAG = re.compile(r'\[(en|pt)\](.*?)\[/\1\]', re.DOTALL | re.IGNORECASE)


def limpar_texto_para_falar(texto: str) -> str:
    """Limpa markdown/codigo/CJK MAS preserva tags de idioma [en]/[pt].
    O segmentador de idioma (_segmentar_por_idioma) usa essas tags depois.
    """
    # remove blocos de codigo e formatacao markdown
    texto = re.sub(r'```[\s\S]*?```', '', texto)
    try:
        linhas_fala = []
        for raw_line in texto.replace("\r", "\n").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if _PROTO_LINE_RE.match(line):
                continue
            if _COMMAND_LEAK_RE.search(line):
                line = re.sub(r"\([^)]*(?:open\s+-a\s+safari|osascript|tell application)[^)]*\)", "", line, flags=re.I).strip()
                if _COMMAND_LEAK_RE.search(line):
                    continue
            linhas_fala.append(line)
        texto = " ".join(linhas_fala)
    except NameError:
        pass
    texto = texto.replace('**', '').replace('*', '').replace('#', '')
    texto = texto.replace('`', '').replace('_', ' ')
    texto = _COMMAND_LEAK_RE.sub("", texto)
    texto = re.sub(r"\(\s*\)", "", texto)
    # XTTS pode verbalizar sinais como "ponto" em alguns contextos.
    # Para fala natural, pontuacao vira pausa leve em vez de palavra.
    texto = re.sub(r"\.{2,}", ", ", texto)
    texto = re.sub(r"(?<!\d)[.!?;:]+(?!\d)", ", ", texto)
    texto = re.sub(r"\s*,\s*,+", ", ", texto)
    texto = texto.strip(" ,")
    # remove caracteres CJK (chines/japones/coreano) que o TTS nao fala bem
    texto = REGEX_CJK.sub('', texto)
    # NAO remove tags [en]/[pt] mais - o segmentador vai usar pra trocar de voz
    # normaliza espacos (nao colapsa dentro das tags porque tags nao tem \n no meio)
    texto = re.sub(r'\s+', ' ', texto).strip()
    return texto


# ========== DETECCAO E SEGMENTACAO DE IDIOMA (TTS BILINGUE) ==========
# Heuristica rapida pra trechos SEM tag explicita: conta palavras-funcao
# comuns em PT vs EN. Nao e perfeito, mas resolve 90% dos casos sem
# instalar biblioteca. Trechos dentro de [en]/[pt] sempre pulam isso.
_STOPWORDS_PT = {
    "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas",
    "que", "e", "ou", "o", "a", "os", "as", "um", "uma",
    "com", "para", "pra", "por", "sobre", "entre",
    "nao", "sim", "muito", "pouco", "mais", "menos",
    "ja", "tambem", "agora", "hoje", "ontem", "amanha",
    "estou", "esta", "tem", "tenho", "vai", "vou", "foi", "era",
    "qual", "quando", "onde", "como", "porque", "porra",
    "voce", "eu", "ele", "ela", "eles", "elas", "nos",
    "meu", "minha", "seu", "sua", "nosso", "nossa",
}

_STOPWORDS_EN = {
    "the", "a", "an", "of", "and", "or", "to", "in", "on", "at",
    "is", "are", "was", "were", "be", "been", "being", "am",
    "for", "with", "by", "from", "as", "that", "this", "these", "those",
    "it", "its", "he", "she", "they", "we", "you", "i",
    "my", "your", "his", "her", "their", "our",
    "have", "has", "had", "do", "does", "did",
    "will", "would", "should", "could", "can", "may", "might",
    "not", "no", "yes", "very", "much", "more", "less",
    "what", "when", "where", "how", "why", "which", "who",
}


def _detectar_idioma(trecho: str) -> str:
    """Retorna 'pt' ou 'en' baseado em heuristica simples.
    - Acentos/til portugueses -> PT forte
    - Ratio de stopwords PT vs EN
    - Default: 'pt' (idioma principal configurado)
    """
    if not trecho or not trecho.strip():
        return "pt"
    # Acentos e ç praticamente garantem PT
    if re.search(r"[áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ]", trecho):
        return "pt"
    # Normaliza e conta stopwords
    palavras = re.findall(r"[a-zA-Z]+", trecho.lower())
    if not palavras:
        return "pt"
    pt_hits = sum(1 for p in palavras if p in _STOPWORDS_PT)
    en_hits = sum(1 for p in palavras if p in _STOPWORDS_EN)
    if en_hits > pt_hits and en_hits >= 2:
        return "en"
    if pt_hits > en_hits:
        return "pt"
    # Empate / nenhum match -> PT como default
    return "pt"


def _segmentar_por_idioma(texto: str) -> list:
    """Quebra o texto em segmentos (idioma, trecho).

    Ordem de precedencia:
      1. Tags explicitas [en]...[/en] e [pt]...[/pt]: respeitadas sempre.
      2. Trechos sem tag: idioma detectado por heuristica.

    Retorna lista: [('pt', 'texto pt'), ('en', 'texto en'), ...]
    """
    if not texto:
        return []

    segmentos = []
    pos = 0
    for m in REGEX_LANG_TAG.finditer(texto):
        # Texto ANTES da tag: detecta idioma automaticamente
        if m.start() > pos:
            antes = texto[pos:m.start()].strip()
            if antes:
                segmentos.append((_detectar_idioma(antes), antes))
        # Texto DENTRO da tag: idioma explicito
        idioma = m.group(1).lower()
        conteudo = m.group(2).strip()
        if conteudo:
            segmentos.append((idioma, conteudo))
        pos = m.end()
    # Resto depois da ultima tag
    if pos < len(texto):
        resto = texto[pos:].strip()
        if resto:
            segmentos.append((_detectar_idioma(resto), resto))

    # Se nao tinha tag nenhuma, o texto todo vira um segmento auto-detectado
    if not segmentos:
        segmentos.append((_detectar_idioma(texto), texto.strip()))

    return segmentos


# XTTS v2 tem limite interno de ~250 tokens por chamada. Textos longos
# precisam ser quebrados em sentencas, senao ele engasga e a chamada
# HTTP da timeout. O say/Piper tambem se beneficiam (comeca a falar antes).
#
# 220 chars ~ 55-70 tokens em PT/EN. Chunks menores = PRIMEIRA fala mais
# rapida (latencia ate o 1o audio tocar cai proporcional ao tamanho do chunk).
# Pipeline ja faz sintese em paralelo ao playback, entao chunks menores nao
# pioram o throughput geral mas melhoram a percepcao de resposta.
# Subiu de 400 -> 220 quando XTTS passou a ser o motor default.
_REGEX_FRASE = re.compile(r'(?<=[.!?])\s+(?=[A-ZA-Za-zA-Za-z\u00c0-\u017f])')
_MAX_CHARS_POR_CHUNK = 220
_RISK_RE = re.compile(
    r'(?i)\brisco:\s*(verde|amarelo|vermelho|bloqueado)\s*(?:[—\-:]\s*([^\n.!?]+))?'
)
_RISK_TAG_RE = re.compile(r'(?i)\[\[RISK:(VERDE|AMARELO|VERMELHO|BLOQUEADO)\]\]\s*')
_PROTO_LINE_RE = re.compile(
    r'(?i)^\s*(plano|comando|ferramenta|output esperado|output|declaracao|declaração|fase \d+|executa|execução|execucao|acao|ação)\s*:\s*(.*)$'
)
_COMMAND_LEAK_RE = re.compile(
    r"(?i)\b(open\s+-a\s+safari|osascript|tell application|executa\s+open|execute\s+open|run shell|shell:)"
)
_CONFIRM_RE = re.compile(r"(?i)confirma\?.*$")
_TELEMETRY_PATTERNS = [
    re.compile(r"^\[parse\]"),
    re.compile(r"^\[stream\]"),
    re.compile(r"^\[mic\]"),
    re.compile(r"^skill '.*'( ok| cancelada| falhou)"),
    re.compile(r"^monitor visual "),
    re.compile(r"^snapshot capturado:"),
    re.compile(r"^reiniciando jarvis"),
    re.compile(r"^parando jarvis"),
    re.compile(r"^ouvindo \("),
]


# ========== STREAMING TTS (tokens do LLM -> fala em tempo real) ==========
# Enquanto o Qwen ainda esta gerando, a gente ja joga sentencas prontas no
# pipeline de TTS. Latencia percebida ate a 1a fala cai de 3-15s (turno inteiro)
# pra ~1s (1a sentenca). O pipeline fila_fala/fila_play ja suporta ordem.
#
# Regras de emissao conservadoras - preferimos esperar do que falar meio
# truncado ou duplicar.
_REGEX_FIM_SENTENCA = re.compile(r'([.!?])\s+')
_MIN_CHARS_PRA_EMITIR = 15


def _tem_tag_idioma_aberta(buffer: str) -> bool:
    """True se ha tag [en]/[pt] aberta sem fechar. Segurar emissao ate fechar
    evita mandar trecho bilingue pro TTS errado."""
    if buffer.count("[en]") > buffer.count("[/en]"):
        return True
    if buffer.count("[pt]") > buffer.count("[/pt]"):
        return True
    return False


def _tem_bloco_codigo_aberto(buffer: str) -> bool:
    """True se ha ``` aberto sem fechar. limpar_texto_para_falar remove blocos
    fechados, mas com streaming o bloco pode chegar pela metade."""
    return buffer.count("```") % 2 == 1


def _extrair_sentencas_prontas(buffer: str) -> tuple:
    """Dado um buffer de tokens parciais vindo do LLM, extrai sentencas
    seguras pra sintetizar AGORA. Retorna (lista_sentencas, buffer_restante).

    So emite se:
      - termina em . ! ? seguido de whitespace (punct final sem \\s pode
        ainda receber mais char no proximo token)
      - tem >= _MIN_CHARS_PRA_EMITIR chars ('Ok.' nao vale a pena)
      - nao tem tag [en]/[pt] aberta pendente
      - nao tem bloco ``` aberto pendente
    """
    if not buffer:
        return [], ""

    # Se tem tag bilingue ou bloco de codigo em andamento, espera fechar.
    if _tem_tag_idioma_aberta(buffer) or _tem_bloco_codigo_aberto(buffer):
        return [], buffer

    sentencas = []
    ultimo_fim = 0
    for m in _REGEX_FIM_SENTENCA.finditer(buffer):
        fim_punct = m.end(1)  # inclui o . ! ?
        trecho = buffer[ultimo_fim:fim_punct].strip()
        if len(trecho) >= _MIN_CHARS_PRA_EMITIR:
            sentencas.append(trecho)
            ultimo_fim = m.end()  # depois do whitespace
    restante = buffer[ultimo_fim:]
    return sentencas, restante


def _chunkar_por_frase(trecho: str, max_chars: int = _MAX_CHARS_POR_CHUNK) -> list:
    """Quebra trecho em sentencas, respeitando limite de chars.

    Se uma sentenca ultrapassar max_chars, quebra em virgulas. Se AINDA
    for gigante, quebra em hard limit de chars (evita travar TTS).

    Retorna lista de strings.
    """
    if not trecho or not trecho.strip():
        return []

    trecho = trecho.strip()
    if len(trecho) <= max_chars:
        return [trecho]

    # 1. Quebra em sentencas (. ! ?)
    frases = [f.strip() for f in _REGEX_FRASE.split(trecho) if f.strip()]

    # 2. Se alguma frase ainda for > max_chars, quebra em virgulas
    expandidas = []
    for f in frases:
        if len(f) <= max_chars:
            expandidas.append(f)
            continue
        pedacos = [p.strip() for p in f.split(",") if p.strip()]
        buffer = ""
        for p in pedacos:
            if len(buffer) + len(p) + 2 <= max_chars:
                buffer = f"{buffer}, {p}" if buffer else p
            else:
                if buffer:
                    expandidas.append(buffer)
                buffer = p
        if buffer:
            expandidas.append(buffer)

    # 3. Ultimo recurso: hard-split por chars (nunca deveria chegar aqui
    # pra texto humano normal, mas protege contra LLM que vomita blob).
    final = []
    for e in expandidas:
        if len(e) <= max_chars:
            final.append(e)
        else:
            for i in range(0, len(e), max_chars):
                final.append(e[i:i + max_chars])

    return final


def _risk_role(level: str) -> str:
    level = str(level or "").strip().lower()
    return {
        "verde": "risk_low",
        "amarelo": "risk_med",
        "vermelho": "risk_high",
        "bloqueado": "risk_blocked",
    }.get(level, "sistema")


def _extract_visual_signals_and_speech(texto: str) -> tuple[str, list[tuple[str, str]]]:
    """Separa protocolo interno da resposta humana.

    - "Risco: VERDE ..." vira sinal visual colorido no chat
    - linhas de Plano/Comando/Ferramenta saem da fala
    - confirmacao longa vira "Posso seguir?" quando necessario
    """
    if not texto or not texto.strip():
        return "", []

    sinais: list[tuple[str, str]] = []
    bruto = _RISK_TAG_RE.sub("", texto.replace("\r", "\n"))

    def _risk_sub(match):
        nivel = (match.group(1) or "").strip().lower()
        detalhe = (match.group(2) or "").strip()
        rotulo = nivel.upper() if nivel else "INFO"
        msg = rotulo if not detalhe else f"{rotulo} · {detalhe}"
        sinais.append((_risk_role(nivel), msg))
        return ""

    sem_risco = _RISK_RE.sub(_risk_sub, bruto)

    linhas = []
    for raw in sem_risco.splitlines():
        line = raw.strip()
        if not line:
            continue
        if _PROTO_LINE_RE.match(line):
            continue
        if _COMMAND_LEAK_RE.search(line):
            continue
        line = _CONFIRM_RE.sub("Posso seguir?", line).strip()
        if line:
            linhas.append(line)

    humano = " ".join(linhas)
    humano = re.sub(r"\s+", " ", humano).strip(" \n\t-")
    humano = re.sub(r"(?i)^(?:voce|você)\s*[,:\-]\s*", "", humano).strip()
    return humano, sinais


# ========== PHRASE TRIGGERS (frases que rodam skill em vez do LLM) ==========
# Cada entrada:
#   patterns  : lista de frases-chave ja NORMALIZADAS (minuscula, sem acento)
#   skill     : nome do arquivo TOML em ~/Jarvis/skills/ (sem extensao)
#   resposta  : template de fala com {chaves} do context extraido pela skill
#               (use {capital_raw} ou qualquer variavel que a skill salve)
#   resposta_fallback : o que falar se a skill falhar ou nao extrair nada
PHRASE_TRIGGERS = [
    {
        # Rotina matinal generica: abre Safari com busca e noticias.
        "patterns": [
            "eai qual a boa de hoje",
            "e ai qual a boa de hoje",
            "eae qual a boa de hoje",
            "ei qual a boa de hoje",
            "qual a boa de hoje",
            "qual e a boa de hoje",
        ],
        "skill": "safari_rotina_basica",
        "resposta": (
            "Abrindo sua rotina basica no Safari. Google e noticias."
        ),
        "resposta_fallback": (
            "Tentei abrir o Safari mas alguma coisa travou. Confere o log."
        ),
        "defaults": {},
    },
    {
        # Busca de leiloes do proximo mes nos 5 estados do Midwest
        "patterns": [
            "procura por leiloes para o proximo mes",
            "procura leiloes para o proximo mes",
            "procura por leiloes do proximo mes",
            "procura leiloes do proximo mes",
            "pesquisa leiloes do proximo mes",
            "pesquisar leiloes do proximo mes",
            "procura leiloes proximo mes",
        ],
        "skill": "safari_leiloes_midwest",
        "resposta": (
            "Buscando leiloes do proximo mes em Illinois, Indiana, Missouri, Wisconsin e Iowa. "
            "Abri cinco abas no Safari."
        ),
        "resposta_fallback": (
            "Tentei rodar a busca de leiloes mas travou. Confere o log do Jarvis."
        ),
        "defaults": {},
    },
]

ROUTINE_URLS = [
    "https://www.google.com",
    "https://news.google.com",
]


def _normalizar_frase(texto: str) -> str:
    """Minuscula, remove acentos e pontuacao, colapsa espacos. Pra bater trigger."""
    if not texto:
        return ""
    t = unicodedata.normalize("NFD", texto)
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = t.lower()
    t = re.sub(r"[^\w\s]", " ", t, flags=re.UNICODE)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _is_yes(texto: str) -> bool:
    norm = _normalizar_frase(texto)
    return norm in {
        "sim", "sim por favor", "pode", "pode sim", "claro",
        "claro pode", "por favor", "manda", "vamos", "bora",
    }


def _is_greeting(texto: str) -> bool:
    norm = _normalizar_frase(texto)
    return norm in {
        "oi jarvis", "ola jarvis", "olá jarvis", "eai jarvis",
        "e ai jarvis", "tudo bem jarvis", "oi jarvis tudo bem",
        "ola jarvis tudo bem",
    } or norm.startswith("oi jarvis tudo bem")


def _is_qual_a_boa(texto: str) -> bool:
    norm = _normalizar_frase(texto)
    return norm in {
        "eai jarvis qual a boa", "e ai jarvis qual a boa",
        "jarvis qual a boa", "qual a boa", "qual e a boa",
        "qual a boa hoje", "qual e a boa hoje",
    }


def _google_query_from_text(texto: str) -> str:
    norm = texto.strip()
    patterns = [
        r"(?i)^\s*(?:jarvis\s*,?\s*)?(?:por\s+favor\s+)?(?:pesquisa|pesquise|procura|procure)\s+(?:no\s+google\s+)?(.+)$",
        r"(?i)^\s*(?:jarvis\s*,?\s*)?(?:por\s+favor\s+)?(?:abre|abra)\s+o?\s*google\s+e\s+(?:pesquisa|pesquise|procura|procure)\s+(.+)$",
    ]
    for pat in patterns:
        m = re.match(pat, norm)
        if m:
            return m.group(1).strip(" .")
    return ""


def _normalizar_url_digitada(raw_url: str) -> str:
    url = str(raw_url or "").strip().strip(" .,;")
    if not url:
        return ""
    if not re.match(r"(?i)^https?://", url):
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    return url


def _browser_url_from_text(texto: str) -> str:
    """Extrai URL de comandos como: abre o navegador Safari no site www.x.com."""
    raw = texto.strip()
    patterns = [
        r"(?i)\b(?:site|url|pagina|página)\s+((?:https?://)?(?:www\.)?[a-z0-9][a-z0-9.-]+\.[a-z]{2,}(?:/[^\s]*)?)",
        r"(?i)\b((?:https?://|www\.)[a-z0-9][a-z0-9.-]+\.[a-z]{2,}(?:/[^\s]*)?)",
    ]
    for pat in patterns:
        m = re.search(pat, raw)
        if m:
            return _normalizar_url_digitada(m.group(1))
    return ""


def _is_open_safari_request(texto: str) -> bool:
    norm = _normalizar_frase(texto)
    if _browser_url_from_text(texto) and any(w in norm for w in ("safari", "navegador", "browser", "abre", "abra", "acessa", "acesse")):
        return True
    return norm in {
        "abre o safari", "abra o safari", "abrir safari",
        "abre safari", "abra safari", "open safari",
    }


def match_phrase_trigger(texto: str):
    """Retorna o dict do trigger se bater, senao None."""
    norm = _normalizar_frase(texto)
    if not norm:
        return None
    for trig in PHRASE_TRIGGERS:
        for pat in trig.get("patterns", []):
            if pat in norm:
                return trig
    return None


def _resumir_capital(raw: str) -> str:
    """Tenta extrair so o numero/valor do texto bruto do card 'Capital Imobilizado'."""
    if not raw:
        return "valor nao encontrado"
    # tenta achar padrao de moeda/numero: R$ 1.234.567,89 ou $1,234,567.89 ou 1234567
    m = re.search(r"(R?\$\s?[\d\.,]+|\d[\d\.,]*)", raw)
    if m:
        return m.group(1)
    return raw.strip().splitlines()[0][:120]


def _contar_label(texto_lower: str, label: str):
    """
    Procura um numero na MESMA linha de um label no texto (case-insensitive).
    Abordagem linha-por-linha evita cruzar contagens de linhas vizinhas.
    Retorna a primeira string numerica encontrada na linha do label, ou None.
    """
    lab = label.lower()
    for linha in texto_lower.splitlines():
        if lab in linha:
            m = re.search(r"\d+", linha)
            if m:
                return m.group(0)
    return None


def _parse_auction_page(raw: str) -> dict:
    """
    Extrai contagens de uma pagina operacional com secoes de auctions.
    Retorna: {coming_up, registered, time_register} com strings ou None.
    """
    if not raw:
        return {"coming_up": None, "registered": None, "time_register": None}
    t = raw.lower()
    coming = _contar_label(t, "coming up") or _contar_label(t, "upcoming")
    registered = _contar_label(t, "registered")
    time_reg = _contar_label(t, "time to register")
    return {
        "coming_up":     coming,
        "registered":    registered,
        "time_register": time_reg,
    }


def _motor_ativo() -> tuple[str, str]:
    """Le ~/Jarvis/tts_engine.txt no formato 'engine:voz_pt'.
    Exemplos:
        say:Luciana                  -> macOS say, voz Luciana (padrao)
        say:Luciana (Premium)        -> Luciana Premium (se instalada)
        piper:pt_BR-faber-medium     -> Piper com faber
    Se arquivo nao existir ou for invalido, usa say:<CONFIG['voz_pt']>.
    NOTA: essa funcao retorna a voz PT. A voz EN vem de _voz_en().
    """
    if RUNTIME_MODE == "lite":
        return "off", "silencioso"

    arq = Path.home() / "Jarvis" / "tts_engine.txt"
    if arq.exists():
        try:
            linha = arq.read_text(encoding="utf-8").strip()
            if ":" in linha:
                engine, voz = linha.split(":", 1)
                return engine.strip().lower(), voz.strip()
        except Exception:
            pass
    return "say", CONFIG['voz_pt']


def _voz_en() -> str:
    """Voz para trechos em ingles.
    Primeiro tenta ~/Jarvis/tts_voice_en.txt (so o nome da voz, 1 linha).
    Fallback: CONFIG['voz_en'].
    """
    arq = Path.home() / "Jarvis" / "tts_voice_en.txt"
    if arq.exists():
        try:
            v = arq.read_text(encoding="utf-8").strip()
            if v:
                return v
        except Exception:
            pass
    return CONFIG['voz_en']


def _sintetizar_say(texto: str, voz: str):
    """Fala via macOS say -- streama direto, sem arquivo.

    say ja streama em tempo real (comeca a falar em <200ms). Mandar pro
    pipeline via arquivo AIFF (como fazemos com XTTS) seria MAIS LENTO
    pra first-audio. Por isso aqui tocamos direto e retornamos None pro
    worker nao empurrar nada na fila de playback.
    """
    subprocess.run(
        ["say", "-v", voz, "-r", str(CONFIG['taxa_fala']), texto],
        check=False, timeout=120
    )
    return None  # sinaliza pro worker: ja tocou, nao enfileira playback


def _sintetizar_piper(texto: str, voz: str) -> str:
    """Piper gera WAV em path unico (temp) e retorna. Sem tocar."""
    import tempfile
    piper_dir = os.path.expanduser("~/Jarvis/piper-models")
    model_path  = f"{piper_dir}/{voz}.onnx"
    config_path = f"{piper_dir}/{voz}.onnx.json"
    python_path = os.path.expanduser("~/Jarvis/venv/bin/python")

    if not os.path.exists(model_path):
        fb = f"{piper_dir}/pt_BR-faber-medium.onnx"
        if os.path.exists(fb):
            model_path = fb
            config_path = f"{piper_dir}/pt_BR-faber-medium.onnx.json"

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav_path = tmp.name

    subprocess.run([
        python_path, "-m", "piper",
        "--model", model_path,
        "--config", config_path,
        "--output_file", wav_path
    ], input=texto, text=True, check=True)
    return wav_path


XTTS_URL = "http://127.0.0.1:11435"
_xtts_avisado_offline = False  # pra nao spammar log
_XTTS_HEALTH_TIMEOUT = 2.0
_XTTS_HEALTH_RETRIES = 3
_XTTS_SYNTH_RETRIES = 2


def _xtts_online(timeout: float = _XTTS_HEALTH_TIMEOUT, retries: int = _XTTS_HEALTH_RETRIES) -> bool:
    """Ping no XTTS com tolerancia a warm-up.

    O problema anterior era cair pro macOS say por um health-check curto
    demais (0.5s) no meio de um XTTS ainda aquecendo. Aqui damos algumas
    tentativas antes de concluir que ele caiu.
    """
    import urllib.request
    import json as _json

    for tentativa in range(max(1, retries)):
        try:
            req = urllib.request.Request(f"{XTTS_URL}/health")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = _json.loads(resp.read().decode("utf-8"))
                if data.get("status") == "ready":
                    return True
        except Exception:
            pass
        if tentativa < max(1, retries) - 1:
            time.sleep(0.35)
    return False


# ---- cache de deteccao do ffmpeg (nao chama which toda vez) ----
_FFMPEG_BIN = None
_FFMPEG_CHECADO = False

def _ffmpeg_disponivel() -> str | None:
    """Retorna path do ffmpeg ou None. Cacheado pra nao chamar which por chunk."""
    global _FFMPEG_BIN, _FFMPEG_CHECADO
    if _FFMPEG_CHECADO:
        return _FFMPEG_BIN
    _FFMPEG_CHECADO = True
    for cand in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
        if Path(cand).exists():
            _FFMPEG_BIN = cand
            return cand
    try:
        r = subprocess.run(["which", "ffmpeg"], capture_output=True, text=True, timeout=2)
        p = r.stdout.strip()
        if p:
            _FFMPEG_BIN = p
            return p
    except Exception:
        pass
    _FFMPEG_BIN = None
    return None


def _acelerar_e_trimmar_wav(wav_path: str) -> str:
    """Aplica atempo + silenceremove via ffmpeg in-place.
       atempo=SPEED preserva pitch/timbre (nao vira voz de esquilo).
       silenceremove trima silencios longos no inicio/meio/fim.
       Se ffmpeg nao estiver disponivel, retorna o path original sem mexer.
    """
    speed = float(CONFIG.get('tts_speed', 1.0) or 1.0)
    trim = bool(CONFIG.get('tts_trim_silence', False))
    gap_ms = int(CONFIG.get('tts_gap_max_ms', 250) or 250)

    # Nada a fazer
    if abs(speed - 1.0) < 0.02 and not trim:
        return wav_path

    ffm = _ffmpeg_disponivel()
    if not ffm:
        # ffmpeg nao disponivel -> retorna original. Soh loga na primeira vez.
        global _TTS_AVISO_FFMPEG
        if not globals().get('_TTS_AVISO_FFMPEG'):
            print("[TTS] ffmpeg nao encontrado - pulando atempo/silenceremove. "
                  "Instala com: brew install ffmpeg")
            globals()['_TTS_AVISO_FFMPEG'] = True
        return wav_path

    # Monta filter chain
    filtros = []
    # atempo aceita 0.5-2.0 por filter. Pra >2.0, encadeia. Pra <0.5 tambem.
    s = speed
    while s > 2.0:
        filtros.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        filtros.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) >= 0.02:
        filtros.append(f"atempo={s:.3f}")

    if trim:
        # Threshold -40dB ignora ruidos de fundo leves. stop_silence=<gap> deixa
        # um gap proporcional entre frases em vez de cortar colado.
        gap_s = max(0.05, min(1.0, gap_ms / 1000.0))
        filtros.append(
            f"silenceremove=start_periods=1:start_silence=0.03:"
            f"start_threshold=-40dB:detection=peak:"
            f"stop_periods=-1:stop_silence={gap_s:.2f}:stop_threshold=-40dB"
        )

    filter_str = ",".join(filtros) if filtros else "anull"

    out_path = wav_path + ".fast.wav"
    try:
        r = subprocess.run(
            [ffm, "-y", "-hide_banner", "-loglevel", "error",
             "-i", wav_path, "-af", filter_str, out_path],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode != 0 or not Path(out_path).exists():
            # Falhou -> retorna original
            print(f"[TTS] ffmpeg rc={r.returncode}: {r.stderr[:200]}")
            try: Path(out_path).unlink()
            except Exception: pass
            return wav_path
        # Troca: apaga original, promove acelerado
        try: Path(wav_path).unlink()
        except Exception: pass
        final = wav_path   # reusa nome original pra cleanup normal do pipeline
        Path(out_path).rename(final)
        return final
    except Exception as e:
        print(f"[TTS] ffmpeg excecao: {e}")
        try: Path(out_path).unlink()
        except Exception: pass
        return wav_path


def _sintetizar_xtts(texto: str, idioma: str) -> str:
    """POST pro servidor XTTS, salva WAV em temp e retorna path (sem tocar).
    Aplica atempo + silenceremove via ffmpeg pra acelerar fala e remover
    pausas longas - mantem o timbre (pitch-preserving).
    """
    import urllib.request
    import json as _json
    import tempfile

    body = _json.dumps({
        "text": texto,
        "language": "en" if idioma == "en" else "pt",
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{XTTS_URL}/speak",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    # timeout 150s: cobre cold-start + pre-warm do MPS (30-60s na primeira
    # sintese do dia). Depois que aquece, chunk normal leva 2-5s.
    with urllib.request.urlopen(req, timeout=150) as resp:
        audio = resp.read()

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(audio)
        raw_path = tmp.name

    # Pos-processamento: atempo + silenceremove (mantem timbre, acelera fala)
    return _acelerar_e_trimmar_wav(raw_path)


def _sintetizar_xtts_com_retry(texto: str, idioma: str, retries: int = _XTTS_SYNTH_RETRIES) -> str | None:
    """Tenta sintetizar no XTTS algumas vezes antes de desistir.

    Se o motor escolhido e XTTS, preferimos insistir nele em vez de misturar
    uma voz robotica no meio da conversa.
    """
    ultimo_erro = None
    for tentativa in range(1, max(1, retries) + 1):
        if not _xtts_online():
            ultimo_erro = RuntimeError("XTTS offline")
        else:
            try:
                return _sintetizar_xtts(texto, idioma)
            except Exception as e:
                ultimo_erro = e
        if tentativa < max(1, retries):
            time.sleep(0.5 * tentativa)
    if ultimo_erro:
        print(f"[TTS XTTS] falhou apos {retries} tentativas: {ultimo_erro}")
    return None


def sintetizar_chunk(item):
    """Escolhe motor e sintetiza 1 trecho pra arquivo. Retorna path ou None.

    Aceita:
      - tupla (idioma, texto): 'pt' -> voz_pt, 'en' -> voz_en
      - string: idioma default ('pt'). Compat retroativa.
    """
    global _xtts_avisado_offline

    if isinstance(item, tuple):
        idioma, texto = item
    else:
        idioma, texto = "pt", item

    if not texto or not texto.strip():
        return None

    engine, voz_pt = _motor_ativo()
    voz = _voz_en() if idioma == "en" else voz_pt

    try:
        if engine == "xtts":
            # XTTS e tratado como modo estrito: nao mistura com a voz robotica.
            path = _sintetizar_xtts_com_retry(texto, idioma)
            if path:
                _xtts_avisado_offline = False
                return path
            if not _xtts_avisado_offline:
                print("[TTS] XTTS indisponivel. Mantendo modo neural estrito "
                      "(sem cair pro say). Reinicie com jarvis-restart se preciso.")
                _xtts_avisado_offline = True
            return None
        elif engine == "off":
            return None
        elif engine == "say":
            return _sintetizar_say(texto, voz)
        elif engine == "piper":
            return _sintetizar_piper(texto, voz)
        else:
            print(f"[TTS ERRO] engine desconhecido: {engine}. Usando say/{CONFIG['voz_pt']}.")
            return _sintetizar_say(texto, CONFIG['voz_pt'])
    except Exception as e:
        print(f"[TTS ERRO] sintese ({engine}/{idioma}) {e}")
        # So usamos say como fallback quando o motor escolhido NAO e XTTS.
        if engine not in {"say", "xtts"}:
            try:
                return _sintetizar_say(texto, voz)
            except Exception as e2:
                print(f"[TTS ERRO] fallback say tambem falhou: {e2}")
        return None


# ========== PIPELINE DE FALA (sintese em paralelo ao playback) ==========
#
# Motivo: sintese neural (XTTS) leva 1-3s por chunk. Se esperar o chunk
# N terminar de TOCAR pra comecar a sintetizar N+1, aparece pausa audivel
# entre frases. A solucao e um pipeline produtor/consumidor:
#
#   falar() ---(idioma,texto)---> fila_fala
#   worker_sintese: consome fila_fala, gera audio, empurra pra fila_play
#   worker_play:    consome fila_play, afplay, apaga arquivo
#
# Enquanto chunk N toca, chunk N+1 ja esta sendo sintetizado em paralelo.
# Gap entre chunks ~ zero quando o playback e mais longo que a sintese
# (geralmente e: XTTS sintetiza em 2-3s um trecho de 10-15s de fala).

fila_fala = queue.Queue()   # input: (idioma, texto)
fila_play = queue.Queue()   # intermediario: paths de audio sintetizados

_fala_contador_lock = threading.Lock()
_fala_em_voo = 0  # itens ainda nao 100% tocados (sintese pendente OU playback)


def _inc_fala():
    global _fala_em_voo
    with _fala_contador_lock:
        _fala_em_voo += 1


def _dec_fala():
    global _fala_em_voo
    with _fala_contador_lock:
        if _fala_em_voo > 0:
            _fala_em_voo -= 1


def _zera_fala():
    global _fala_em_voo
    with _fala_contador_lock:
        _fala_em_voo = 0


def _fala_pendente() -> bool:
    with _fala_contador_lock:
        return _fala_em_voo > 0


def worker_sintese():
    """Produtor: consome fila_fala -> sintetiza -> empurra path em fila_play."""
    while True:
        item = fila_fala.get()
        if item is None:
            # encadeia sinal de fim pro play worker
            fila_play.put(None)
            fila_fala.task_done()
            break
        path = None
        try:
            path = sintetizar_chunk(item)
        except Exception as e:
            print(f"[TTS worker_sintese] {e}")
        finally:
            if path:
                fila_play.put(path)
            else:
                # sintese falhou -> nao vai tocar, libera o contador
                _dec_fala()
            fila_fala.task_done()


def worker_play():
    """Consumidor: toca cada path com afplay e limpa.

    Aceita 2 formatos na fila:
      - str                    : path temp, apaga depois de tocar
      - (path:str, delete:bool): se delete=False, mantem arquivo (fillers
        pre-renderizados que sao cache persistente em ~/Jarvis/cache/fillers).
    """
    while True:
        item = fila_play.get()
        if item is None:
            fila_play.task_done()
            break
        if isinstance(item, tuple):
            path, deletar = item
        else:
            path, deletar = item, True
        try:
            subprocess.run(["afplay", path], check=False, timeout=180)
        except Exception as e:
            print(f"[TTS worker_play] {e}")
        finally:
            if deletar:
                try:
                    Path(path).unlink()
                except Exception:
                    pass
            _dec_fala()
            fila_play.task_done()


thread_sintese = threading.Thread(target=worker_sintese, daemon=True)
thread_sintese.start()
thread_play = threading.Thread(target=worker_play, daemon=True)
thread_play.start()


def falar(texto_bruto: str) -> str:
    """Fala um texto. Pipeline:
       1. Limpa formatacao (markdown, listas, etc.)
       2. Segmenta por idioma (tags [en]/[pt] + heuristica)
       3. Chunka em sentencas (~400 chars) -> evita travar XTTS
       4. Cada chunk entra em fila_fala -> sintetizado em paralelo ao playback
    """
    texto = limpar_texto_para_falar(texto_bruto)
    if not texto:
        return ""
    for idioma, trecho in _segmentar_por_idioma(texto):
        for chunk in _chunkar_por_frase(trecho):
            if chunk.strip():
                _inc_fala()
                fila_fala.put((idioma, chunk))
    return texto


# ========== FILLERS DE VOZ (tapa o gap ate a 1a fala real) ==========
# Motivo: mesmo com streaming, Qwen 7B no M4 leva ~7s pra produzir a 1a
# sentenca completa. Esses 7s sao silencio - parece que Jarvis nao ouviu.
#
# Solucao: pre-renderizar uma vez (na 1a inicializacao do dia) bordoes
# curtos tipo "humm, deixa eu pensar" via XTTS, cachear em disco como .wav,
# e tocar via afplay na hora - latencia ~200ms em vez de 7000ms.
#
# No pipeline atual, um filler entra como (path, delete=False) direto em
# fila_play, pulando worker_sintese. A resposta real que vem depois fila
# naturalmente atras dele - nao tem sobreposicao de audio.
FILLERS_DIR = Path.home() / "Jarvis" / "cache" / "fillers"
FILLERS_PT = [
    "Hum, deixa eu pensar...",
    "Ok, um momento...",
    "Entendi, vou verificar...",
    "Deixa eu dar uma olhada...",
    "Certo, processando...",
]
FILLERS_EN = [
    "Hmm, let me think...",
    "Okay, one moment...",
    "Let me check that...",
    "Alright, processing...",
]


def _filler_path(idioma: str, idx: int) -> Path:
    return FILLERS_DIR / f"{idioma}_{idx:02d}.wav"


def _prerender_fillers_bg():
    """Roda em background no startup. Sintetiza cada filler que ainda nao
    existe em disco. Pro 1o uso do dia, pode levar ~30s (XTTS cold start);
    proximas execucoes encontram tudo cacheado e saltam isso.

    Nao bloqueia nada - se XTTS offline, os fillers simplesmente nao existem
    e tocar_filler vira no-op.
    """
    try:
        FILLERS_DIR.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        print(f"[fillers] nao consegui criar diretorio: {e}")
        return

    pares = (
        [("pt", i, t) for i, t in enumerate(FILLERS_PT)] +
        [("en", i, t) for i, t in enumerate(FILLERS_EN)]
    )
    # Espera XTTS aparecer (ate 60s - ele pode estar aquecendo)
    for _ in range(60):
        if _xtts_online():
            break
        time.sleep(1)
    else:
        print("[fillers] XTTS offline - pulando pre-render. "
              "Sera tentado no proximo reboot.")
        return

    for idioma, idx, texto in pares:
        out = _filler_path(idioma, idx)
        if out.exists() and out.stat().st_size > 2000:
            continue  # ja cacheado
        try:
            path_tmp = _sintetizar_xtts(texto, idioma)
            # _sintetizar_xtts ja aplica atempo/silenceremove - entao o path
            # final ja esta acelerado. Movemos pro cache.
            import shutil
            shutil.move(path_tmp, out)
            print(f"[fillers] cached {idioma}_{idx:02d}: '{texto}'")
        except Exception as e:
            print(f"[fillers] falhou {idioma}_{idx:02d}: {e}")

    print(f"[fillers] pre-render concluido em {FILLERS_DIR}")


# Sorteio "sem repetir" - guarda o ultimo indice tocado por idioma pra
# nao repetir 2x seguidas (irritante quando Jarvis fala 3x "hum..." num row).
_ultimo_filler = {"pt": -1, "en": -1}


def tocar_filler(idioma: str = "pt"):
    """Enfileira um filler aleatorio direto em fila_play (pula sintese).
    No-op se os .wav ainda nao foram pre-renderizados."""
    try:
        lista = FILLERS_PT if idioma == "pt" else FILLERS_EN
        n = len(lista)
        if n == 0:
            return
        # Escolhe random, evita repetir o anterior
        import random
        idx = random.randrange(n)
        if idx == _ultimo_filler[idioma] and n > 1:
            idx = (idx + 1) % n
        _ultimo_filler[idioma] = idx

        path = _filler_path(idioma, idx)
        if not path.exists() or path.stat().st_size < 2000:
            return  # cache vazio - sem filler hoje
        _inc_fala()
        fila_play.put((str(path), False))  # delete=False: preserva cache
    except Exception as e:
        print(f"[fillers] tocar_filler erro: {e}")


# Dispara pre-render em background logo apos a inicializacao dos workers.
# Thread daemon - nao segura o shutdown do app.
threading.Thread(target=_prerender_fillers_bg, daemon=True).start()


# ========== WHISPER (STT) ==========
WHISPER_BIN = Path.home() / "Jarvis" / "whisper.cpp" / "build" / "bin" / "whisper-cli"
WHISPER_MODELO = Path.home() / "Jarvis" / "whisper-models" / "ggml-base.bin"
TEM_WHISPER = WHISPER_BIN.exists() and WHISPER_MODELO.exists()


def gravar_e_transcrever(segundos: int = 5) -> str:
    if not TEM_WHISPER:
        return "[Whisper nao instalado]"
    wav_path = "/tmp/jarvis_input.wav"
    try:
        subprocess.run(
            ['sox', '-d', '-r', '16000', '-c', '1', '-b', '16', wav_path,
             'trim', '0', str(segundos)],
            check=True, timeout=segundos + 5,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        resultado = subprocess.run(
            [str(WHISPER_BIN), '-m', str(WHISPER_MODELO),
             '-f', wav_path, '-l', 'pt', '-nt', '--no-prints'],
            capture_output=True, text=True, timeout=30
        )
        return resultado.stdout.strip()
    except Exception as e:
        return f"[STT erro: {e}]"


# ========== LOG BUS (captura global de print/stderr) ==========
# Motivacao: Jarvis demora muito as vezes (LLM, XTTS, Playwright). A gente quer
# visibilidade do que esta rolando por baixo *sem* abrir um Terminal separado.
#
# Como funciona:
#   1. LogBus mantem um buffer circular das ultimas 500 linhas.
#   2. _TeeStream envolve stdout/stderr e espelha tudo pro LogBus alem do
#      destino original (nao quebra launchd/tail).
#   3. ExecLogTicker (canto sup. direito da janela expandida) mostra as
#      ultimas ~6 linhas scrollando, estilo terminal.
#   4. Click no ticker abre LogViewerWindow com o buffer completo.

class LogBus:
    """Buffer circular + fan-out de linhas de log."""
    def __init__(self, maxlen=500):
        self.buffer = deque(maxlen=maxlen)
        self._listeners = []
        self._lock = threading.Lock()

    def write_line(self, line: str):
        line = line.rstrip('\n\r')
        if not line.strip():
            return
        line = self._compact_line(line)
        ts = time.strftime("%H:%M:%S")
        entry = f"[{ts}] {line}"
        with self._lock:
            self.buffer.append(entry)
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(entry)
            except Exception:
                pass

    def add_listener(self, cb):
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb):
        with self._lock:
            if cb in self._listeners:
                self._listeners.remove(cb)

    def snapshot(self):
        with self._lock:
            return list(self.buffer)

    @staticmethod
    def _compact_line(line: str) -> str:
        raw = str(line or "").strip()
        if not raw:
            return raw
        if raw.startswith("[stream] 1o chunk em "):
            m = re.search(r"1o chunk em (\d+)ms", raw)
            return f"[llm] first-chunk {m.group(1)}ms" if m else "[llm] first-chunk"
        if raw.startswith("[stream] 1a sentenca emitida em "):
            m = re.search(r"1a sentenca emitida em (\d+)ms", raw)
            return f"[llm] first-speech {m.group(1)}ms" if m else "[llm] first-speech"
        if raw.startswith("[stream] fim:"):
            return raw.replace("[stream] ", "[llm] ")
        if raw.startswith("[stream] AVISO:"):
            return "[llm] stream degraded"
        if raw.startswith("[parse] "):
            return raw
        if raw.startswith("[llm_router] open-interpreter -> Ollama direto"):
            return "[llm] route ollama-local"
        if raw.startswith("[llm_router]"):
            return raw.replace("[llm_router]", "[llm]")
        if raw.startswith("[mic] entrada: "):
            return raw.replace("[mic] entrada: ", "[mic] ")
        return raw


LOG_BUS = LogBus()


class _TeeStream:
    """Espelha writes no original + alimenta o LogBus linha a linha."""
    def __init__(self, original, bus):
        self.original = original
        self.bus = bus
        self._acc = ""
        self._lock = threading.Lock()

    def write(self, data):
        try:
            self.original.write(data)
        except Exception:
            pass
        try:
            with self._lock:
                self._acc += data
                while '\n' in self._acc:
                    idx = self._acc.index('\n')
                    line = self._acc[:idx]
                    self._acc = self._acc[idx + 1:]
                    self.bus.write_line(line)
        except Exception:
            pass

    def flush(self):
        try:
            self.original.flush()
        except Exception:
            pass

    def isatty(self):
        try:
            return self.original.isatty()
        except Exception:
            return False

    @property
    def encoding(self):
        return getattr(self.original, 'encoding', 'utf-8')

    def fileno(self):
        return self.original.fileno()


# Instala os tees UMA vez (idempotente: check se ja e tee)
if not isinstance(sys.stdout, _TeeStream):
    sys.stdout = _TeeStream(sys.stdout, LOG_BUS)
if not isinstance(sys.stderr, _TeeStream):
    sys.stderr = _TeeStream(sys.stderr, LOG_BUS)


# ========== AUDIO ANALYZER (feedback visual) ==========
class AudioAnalyzer:
    def __init__(self):
        self.amplitude = 0.0
        self.running = False
        self.stream = None

    def start(self):
        if not TEM_AUDIO or self.running:
            return
        try:
            self.stream = sd.InputStream(
                samplerate=16000, channels=1, blocksize=512,
                callback=self._cb
            )
            self.stream.start()
            self.running = True
        except Exception as e:
            print(f"[Audio] {e}")
            self.running = False

    def _cb(self, indata, frames, t, status):
        try:
            rms = float(np.sqrt(np.mean(indata ** 2)))
            self.amplitude = min(1.0, rms * 15)
        except Exception:
            self.amplitude = 0.0

    def stop(self):
        if self.stream is not None:
            try:
                self.stream.stop(); self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.running = False
        self.amplitude = 0.0


# ========== ORB HUD (Canvas: particulas + ondas + core) ==========
class OrbHUD(tk.Canvas):
    """Canvas do orb HUD.

    modos:
      'full'   - janela expandida (centro no topo, raios grandes, 4 aneis)
      'gadget' - janela flutuante (centro no meio, raios pequenos, 3 aneis)
    """

    def __init__(self, parent, w, h, audio=None, modo='full', **kwargs):
        super().__init__(parent, width=w, height=h,
                         bg=CONFIG['cor_fundo'],
                         highlightthickness=0, bd=0, **kwargs)
        self.w = w
        self.h = h
        self.modo = modo
        self.cx = w // 2

        if modo == 'full':
            # Centraliza verticalmente na area recebida e escala o halo pela
            # menor dimensao - assim a animacao cresce com a janela mas nunca
            # estoura as bordas (margem de 10px em cima/laterais/baixo).
            self.cy = h // 2
            max_raio = max(40, min(w, h) // 2 - 10)
            self.raio_halo_max = max_raio
            self.raio_inicial = int(max_raio * 0.42)
            self.raio_step = int(max_raio * 0.13)
            self.n_aneis = 4
            self.n_particulas_base = 48
            self.n_ondas = 4
        else:  # gadget (janela flutuante pequena - mantem valores originais)
            self.cy = h // 2
            self.n_aneis = 3
            self.raio_inicial = 18
            self.raio_step = 10
            self.n_particulas_base = 24
            self.n_ondas = 3
            self.raio_halo_max = 58

        self.audio = audio
        self.estado = 'idle'
        self.frame = 0
        self.phase = 0.0
        self.amp = 0.0
        self.aneis = self._gerar_aneis()
        self._animar()

    def set_tamanho(self, w, h):
        """Re-escala o orb quando a janela e redimensionada. Aneis (angles
        das particulas) sao preservados - so os raios re-escalonam."""
        self.w = w
        self.h = h
        self.cx = w // 2
        self.cy = h // 2
        if self.modo == 'full':
            max_raio = max(40, min(w, h) // 2 - 10)
            self.raio_halo_max = max_raio
            self.raio_inicial = int(max_raio * 0.42)
            self.raio_step = int(max_raio * 0.13)
        try:
            self.configure(width=w, height=h)
        except Exception:
            pass

    def _gerar_aneis(self):
        aneis = []
        for ring in range(self.n_aneis):
            n = self.n_particulas_base + ring * (12 if self.modo == 'full' else 6)
            raio_base = self.raio_inicial + ring * self.raio_step
            particulas = []
            for i in range(n):
                ang = (i / n) * 2 * math.pi + random.uniform(-0.05, 0.05)
                jitter = random.uniform(-2, 2) if self.modo == 'gadget' else random.uniform(-3, 3)
                t_base = (1.0 if self.modo == 'full' else 0.7)
                tamanho = random.uniform(0.8, 1.8) * t_base if ring > 0 else random.uniform(1.2, 2.2) * t_base
                particulas.append({
                    'ang': ang,
                    'r_jitter': jitter,
                    'tamanho': tamanho,
                })
            direcao = 1 if ring % 2 == 0 else -1
            velocidade = (0.004 + ring * 0.002) * direcao
            aneis.append({
                'particulas': particulas,
                'raio_base': raio_base,
                'velocidade': velocidade,
            })
        return aneis

    def set_estado(self, estado):
        self.estado = estado

    def _animar(self):
        try:
            self.delete('orb')
        except tk.TclError:
            return

        self.frame += 1
        self.phase += 0.04

        amp_raw = self.audio.amplitude if (self.audio and self.audio.running) else 0.0
        self.amp = self.amp * 0.75 + amp_raw * 0.25

        breath = math.sin(self.phase * 0.8) * 0.05 + 1.0
        cor_base = self._cor_por_estado()

        self._desenhar_glow(cor_base, breath)
        self._desenhar_ondas(cor_base)
        self._desenhar_aneis(cor_base, breath)
        self._desenhar_core(cor_base, breath)

        self.after(int(1000 / CONFIG['orb_fps']), self._animar)

    def _cor_por_estado(self):
        mapa = {
            'idle':     CONFIG['cor_orb_base'],
            'ouvindo':  CONFIG['cor_orb_accent'],
            'pensando': '#ffaa00',
            'falando':  '#00ffb0',
            'erro':     CONFIG['cor_erro'],
        }
        return mapa.get(self.estado, CONFIG['cor_orb_base'])

    def _desenhar_glow(self, cor, breath):
        r_max = self.raio_halo_max * breath * (1 + self.amp * 0.3)
        for i in range(6):
            t = i / 6.0
            r = r_max * (0.5 + t * 0.6)
            fator = 0.12 * (1 - t)
            self.create_oval(self.cx - r, self.cy - r,
                             self.cx + r, self.cy + r,
                             outline=self._tint(cor, fator), width=1, tags='orb')

    def _desenhar_ondas(self, cor):
        for i in range(self.n_ondas):
            t = (self.frame * 0.012 + i * (1.0 / self.n_ondas)) % 1.0
            r = self.raio_inicial * 0.6 + t * (self.raio_halo_max * 0.85)
            fator = max(0, (1.0 - t) * 0.55)
            self.create_oval(self.cx - r, self.cy - r,
                             self.cx + r, self.cy + r,
                             outline=self._tint(cor, fator),
                             width=1, tags='orb')

    def _desenhar_aneis(self, cor, breath):
        amp_fator = 1.0 + self.amp * 0.7
        amplitude_onda = 4 if self.modo == 'full' else 1.8
        for idx, anel in enumerate(self.aneis):
            raio_base = anel['raio_base'] * breath * amp_fator
            vel = anel['velocidade']
            for p in anel['particulas']:
                p['ang'] += vel
                onda = math.sin(p['ang'] * 3 + self.frame * 0.08 + idx) * amplitude_onda
                r = raio_base + p['r_jitter'] + onda
                px = self.cx + r * math.cos(p['ang'])
                py = self.cy + r * math.sin(p['ang'])
                brilho_ang = (math.sin(p['ang'] * 2 + self.frame * 0.05) + 1) / 2
                fator = (0.6 + brilho_ang * 0.4) * (1.0 - idx * 0.12)
                cor_p = self._tint(cor, fator)
                t = p['tamanho']
                self.create_oval(px - t, py - t, px + t, py + t,
                                 fill=cor_p, outline='', tags='orb')

    def _desenhar_core(self, cor, breath):
        if self.modo == 'full':
            # Camadas escalonadas pelo halo_max (antes eram fixas em 26/21/16/11
            # calibradas pra halo=170, quebravam quando a janela crescia).
            base = self.raio_halo_max / 170.0
            camadas = [(26 * base, 0.18), (21 * base, 0.32),
                       (16 * base, 0.48), (11 * base, 0.7)]
            r_core = (5 + self.amp * 3) * base
        else:
            camadas = [(10, 0.2), (8, 0.38), (6, 0.55), (4, 0.75)]
            r_core = 2.5 + self.amp * 2
        for r_base, f in camadas:
            r = r_base * breath
            self.create_oval(self.cx - r, self.cy - r,
                             self.cx + r, self.cy + r,
                             fill=self._tint(cor, f), outline='', tags='orb')
        r_core *= breath
        self.create_oval(self.cx - r_core, self.cy - r_core,
                         self.cx + r_core, self.cy + r_core,
                         fill='#ffffff', outline='', tags='orb')

    def _tint(self, hex_cor, fator):
        fator = max(0.0, min(1.0, fator))
        hex_cor = hex_cor.lstrip('#')
        r = int(int(hex_cor[0:2], 16) * fator)
        g = int(int(hex_cor[2:4], 16) * fator)
        b = int(int(hex_cor[4:6], 16) * fator)
        return f'#{r:02x}{g:02x}{b:02x}'


# ========== EXEC LOG TICKER (canto sup. direito, animacao tipo terminal) ==========
# Visualmente: pequeno painel no canto superior direito da janela expandida.
# Mostra as ultimas 6 linhas do LogBus em fonte monospace 9pt, com fade
# vertical (linhas antigas mais fracas). Clicavel -> abre LogViewerWindow.
class ExecLogTicker(tk.Canvas):
    FONT = (FONT_FAMILY_MONO, 7)
    LINHAS_VISIVEIS = 6
    LINE_H = 10

    def __init__(self, parent, w, h, on_click=None):
        super().__init__(parent, width=w, height=h,
                         bg=CONFIG['cor_fundo'],
                         highlightthickness=0, bd=0, cursor="hand2")
        self.w = w
        self.h = h
        self.on_click = on_click
        self.configure(bg=CONFIG['cor_fundo'])
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self._hovering = False
        self._atualizar()

    def _click(self, _evt):
        if callable(self.on_click):
            try:
                self.on_click()
            except Exception:
                pass

    def _hover(self, on):
        self._hovering = on

    def _truncar(self, txt, max_chars):
        if len(txt) <= max_chars:
            return txt
        return txt[:max_chars - 1] + "…"

    def _atualizar(self):
        try:
            self.delete("tick")
            linhas = LOG_BUS.snapshot()[-self.LINHAS_VISIVEIS:]
            if not linhas:
                linhas = ["[Jarvis] aguardando eventos..."]

            # Cabecalho (clique pra abrir)
            header = "▲ logs  (click)" if self._hovering else "▼ exec log"
            self.create_text(
                self.w - 4, 2, text=header, anchor="ne",
                font=(FONT_FAMILY_MONO, 7, "bold"),
                fill=CONFIG['cor_orb_base'] if self._hovering
                     else CONFIG['cor_texto_dim'],
                tags="tick",
            )

            # Linhas (mais recente embaixo, fade pra cima)
            # max de chars: ~(w-10)/6 (aprox 6px por char em Roboto Mono 9)
            max_chars = max(10, (self.w - 12) // 6)
            n = len(linhas)
            base_y = 14
            for i, linha in enumerate(linhas):
                # t=0 linha mais nova (verde), t=1 mais antiga (fade)
                dist = n - 1 - i
                t = dist / max(1, n - 1) * 0.75
                cor = self._interp_color(CONFIG['cor_jarvis'],
                                         CONFIG['cor_fundo'], t)
                y = base_y + i * self.LINE_H
                if y + self.LINE_H > self.h:
                    break
                texto = self._truncar(linha, max_chars)
                self.create_text(6, y, text=texto, anchor="nw",
                                 font=self.FONT, fill=cor, tags="tick")
        except tk.TclError:
            return
        # ~3 fps suficiente (nao precisa frenetico)
        self.after(350, self._atualizar)

    @staticmethod
    def _interp_color(fg_hex, bg_hex, t):
        t = max(0.0, min(1.0, t))
        fr = int(fg_hex[1:3], 16); fg_ = int(fg_hex[3:5], 16); fb = int(fg_hex[5:7], 16)
        br = int(bg_hex[1:3], 16); bgn = int(bg_hex[3:5], 16); bb = int(bg_hex[5:7], 16)
        r = int(fr + (br - fr) * t)
        g = int(fg_ + (bgn - fg_) * t)
        b = int(fb + (bb - fb) * t)
        return f"#{r:02x}{g:02x}{b:02x}"


# ========== LOG VIEWER WINDOW (janela separada com o log completo) ==========
class LogViewerWindow(ctk.CTkToplevel):
    """Janela expansivel com o log completo do Jarvis.
    Auto-refresh: re-le o LogBus a cada 400ms enquanto visivel.
    Usada pra investigar por que o Jarvis demora quando esta 'pensando'.
    """
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.title("JARVIS · execution log")
        self.geometry("880x520")
        self.minsize(520, 320)
        self.configure(fg_color="#000807")
        self.protocol("WM_DELETE_WINDOW", self.esconder)
        self.bind("<Escape>", lambda e: self.esconder())
        try:
            self.attributes("-alpha", 0.95)
        except Exception:
            pass

        # Header
        header = tk.Frame(self, bg="#000807", bd=0, highlightthickness=0)
        header.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(header, text="J A R V I S   ·   E X E C   L O G",
                 font=(FONT_FAMILY, 11, "bold"),
                 fg=CONFIG['cor_orb_base'], bg="#000807").pack(side="left")
        self.btn_clear = tk.Label(
            header, text="clear",
            font=(FONT_FAMILY, 10), cursor="hand2",
            fg=CONFIG['cor_texto_dim'], bg="#000807",
        )
        self.btn_clear.pack(side="right", padx=(8, 0))
        self.btn_clear.bind("<Button-1>", lambda e: self.limpar())

        self.btn_pause = tk.Label(
            header, text="pause",
            font=(FONT_FAMILY, 10), cursor="hand2",
            fg=CONFIG['cor_texto_dim'], bg="#000807",
        )
        self.btn_pause.pack(side="right", padx=(8, 0))
        self.btn_pause.bind("<Button-1>", lambda e: self._toggle_pause())

        # Corpo: tk.Text estilo terminal matrix
        body = tk.Frame(self, bg="#000807", bd=0, highlightthickness=0)
        body.pack(fill="both", expand=True, padx=12, pady=(4, 12))

        self.txt = tk.Text(
            body,
            font=(FONT_FAMILY_MONO, 11),
            bg="#000807",
            fg=CONFIG['cor_jarvis'],
            bd=0,
            highlightthickness=0,
            wrap="none",
            padx=10, pady=8,
            insertbackground="#000807",
            selectbackground=CONFIG['cor_borda_chat'],
        )
        self.txt.tag_config("err", foreground=CONFIG['cor_erro'])
        self.txt.tag_config("warn", foreground="#ffaa00")
        self.txt.tag_config("ok", foreground=CONFIG['cor_orb_base'])
        self.txt.configure(state="disabled")

        scroll = tk.Scrollbar(body, command=self.txt.yview,
                              bg="#000807", troughcolor="#000807",
                              activebackground=CONFIG['cor_borda_chat'],
                              width=6, bd=0, highlightthickness=0)
        self.txt.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)

        self._paused = False
        self._last_count = 0
        self.visible = False
        self.withdraw()

    def _toggle_pause(self):
        self._paused = not self._paused
        self.btn_pause.configure(
            text="resume" if self._paused else "pause",
            fg=CONFIG['cor_orb_base'] if self._paused else CONFIG['cor_texto_dim'],
        )

    def limpar(self):
        """Limpa o display E o buffer global."""
        try:
            LOG_BUS.buffer.clear()
        except Exception:
            pass
        try:
            self.txt.configure(state="normal")
            self.txt.delete("1.0", "end")
            self.txt.configure(state="disabled")
            self._last_count = 0
        except tk.TclError:
            pass

    def mostrar(self):
        if self.visible:
            self.lift(); self.focus_force()
            return
        self.deiconify()
        self.visible = True
        self.lift(); self.focus_force()
        self._refresh()

    def esconder(self):
        self.withdraw()
        self.visible = False

    def _tag_por_linha(self, linha):
        l = linha.lower()
        if "erro" in l or "error" in l or "traceback" in l or "[stt erro" in l:
            return "err"
        if "warn" in l or "alert" in l or "timeout" in l:
            return "warn"
        if "ok" in l or "concluido" in l or "pronto" in l:
            return "ok"
        return None

    def _refresh(self):
        if not self.visible:
            return
        if self._paused:
            self.after(400, self._refresh)
            return
        try:
            snap = LOG_BUS.snapshot()
            novas = snap[self._last_count:]
            if novas:
                self.txt.configure(state="normal")
                for linha in novas:
                    tag = self._tag_por_linha(linha)
                    if tag:
                        self.txt.insert("end", linha + "\n", (tag,))
                    else:
                        self.txt.insert("end", linha + "\n")
                self.txt.see("end")
                self.txt.configure(state="disabled")
                self._last_count = len(snap)
            elif len(snap) < self._last_count:
                # buffer foi limpo/truncado externamente
                self.txt.configure(state="normal")
                self.txt.delete("1.0", "end")
                for linha in snap:
                    tag = self._tag_por_linha(linha)
                    if tag:
                        self.txt.insert("end", linha + "\n", (tag,))
                    else:
                        self.txt.insert("end", linha + "\n")
                self.txt.see("end")
                self.txt.configure(state="disabled")
                self._last_count = len(snap)
        except tk.TclError:
            return
        self.after(400, self._refresh)


# ========== ORB GADGET (janela flutuante sempre visivel) ==========
class OrbGadget(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__()
        self.app = app
        size = CONFIG['gadget_size']
        self.overrideredirect(True)
        self.attributes('-topmost', True)
        try:
            self.attributes('-alpha', CONFIG['gadget_alpha'])
        except Exception:
            pass
        self.configure(fg_color=CONFIG['cor_fundo'])
        self.geometry(f"{size}x{size}")

        # Restaura posicao salva, ou canto inferior-direito
        self.update_idletasks()
        x, y = self._carregar_posicao()
        self.geometry(f"+{x}+{y}")

        # Orb canvas em modo 'gadget'
        self.orb = OrbHUD(self, size, size, audio=app.audio, modo='gadget')
        self.orb.pack(fill='both', expand=True)

        # Eventos de clique/drag
        self._drag = {'x': 0, 'y': 0, 'moved': False, 'sx': 0, 'sy': 0}
        self.orb.bind('<Button-1>', self._on_press)
        self.orb.bind('<B1-Motion>', self._on_drag)
        self.orb.bind('<ButtonRelease-1>', self._on_release)
        # Right-click = menu
        self.orb.bind('<Button-2>', self._on_right)
        self.orb.bind('<Button-3>', self._on_right)

    # ---- posicao persistida ----
    def _carregar_posicao(self):
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        size = CONFIG['gadget_size']
        default_x = sw - size - CONFIG['gadget_margin_x']
        default_y = sh - size - CONFIG['gadget_margin_y']
        try:
            with open(CONFIG['pos_file'], 'r') as f:
                pos = json.load(f)
            x = int(pos.get('x', default_x))
            y = int(pos.get('y', default_y))
            # Clampa dentro da tela
            x = max(0, min(sw - size, x))
            y = max(0, min(sh - size, y))
            return x, y
        except Exception:
            return default_x, default_y

    def _salvar_posicao(self):
        try:
            Path(CONFIG['pos_file']).parent.mkdir(parents=True, exist_ok=True)
            with open(CONFIG['pos_file'], 'w') as f:
                json.dump({'x': self.winfo_x(), 'y': self.winfo_y()}, f)
        except Exception as e:
            print(f"[orb pos save] {e}")

    # ---- mouse ----
    def _on_press(self, e):
        self._drag = {
            'x': e.x_root, 'y': e.y_root,
            'sx': self.winfo_x(), 'sy': self.winfo_y(),
            'moved': False,
        }

    def _on_drag(self, e):
        dx = e.x_root - self._drag['x']
        dy = e.y_root - self._drag['y']
        if abs(dx) > 4 or abs(dy) > 4:
            self._drag['moved'] = True
        nx = self._drag['sx'] + dx
        ny = self._drag['sy'] + dy
        self.geometry(f"+{nx}+{ny}")

    def _on_release(self, e):
        if self._drag['moved']:
            self._salvar_posicao()
        else:
            self.app.toggle_chat()

    def _on_right(self, e):
        menu = tk.Menu(self, tearoff=0, bg=CONFIG['cor_fundo_chat'],
                       fg=CONFIG['cor_texto'], activebackground=CONFIG['cor_borda_chat'],
                       activeforeground='#000')
        menu.add_command(label="Abrir chat", command=self.app.abrir_chat)
        menu.add_command(label="Abrir monitor", command=self.app.show_monitor_window)
        menu.add_command(label="Ouvir (mic)", command=self.app.mic_rapido)
        modos = tk.Menu(menu, tearoff=0, bg=CONFIG['cor_fundo_chat'],
                        fg=CONFIG['cor_texto'], activebackground=CONFIG['cor_borda_chat'],
                        activeforeground='#000')
        for mode_value in ("observe", "research", "draft", "execute", "admin"):
            modos.add_command(
                label=f"Modo: {mode_value}",
                command=lambda mv=mode_value: self.app.set_operation_mode(mv),
            )
        menu.add_cascade(label="Modos", menu=modos)
        menu.add_separator()
        menu.add_command(label="Esconder gadget", command=self.withdraw)
        menu.add_command(label="Sair do Jarvis", command=self.app.sair)
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def set_estado(self, estado):
        self.orb.set_estado(estado)


# ========== JANELA EXPANDIDA (chat modo minimalista-futurista) ==========
# Layout quadrado, janela transparente, sem bordas delimitando areas.
#
#   +-------------------------------------+
#   |                                     |
#   |         ANIMACAO DE VOZ (orb)       |   <- 60% do topo
#   |        (particulas ciano/verde)     |
#   |                                     |
#   +  - - - - - - - - - - - - - - - - -  +
#   |  (historico da conversa, fade pra   |   <- historico
#   |   cima - msgs antigas somem no orb) |      (sem borda)
#   |  ◆ ultima resposta                  |
#   +-------------------------------------+
#   |  [ input minimalista ]   [↑] [🎤]   |   <- rodape (72px)
#   +-------------------------------------+
#
# Botao Enviar (↑) vira Stop (■) enquanto Jarvis pensa/fala/ouve.
# Botao Mic sempre visivel; cor indica estado (off/on/gravando).


class _Tooltip:
    """Tooltip leve pra qualquer widget Tk. Aparece no hover (500ms delay)
    e some quando o mouse sai. Usado no mic_btn pra mostrar o nome do
    dispositivo de input ativo (AirPods, MacBook, etc).
    """
    def __init__(self, widget, text=""):
        self.widget = widget
        self.text = text
        self._tip = None
        self._after_id = None
        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")

    def set_text(self, text):
        self.text = text
        # Se estiver visivel, atualiza na hora
        if self._tip is not None:
            try:
                self._draw_tip_canvas(self._tip)
            except Exception:
                pass

    def _wrap_text(self, text: str, max_chars: int = 34) -> list[str]:
        words = str(text or "").replace("\r", "\n").split()
        lines = []
        current = ""
        for word in words:
            candidate = word if not current else f"{current} {word}"
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines or [""]

    def _draw_tip_canvas(self, tip):
        for child in tip.winfo_children():
            child.destroy()
        lines = self._wrap_text(self.text)
        width = 190
        line_h = 10
        height = max(22, 10 + len(lines) * line_h)
        canvas = tk.Canvas(
            tip,
            width=width,
            height=height,
            bg="#07120f",
            bd=0,
            highlightthickness=0,
        )
        canvas.pack()
        canvas.create_rectangle(
            0, 0, width - 1, height - 1,
            fill="#07120f",
            outline="#163a31",
            width=1,
        )
        y = 7
        for line in lines:
            canvas.create_text(
                8, y,
                text=line,
                anchor="nw",
                fill=CONFIG['cor_orb_base'],
                font=(FONT_FAMILY_MONO, 6, "bold"),
            )
            y += line_h

    def _on_enter(self, _evt):
        self._cancel_pending()
        self._after_id = self.widget.after(500, self._show)

    def _on_leave(self, _evt):
        self._cancel_pending()
        self._hide()

    def _cancel_pending(self):
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self):
        if self._tip is not None or not self.text:
            return
        try:
            x = self.widget.winfo_rootx()
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            tip = tk.Toplevel(self.widget)
            tip.wm_overrideredirect(True)
            tip.configure(bg="#07120f", highlightthickness=0, bd=0)
            try:
                tip.attributes("-topmost", True)
            except Exception:
                pass
            tip.wm_geometry(f"+{x}+{y}")
            self._tip = tip
            self._draw_tip_canvas(tip)
        except Exception:
            self._tip = None

    def _hide(self):
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


class RoundedPanel(tk.Canvas):
    """Painel arredondado simples para dar acabamento ao composer inferior."""

    def __init__(self, parent, *, fill="#07120f", outline="#14332c", radius=18):
        super().__init__(parent, bg=CONFIG['cor_fundo'], highlightthickness=0, bd=0)
        self._fill = fill
        self._outline = outline
        self._radius = radius
        self.bind("<Configure>", lambda e: self._redraw())

    def configure_style(self, *, fill=None, outline=None):
        if fill is not None:
            self._fill = fill
        if outline is not None:
            self._outline = outline
        self._redraw()

    def _rounded_rect(self, x1, y1, x2, y2, r):
        return [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]

    def _redraw(self):
        self.delete("all")
        w = max(20, self.winfo_width())
        h = max(20, self.winfo_height())
        r = min(self._radius, w // 2, h // 2)
        pts = self._rounded_rect(2, 2, w - 2, h - 2, r)
        self.create_polygon(
            pts,
            smooth=True,
            splinesteps=24,
            fill=self._fill,
            outline=self._outline,
            width=1,
        )


class MicIcon(tk.Canvas):
    """Icone de microfone desenhado via primitivas (capsula + arco U + haste).
    Diferente de um emoji 🎤, este respeita a cor passada - entao combina 100%
    com o estilo line-art da setinha ↑ do botao send. Cor trocavel em runtime
    pra alternar entre estado 'on' (neon) e 'rec' (vermelho).
    """
    def __init__(self, parent, size=22, color="#1de9b6", bg="#000000"):
        super().__init__(parent, width=size, height=size,
                         bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._size = size
        self._color = color
        self._desenhar()

    def set_color(self, color):
        if color == self._color:
            return
        self._color = color
        self._desenhar()

    def _desenhar(self):
        self.delete("all")
        s = self._size
        c = self._color
        cx = s / 2
        # ---- Capsula (corpo do mic) ----
        # Largura ~32% e altura ~48% do canvas. Cantos perfeitamente
        # arredondados via 2 ovais nas pontas + retangulo no meio.
        w = s * 0.32
        h = s * 0.48
        top = s * 0.12
        left  = cx - w / 2
        right = cx + w / 2
        bot = top + h
        self.create_oval(left, top, right, top + w, fill=c, outline="")
        self.create_oval(left, bot - w, right, bot, fill=c, outline="")
        self.create_rectangle(left, top + w / 2, right, bot - w / 2,
                              fill=c, outline="")
        # ---- Arco em U embaixo da capsula ----
        # Meia-circunferencia aberta pra cima. start=180, extent=180 = metade
        # inferior do circulo. Traço mais grosso pra parecer um stroke.
        line_w = max(2, int(s / 11))
        arc_half = s * 0.28
        arc_top = bot - s * 0.05
        arc_bot = bot + s * 0.28
        self.create_arc(cx - arc_half, arc_top, cx + arc_half, arc_bot,
                        start=180, extent=180,
                        style="arc", outline=c, width=line_w)
        # ---- Haste vertical (base do mic) ----
        stand_top = arc_bot - line_w / 2
        stand_bot = s * 0.98
        self.create_line(cx, stand_top, cx, stand_bot,
                         fill=c, width=line_w)


class MarqueeLabel(tk.Canvas):
    """Label de uma linha com scroll horizontal quando o texto nao cabe."""

    def __init__(self, parent, *, font, fg, bg, height=18, padx=0, speed=2):
        super().__init__(
            parent,
            bg=bg,
            height=height,
            highlightthickness=0,
            bd=0,
        )
        self._font = font
        self._fg = fg
        self._bg = bg
        self._padx = padx
        self._speed = speed
        self._text = ""
        self._text_id = None
        self._measure = tk.Label(self, text="", font=font, bg=bg, fg=fg)
        self._scroll_after = None
        self._offset = 0
        self._needs_scroll = False
        self._text_width = 0
        self.bind("<Configure>", lambda e: self._render())

    def configure_style(self, *, fg=None, bg=None):
        if fg is not None:
            self._fg = fg
        if bg is not None:
            self._bg = bg
            super().configure(bg=bg)
            self._measure.configure(bg=bg)
        self._measure.configure(fg=self._fg)
        self._render()

    def set_text(self, text: str):
        self._text = str(text or "").replace("\n", "  •  ")
        self._offset = 0
        self._render()

    def _cancel_scroll(self):
        if self._scroll_after is not None:
            try:
                self.after_cancel(self._scroll_after)
            except Exception:
                pass
            self._scroll_after = None

    def _render(self):
        self._cancel_scroll()
        self.delete("all")
        self._measure.configure(text=self._text)
        self._measure.update_idletasks()
        canvas_w = max(40, self.winfo_width())
        canvas_h = max(12, self.winfo_height())
        text_w = max(1, self._measure.winfo_reqwidth())
        self._text_width = text_w
        y = canvas_h // 2
        self._needs_scroll = text_w + self._padx * 2 > canvas_w
        if self._needs_scroll:
            self._draw_continuous(y)
        else:
            self._text_id = self.create_text(
                self._padx + 2,
                y,
                text=self._text,
                anchor="w",
                font=self._font,
                fill=self._fg,
            )
        if self._needs_scroll:
            self._scroll_after = self.after(60, self._scroll_tick)

    def _draw_continuous(self, y: int):
        canvas_w = max(40, self.winfo_width())
        text_w = max(1, self._text_width)
        gap = 18
        start_x = self._padx + 2 - self._offset
        x = start_x
        while x < canvas_w + gap:
            self.create_text(
                x,
                y,
                text=self._text,
                anchor="w",
                font=self._font,
                fill=self._fg,
            )
            x += text_w + gap

    def _scroll_tick(self):
        self._scroll_after = None
        if not self._needs_scroll:
            return
        text_w = max(1, self._text_width)
        gap = 18
        cycle = max(1, text_w + gap)
        self._offset = (self._offset + self._speed) % cycle
        self.delete("all")
        y = max(10, self.winfo_height()) // 2
        self._draw_continuous(y)
        self._scroll_after = self.after(60, self._scroll_tick)


class PillButton(tk.Frame):
    """Botao pill com icone leve e estado visual para send/mic/cam."""

    def __init__(self, parent, label: str, *, command=None, width=78, icon="dot", prominent=False):
        super().__init__(parent, bg="#07120f", bd=0, highlightthickness=0, cursor="hand2")
        self.command = command
        self._label = label
        self._icon = icon
        self._prominent = prominent
        self._state = "off"
        self._detail = "OFF"
        self._bg_fill = "transparent"
        self._outline = ""
        self._fg = CONFIG['cor_texto_dim']

        self.canvas = tk.Canvas(self, bg="#07120f", highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._on_click, add="+")
        self.bind("<Button-1>", self._on_click, add="+")
        self.bind("<Configure>", lambda e: self._render())
        self.set_state("off")

    def _on_click(self, _evt):
        if callable(self.command):
            self.command()

    def _rounded_rect(self, x1, y1, x2, y2, r):
        return [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]

    def _draw_send_icon(self, x, y, color):
        self.canvas.create_line(x, y + 8, x + 9, y + 4, fill=color, width=2, capstyle="round")
        self.canvas.create_line(x + 9, y + 4, x + 4, y, fill=color, width=2, capstyle="round")
        self.canvas.create_line(x + 9, y + 4, x + 4, y + 8, fill=color, width=2, capstyle="round")

    def _draw_mic_icon(self, x, y, color):
        # Icone inspirado no SF Symbols: fino, pequeno, centralizado.
        self.canvas.create_oval(x + 5, y + 1, x + 11, y + 11,
                                outline=color, width=1)
        self.canvas.create_line(x + 8, y + 11, x + 8, y + 16,
                                fill=color, width=1, capstyle="round")
        self.canvas.create_arc(x + 2, y + 7, x + 14, y + 18,
                               start=200, extent=140, style="arc",
                               outline=color, width=1)
        self.canvas.create_line(x + 5, y + 18, x + 11, y + 18,
                                fill=color, width=1, capstyle="round")

    def _draw_cam_icon(self, x, y, color):
        # Camera compacta com cantos arredondados simulados por arc/linhas.
        self.canvas.create_arc(x + 2, y + 5, x + 6, y + 9,
                               start=90, extent=90, outline=color, width=1)
        self.canvas.create_arc(x + 2, y + 11, x + 6, y + 15,
                               start=180, extent=90, outline=color, width=1)
        self.canvas.create_arc(x + 10, y + 5, x + 14, y + 9,
                               start=0, extent=90, outline=color, width=1)
        self.canvas.create_arc(x + 10, y + 11, x + 14, y + 15,
                               start=270, extent=90, outline=color, width=1)
        self.canvas.create_line(x + 4, y + 5, x + 12, y + 5,
                                fill=color, width=1, capstyle="round")
        self.canvas.create_line(x + 4, y + 15, x + 12, y + 15,
                                fill=color, width=1, capstyle="round")
        self.canvas.create_line(x + 2, y + 7, x + 2, y + 13,
                                fill=color, width=1, capstyle="round")
        self.canvas.create_line(x + 14, y + 7, x + 14, y + 13,
                                fill=color, width=1, capstyle="round")
        self.canvas.create_oval(x + 6, y + 8, x + 10, y + 12,
                                outline=color, width=1)
        self.canvas.create_line(x + 5, y + 4, x + 7, y + 2,
                                fill=color, width=1, capstyle="round")
        self.canvas.create_line(x + 11, y + 4, x + 13, y + 2,
                                fill=color, width=1, capstyle="round")

    def _draw_icon(self, x, y, color, missing=False):
        if self._icon == "send":
            self._draw_send_icon(x, y, color)
        elif self._icon == "mic":
            self._draw_mic_icon(x, y, color)
        elif self._icon == "cam":
            self._draw_cam_icon(x, y, color)
        elif self._icon == "terminal":
            self.canvas.create_text(x + 8, y + 8, text=">_", fill=color, font=(FONT_FAMILY_MONO, 10, "bold"))
        elif self._icon == "power":
            self.canvas.create_arc(x, y, x + 16, y + 16, start=40, extent=280,
                                   style="arc", outline=color, width=2)
            self.canvas.create_line(x + 8, y - 1, x + 8, y + 7, fill=color, width=2, capstyle="round")
        if missing:
            self.canvas.create_line(x + 1, y + 18, x + 17, y + 2,
                                    fill="#7b8581", width=1, capstyle="round")

    def _render(self):
        self.canvas.delete("all")
        w = max(26, self.winfo_width())
        h = max(26, self.winfo_height())

        if self._prominent:
            r = min(w, h) // 2 - 2
            cx, cy = w // 2, h // 2
            fill = "#f2f4ef" if self._state not in {"busy", "stop"} else "#ffaa00"
            arrow = "#111815" if self._state not in {"busy", "stop"} else "#120c04"
            self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                    fill=fill, outline="", width=0)
            if self._state in {"busy", "stop"}:
                s = 8
                self.canvas.create_rectangle(cx - s // 2, cy - s // 2,
                                             cx + s // 2, cy + s // 2,
                                             fill=arrow, outline="")
            else:
                self.canvas.create_line(cx, cy + 8, cx, cy - 7,
                                        fill=arrow, width=2, capstyle="round")
                self.canvas.create_line(cx, cy - 7, cx - 6, cy - 1,
                                        fill=arrow, width=2, capstyle="round")
                self.canvas.create_line(cx, cy - 7, cx + 6, cy - 1,
                                        fill=arrow, width=2, capstyle="round")
            return

        icon_x = max(4, (w - 16) // 2)
        icon_y = max(5, (h - 16) // 2)
        missing = self._state in {"missing", "disabled"} and self._icon in {"mic", "cam"}
        self._draw_icon(icon_x, icon_y, self._fg, missing=missing)
        if self._state in {"on", "rec", "recording"}:
            self.canvas.create_oval(3, h // 2 - 3, 9, h // 2 + 3,
                                    fill=CONFIG['cor_orb_base'], outline="")

    def set_state(self, state: str, detail: str = ""):
        state_l = state.lower().strip()
        if state_l in {"ready", "connected"}:
            self._fg = "#8b9895"
            self._bg_fill = "transparent"
            self._outline = ""
            detail_text = detail or "READY"
        elif state_l in {"on", "enabled"}:
            self._fg = "#c7d3cf"
            self._bg_fill = "transparent"
            self._outline = ""
            detail_text = detail or "ON"
        elif state_l in {"rec", "recording"}:
            self._fg = "#c7d3cf"
            self._bg_fill = "transparent"
            self._outline = ""
            detail_text = detail or "REC"
        elif state_l in {"busy", "stop"}:
            self._fg = "#111815"
            self._bg_fill = "transparent"
            self._outline = ""
            detail_text = detail or state.upper()
        elif state_l in {"missing", "disabled"}:
            self._fg = "#66706d"
            self._bg_fill = "transparent"
            self._outline = ""
            detail_text = detail or "OFF"
        else:
            self._fg = "#747d7a"
            self._bg_fill = "transparent"
            self._outline = ""
            detail_text = detail or "OFF"
        self._state = state_l
        self._detail = detail_text
        self._render()


class StatusCard(tk.Frame):
    """Card compacto para estado operacional no topo da janela."""

    def __init__(self, parent, title: str, accent: str):
        super().__init__(parent, bg="#03100d", bd=1, highlightthickness=0)
        self._accent = accent
        self.configure(highlightbackground="#0a1e1a", highlightcolor="#0a1e1a")
        self.title_lbl = MarqueeLabel(self, font=(FONT_FAMILY_MONO, 8, "bold"), fg=accent, bg="#03100d", height=16, padx=2)
        self.title_lbl.pack(fill="x", padx=8, pady=(6, 2))
        self.main_lbl = MarqueeLabel(self, font=(FONT_FAMILY_MONO, 11, "bold"), fg=CONFIG['cor_texto'], bg="#03100d", height=20, padx=2)
        self.main_lbl.pack(fill="x", padx=8, pady=(0, 2))
        self.sub_lbl = MarqueeLabel(self, font=(FONT_FAMILY, 8), fg=CONFIG['cor_texto_dim'], bg="#03100d", height=16, padx=2)
        self.sub_lbl.pack(fill="x", padx=8, pady=(0, 7))
        self.title_lbl.set_text(title)

    def update_content(self, main: str, sub: str, accent: str | None = None):
        if accent:
            self.title_lbl.configure_style(fg=accent)
        self.main_lbl.set_text(main)
        self.sub_lbl.set_text(sub)


class SystemStatsBadge(tk.Frame):
    """Mini gadget com CPU, memoria e carga de processamento."""

    def __init__(self, parent):
        super().__init__(parent, bg="#04110d", bd=1, highlightthickness=0)
        self.configure(highlightbackground="#0a1e1a", highlightcolor="#0a1e1a")
        self.lbl = MarqueeLabel(self, font=(FONT_FAMILY_MONO, 8, "bold"), fg=CONFIG['cor_orb_base'], bg="#04110d", height=22, padx=4)
        self.lbl.pack(fill="both", expand=True, padx=4, pady=2)
        self.lbl.set_text("CPU --  MEM --  LOAD --")

    def update_metrics(self, cpu: str, mem: str, load: str, accent: str | None = None):
        if accent:
            self.lbl.configure_style(fg=accent)
        self.lbl.set_text(f"CPU {cpu}  MEM {mem}  LOAD {load}")


class MonitorCard(tk.Frame):
    """Preview compacto do monitor visual do Jarvis."""

    def __init__(self, parent, title: str, accent: str):
        super().__init__(parent, bg="#03100d", bd=1, highlightthickness=0)
        self.configure(highlightbackground="#0a1e1a", highlightcolor="#0a1e1a")
        self._accent = accent
        self._photo = None
        self._image_path = None

        self.title_lbl = MarqueeLabel(self, font=(FONT_FAMILY_MONO, 8, "bold"), fg=accent, bg="#03100d", height=16, padx=2)
        self.title_lbl.pack(fill="x", padx=8, pady=(6, 3))
        self.title_lbl.set_text(title)

        self.image_lbl = tk.Label(
            self,
            text="Sem frame",
            font=(FONT_FAMILY_MONO, 9),
            fg=CONFIG['cor_texto_dim'],
            bg="#020907",
            anchor="center",
            justify="center",
            bd=0,
            highlightthickness=0,
        )
        self.image_lbl.pack(fill="both", expand=True, padx=8, pady=(0, 4))

        self.sub_lbl = MarqueeLabel(self, font=(FONT_FAMILY, 8), fg=CONFIG['cor_texto_dim'], bg="#03100d", height=16, padx=2)
        self.sub_lbl.pack(fill="x", padx=8, pady=(0, 7))
        self.sub_lbl.set_text("Clique para ampliar")

        self.bind("<Configure>", lambda e: self._rerender())

    def _render_image(self, path: str):
        if not TEM_PIL:
            self.image_lbl.configure(text="Pillow nao instalado", image="")
            self._photo = None
            return
        try:
            width = max(72, self.image_lbl.winfo_width() - 4)
            height = max(56, self.image_lbl.winfo_height() - 4)
            img = Image.open(path).convert("RGB")
            fitted = ImageOps.contain(img, (width, height))
            bg = Image.new("RGB", (width, height), "#020907")
            x = max(0, (width - fitted.width) // 2)
            y = max(0, (height - fitted.height) // 2)
            bg.paste(fitted, (x, y))
            self._photo = ImageTk.PhotoImage(bg)
            self.image_lbl.configure(image=self._photo, text="")
        except Exception:
            self.image_lbl.configure(text="Frame indisponivel", image="")
            self._photo = None

    def _rerender(self):
        if self._image_path and Path(self._image_path).exists():
            self._render_image(self._image_path)

    def update_preview(self, *, image_path: str | None = None, caption: str = "", accent: str | None = None):
        if accent:
            self.title_lbl.configure_style(fg=accent)
        self.sub_lbl.set_text(caption or "Clique para ampliar")
        self._image_path = image_path if image_path and Path(image_path).exists() else None
        if self._image_path:
            self._render_image(self._image_path)
        else:
            self._photo = None
            self.image_lbl.configure(image="", text="Sem frame")


class ActivityMonitorWindow(ctk.CTkToplevel):
    """Janela redimensionavel para acompanhar visualmente o que o Jarvis esta fazendo."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.visible = False
        self._photo = None
        self._image_path = None
        self._caption = ""
        self._resize_job = None

        self.title("JARVIS · monitor")
        self.geometry("980x680")
        self.minsize(420, 280)
        self.configure(fg_color="#000807")
        self.protocol("WM_DELETE_WINDOW", self.esconder)
        self.bind("<Escape>", lambda e: self.esconder())
        self.bind("<Configure>", self._on_resize)
        try:
            self.attributes("-alpha", 0.97)
        except Exception:
            pass

        header = tk.Frame(self, bg="#000807", bd=0, highlightthickness=0)
        header.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(
            header,
            text="J A R V I S   ·   A C T I V I T Y   M O N I T O R",
            font=(FONT_FAMILY, 11, "bold"),
            fg=CONFIG['cor_orb_base'],
            bg="#000807",
        ).pack(side="left")

        self.status_lbl = tk.Label(
            header,
            text="Aguardando atividade visual",
            font=(FONT_FAMILY, 10),
            fg=CONFIG['cor_texto_dim'],
            bg="#000807",
        )
        self.status_lbl.pack(side="right")

        body = tk.Frame(self, bg="#000807", bd=0, highlightthickness=0)
        body.pack(fill="both", expand=True, padx=12, pady=(4, 12))

        self.image_lbl = tk.Label(
            body,
            text="Sem imagem ainda",
            font=(FONT_FAMILY_MONO, 11),
            fg=CONFIG['cor_texto_dim'],
            bg="#020907",
            anchor="center",
            justify="center",
            bd=0,
            highlightthickness=0,
        )
        self.image_lbl.pack(fill="both", expand=True)
        self.withdraw()

    def _on_resize(self, evt):
        if evt.widget is not self:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(120, self._rerender)

    def _rerender(self):
        self._resize_job = None
        if self._image_path and Path(self._image_path).exists():
            self._render_image(self._image_path)

    def _render_image(self, path: str):
        if not TEM_PIL:
            self.image_lbl.configure(text="Pillow nao instalado", image="")
            self._photo = None
            return
        try:
            width = max(160, self.image_lbl.winfo_width() - 8)
            height = max(120, self.image_lbl.winfo_height() - 8)
            img = Image.open(path).convert("RGB")
            fitted = ImageOps.contain(img, (width, height))
            bg = Image.new("RGB", (width, height), "#020907")
            x = max(0, (width - fitted.width) // 2)
            y = max(0, (height - fitted.height) // 2)
            bg.paste(fitted, (x, y))
            self._photo = ImageTk.PhotoImage(bg)
            self.image_lbl.configure(image=self._photo, text="")
        except Exception as e:
            self.image_lbl.configure(text=f"Falha ao renderizar frame:\n{e}", image="")
            self._photo = None

    def mostrar(self):
        if self.visible:
            self.lift()
            self.focus_force()
            return
        self.deiconify()
        self.visible = True
        self.lift()
        self.focus_force()
        self._rerender()

    def esconder(self):
        self.withdraw()
        self.visible = False

    def update_frame(self, *, image_path: str | None = None, caption: str = ""):
        self._image_path = image_path if image_path and Path(image_path).exists() else None
        self._caption = caption or "Aguardando atividade visual"
        self.status_lbl.configure(text=self._caption[:90])
        if self._image_path:
            self._render_image(self._image_path)
        else:
            self._photo = None
            self.image_lbl.configure(image="", text="Sem imagem ainda")


class ExpandedChat(ctk.CTkToplevel):
    @staticmethod
    def _clamp(value: int, min_value: int, max_value: int) -> int:
        return max(min_value, min(max_value, value))

    def _layout_metrics(self, w: int, h: int) -> dict:
        scale = min(w, h)
        margin = self._clamp(int(w * 0.022), 10, 22)
        top_y = self._clamp(int(h * 0.014), 8, 14)

        ticker_w = self._clamp(int(w * 0.28), 180, 270)
        ticker_h = self._clamp(int(h * 0.12), 78, 112)

        system_w = self._clamp(int(w * 0.23), 150, 220)
        system_h = self._clamp(int(h * 0.035), 24, 30)

        mode_w = self._clamp(int(w * 0.32), 190, 270)
        mode_x = max(system_w + margin * 2 + 18, (w - mode_w) // 2)

        card_w = self._clamp(int(w * 0.245), 170, 230)
        approval_h = self._clamp(int(h * 0.105), 72, 96)
        workspace_h = self._clamp(int(h * 0.115), 80, 106)
        monitor_h = self._clamp(int(h * 0.19), 126, 176)
        right_x = w - margin - card_w

        return {
            "margin": margin,
            "top_y": top_y,
            "ticker_w": ticker_w,
            "ticker_h": ticker_h,
            "system_w": system_w,
            "system_h": system_h,
            "mode_w": mode_w,
            "mode_x": mode_x,
            "card_w": card_w,
            "approval_h": approval_h,
            "workspace_h": workspace_h,
            "monitor_h": monitor_h,
            "right_x": right_x,
        }

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.visible = False

        S = CONFIG['expanded_size']           # lado do quadrado (tamanho inicial)
        self.title("JARVIS")
        self.geometry(f"{S}x{S}")
        # minsize reduzido pra permitir janela compacta (mas sem ficar ilegivel).
        # Usuario pode arrastar qualquer canto pra aumentar.
        self._min_size = 480
        self.minsize(self._min_size, self._min_size)
        self.resizable(True, True)
        # Estado de layout atual - usado por _relayout pra reposicionar widgets
        # quando user redimensiona. Guarda tambem pra detectar mudanca real e
        # evitar flood de <Configure> (acontece ate durante move de janela).
        self._S_atual_w = S
        self._S_atual_h = S
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", CONFIG['expanded_alpha'])
        except Exception:
            pass
        self.configure(fg_color=CONFIG['cor_fundo'])
        self.protocol("WM_DELETE_WINDOW", self.esconder)
        self.bind("<Escape>", lambda e: self.esconder())
        # Resize: re-layout de todos os widgets conforme dimensoes mudam.
        # <Configure> dispara muitas vezes por drag - _on_resize ignora no-ops.
        self.bind("<Configure>", self._on_resize)

        # ---- Dimensoes internas ----
        orb_h    = int(S * CONFIG['orb_fracao'])       # altura da animacao (topo)
        input_h  = CONFIG['input_altura']              # altura do rodape
        hist_y   = orb_h                               # historico comeca abaixo do orb
        hist_h   = S - orb_h - input_h                 # historico entre orb e input
        input_y  = S - input_h                         # rodape sempre embaixo
        metrics = self._layout_metrics(S, S)

        # ---- Orb (animacao de voz, topo 60% da janela) ----
        # Modo 'full' deixa o orb ocupar a area toda que lhe for dada.
        self.orb_bg = OrbHUD(self, S, orb_h, audio=app.audio, modo='full')
        self.orb_bg.place(x=0, y=0, width=S, height=orb_h)

        # ---- Log viewer (criado lazy, mas janela e pre-alocada) ----
        self._log_viewer = None

        # ---- Ticker de log no canto superior direito ----
        # Mostra em fonte 9pt monospace as ultimas linhas do LogBus (stdout+stderr
        # capturados globalmente). Clicavel -> abre LogViewerWindow com tudo.
        # Motivo: visibilidade quando Jarvis demora (LLM/XTTS/skill lenta).
        ticker_w, ticker_h = metrics["ticker_w"], metrics["ticker_h"]
        self.log_ticker = ExecLogTicker(
            self, ticker_w, ticker_h,
            on_click=self._toggle_log_viewer,
        )
        self.log_ticker.place(x=S - ticker_w - metrics["margin"], y=metrics["top_y"],
                              width=ticker_w, height=ticker_h)

        # ---- Icone terminal no canto superior esquerdo ----
        # Abre Terminal.app no diretorio ~/Jarvis. Util pra debug/tail de log
        # e rodar comandos adjacentes sem sair do fluxo do Jarvis.
        self.terminal_btn = tk.Label(
            self,
            text=">_",
            font=(FONT_FAMILY_MONO, 13, "bold"),
            fg=CONFIG['cor_texto_dim'],
            bg=CONFIG['cor_fundo'],
            cursor="hand2",
            bd=0,
            highlightthickness=0,
        )
        self.terminal_btn.place(x=metrics["margin"], y=metrics["top_y"] + 2, width=32, height=22)
        self.terminal_btn.bind("<Button-1>", lambda e: self._on_action_button())
        # Hover: destaca pra ficar obvio que e clicavel
        self.terminal_btn.bind(
            "<Enter>",
            lambda e: self.terminal_btn.configure(fg=CONFIG['cor_orb_base']),
        )
        self.terminal_btn.bind(
            "<Leave>",
            lambda e: self.terminal_btn.configure(fg=CONFIG['cor_texto_dim']),
        )
        self.terminal_tooltip = _Tooltip(self.terminal_btn, "Abrir Terminal")
        self._action_mode = "hidden"

        self.system_badge = SystemStatsBadge(self)
        self.system_badge.place(
            x=metrics["margin"] + 38,
            y=metrics["top_y"],
            width=metrics["system_w"],
            height=metrics["system_h"],
        )

        # ---- Seletor de modo operacional (3 perfis principais) ----
        self.mode_strip = tk.Frame(self, bg=CONFIG['cor_fundo'], bd=0, highlightthickness=0)
        self.mode_strip.place(x=metrics["mode_x"], y=metrics["top_y"] + 1, width=metrics["mode_w"], height=26)
        self.mode_buttons = {}
        self.mode_tooltips = {}
        self._mode_button_cfg = {
            "analyst": ("ANALISTA", "Pode pesquisar, ler, comparar e trabalhar sem execucoes sensiveis."),
            "operator": ("OPERADOR", "Pode executar skills e workflows ativos com acoes controladas."),
            "admin": ("ADMINISTRADOR", "Pode ajustar o proprio Jarvis, abrir terminal e administrar o ambiente."),
        }
        for idx, key in enumerate(("analyst", "operator", "admin")):
            btn = tk.Label(
                self.mode_strip,
                text=self._mode_button_cfg[key][0],
                font=(FONT_FAMILY_MONO, 8, "bold"),
                fg=CONFIG['cor_texto_dim'],
                bg="#07120f",
                cursor="hand2",
                bd=0,
                highlightthickness=0,
                padx=8,
            )
            btn.place(relx=idx / 3, y=0, relwidth=1 / 3, height=24)
            btn.bind("<Button-1>", lambda e, mk=key: self.app.set_primary_mode(mk))
            self.mode_buttons[key] = btn
            self.mode_tooltips[key] = _Tooltip(btn, self._mode_button_cfg[key][1])

        # ---- Cards de controle: approvals + workspace ----
        self.approval_card = StatusCard(self, "APPROVALS", CONFIG['cor_erro'])
        self.approval_card.place(
            x=metrics["margin"],
            y=metrics["top_y"] + 54,
            width=metrics["card_w"],
            height=metrics["approval_h"],
        )
        self.approval_card.bind("<Button-1>", lambda e: self.app.show_approval_summary())
        self.approval_card.update_content("0 pendentes", "Nenhuma acao aguardando review")

        self.workspace_card = StatusCard(self, "WORKSPACE", CONFIG['cor_orb_base'])
        self.workspace_card.place(
            x=metrics["right_x"],
            y=metrics["top_y"] + 98,
            width=metrics["card_w"],
            height=metrics["workspace_h"],
        )
        self.workspace_card.bind("<Button-1>", lambda e: self.app.show_workspace_summary())
        self.workspace_card.update_content("Workspace", "Workspace local inicializando")

        self.monitor_card = MonitorCard(self, "MONITOR", CONFIG['cor_voce'])
        self.monitor_card.place(
            x=metrics["right_x"],
            y=metrics["top_y"] + 192,
            width=metrics["card_w"],
            height=metrics["monitor_h"],
        )
        self.monitor_card.bind("<Button-1>", lambda e: self.app.show_monitor_window())
        self.monitor_card.image_lbl.bind("<Button-1>", lambda e: self.app.show_monitor_window())
        self.monitor_card.sub_lbl.bind("<Button-1>", lambda e: self.app.show_monitor_window())
        self.monitor_card.update_preview(caption="Clique para ampliar")

        # ---- Historico: tk.Text sem borda, sem scrollbar, fade-upward ----
        # Usamos tk.Text (nao CTkTextbox) pra ter controle fino sobre tags de cor
        # por mensagem - o fade funciona interpolando a cor do texto em direcao
        # ao fundo, o que simula transparencia (tk.Text nao tem alpha nativo).
        self.chat_frame = tk.Frame(self, bg=CONFIG['cor_fundo'],
                                   highlightthickness=0, bd=0)
        self.chat_frame.place(x=0, y=hist_y, width=S, height=hist_h)

        self.risk_badge = tk.Label(
            self.chat_frame,
            text="",
            font=(FONT_FAMILY_MONO, 8, "bold"),
            fg="#4edc9b",
            bg="#0a1714",
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=3,
            anchor="w",
            justify="left",
        )
        self.risk_badge.place_forget()
        self._risk_badge_hide_job = None

        self.chat_box = tk.Text(
            self.chat_frame,
            font=(FONT_FAMILY, 8),
            bg=CONFIG['cor_fundo'],
            fg=CONFIG['cor_texto'],
            bd=0,
            highlightthickness=0,
            wrap="word",
            padx=22, pady=6,
            spacing1=1, spacing3=2,                  # espacamento enxuto entre msgs
            insertbackground=CONFIG['cor_fundo'],   # esconde caret
            selectbackground=CONFIG['cor_borda_chat'],
            cursor="arrow",
        )

        # Scrollbar minimalista (width=8) pra permitir rolar pra cima e ver
        # historico antigo. O fade-upward ainda funciona, mas agora o usuario
        # pode arrastar/scroll pra revisar mensagens que passaram do trim.
        self.chat_scroll = tk.Scrollbar(
            self.chat_frame,
            orient="vertical",
            command=self.chat_box.yview,
            bd=0,
            highlightthickness=0,
            troughcolor=CONFIG['cor_fundo'],
            bg=CONFIG['cor_divider'],
            activebackground=CONFIG['cor_texto_dim'],
            width=8,
            relief="flat",
        )
        self.chat_box.configure(yscrollcommand=self.chat_scroll.set)
        self.chat_scroll.pack(side="right", fill="y")
        self.chat_box.place(x=0, y=26, relwidth=1.0, relheight=1.0, width=-8, height=-26)

        # Mousewheel no historico: permite scroll mesmo sem clicar na barra
        def _on_mousewheel(evt):
            try:
                # macOS: evt.delta e pequeno (+/- 1-5); Windows/Linux: +/- 120
                delta = evt.delta
                if abs(delta) < 10:
                    step = -1 if delta > 0 else 1   # macOS invertido
                else:
                    step = -1 if delta > 0 else 1
                self.chat_box.yview_scroll(step, "units")
            except Exception:
                pass
            return "break"
        self.chat_box.bind("<MouseWheel>", _on_mousewheel)
        # Linux (Button-4/5)
        self.chat_box.bind("<Button-4>", lambda e: self.chat_box.yview_scroll(-1, "units"))
        self.chat_box.bind("<Button-5>", lambda e: self.chat_box.yview_scroll(1, "units"))

        self.chat_box.configure(state="disabled")

        # Buffer de mensagens recentes pra recalcular fade a cada nova msg.
        # Cada item: (quem, texto). Trim em max_mensagens.
        self._messages = []
        self._telemetry_messages = []

        # ---- Divider quase invisivel entre historico e input ----
        self._divider = tk.Frame(self, bg=CONFIG['cor_divider'],
                                 height=1, bd=0, highlightthickness=0)
        self._divider.place_forget()

        # ---- Rodape: input minimalista + botoes sem borda ----
        self.input_frame = tk.Frame(self, bg=CONFIG['cor_fundo'],
                                    highlightthickness=0, bd=0)
        self.input_frame.place(x=0, y=input_y, width=S, height=input_h)
        self.composer_shell = RoundedPanel(self.input_frame, fill="#07120f", outline="#173a31", radius=22)
        self.composer_shell.place(x=12, y=8, width=S - 24, height=input_h - 14)

        # Input multi-linha com wrap. Troca do tk.Entry permite:
        #  - ver o texto inteiro (quebra por palavra)
        #  - auto-resize vertical conforme o texto cresce (ate 8 linhas)
        #  - Shift+Enter quebra linha; Enter envia
        # Altura comeca em 0 pra forcar recalculo real na primeira edicao.
        self._input_linhas_atual = 0
        self._input_linhas_max = 5                  # cap (mais que isso -> scroll)
        self._input_overflow = False
        self._input_line_h = 20                     # altura de cada linha visual
        # 14 top + 38 bottom = 52 (espaco dos botoes mic/send embaixo)
        self._input_padding_v = 52
        # altura do rodape varia - sera setada em _recalcular_input_h()
        self._input_h = CONFIG['input_altura']

        self.input_box = tk.Frame(
            self.input_frame,
            bg="#07120f",
            bd=0,
            highlightthickness=0,
        )
        self.input_box.place(x=28, y=18, width=max(160, S - 190), height=42)

        self.input_field = tk.Text(
            self.input_box,
            font=(FONT_FAMILY, 8),
            bg="#07120f",
            fg=CONFIG['cor_texto'],
            insertbackground=CONFIG['cor_orb_base'],   # caret ciano
            bd=0,
            highlightthickness=0,
            relief="flat",
            wrap="word",
            height=1,
            padx=8, pady=6,
            spacing1=0, spacing2=2, spacing3=0,
            undo=True,
        )
        self.input_field.place(x=0, y=0, width=max(140, S - 320), height=40)

        self.input_scroll = tk.Scrollbar(
            self.input_box,
            orient="vertical",
            command=self.input_field.yview,
            bd=0,
            highlightthickness=0,
            troughcolor="#04110d",
            bg=CONFIG['cor_divider'],
            activebackground=CONFIG['cor_texto_dim'],
            width=8,
            relief="flat",
        )
        self.input_field.configure(yscrollcommand=self.input_scroll.set)

        # Enter envia, Shift+Enter quebra linha
        def _on_return(evt):
            if evt.state & 0x0001:                 # Shift pressionado
                return                             # deixa quebrar linha normal
            self.app.on_send()
            return "break"
        self.input_field.bind("<Return>", _on_return)
        self.input_field.bind("<Command-v>", self._colar_clipboard)
        self.input_field.bind("<Command-V>", self._colar_clipboard)
        self.input_field.bind("<Control-v>", self._colar_clipboard)
        self.input_field.bind("<Control-V>", self._colar_clipboard)
        self.input_field.bind("<<Paste>>", self._colar_clipboard)
        self.input_field.bind("<Button-2>", self._menu_input_contexto)
        self.input_field.bind("<Button-3>", self._menu_input_contexto)

        # Auto-resize: a cada edicao, recalcula altura do input
        self.input_field.bind("<KeyRelease>", lambda e: self._recalcular_input_h())
        self.input_field.bind("<<Modified>>", lambda e: self._on_input_modified())

        # --- Placeholder manual (tk.Text nao tem nativo) ---
        self._placeholder_text = "fala comigo..."
        self._placeholder_on = False
        self._mostrar_placeholder()
        self.input_field.bind("<FocusIn>", self._on_focus_in)
        self.input_field.bind("<FocusOut>", self._on_focus_out)

        # --- Botao send/stop (icone puro, sem borda) ---
        # Label com cursor=hand2 + bind <Button-1> = botao minimalista.
        self.send_btn = PillButton(self.input_frame, "SEND", command=self._on_send_click, width=38, icon="send", prominent=True)
        self.send_btn.place(x=S - 58, y=18, width=34, height=34)
        self._send_mode = "send"        # "send" ou "stop"
        self.send_btn.set_state("on", "SEND")

        # --- Botao mic (icone line-art, mesma cor da seta ↑) ---
        # Estados: "off" (widget invisivel), "on" (visivel neon),
        #          "rec" (visivel vermelho). Tooltip mostra o device ativo.
        self._mic_btn_x = S - 108
        self._mic_btn_y = 20
        self.mic_btn = PillButton(self.input_frame, "MIC", command=self.app.on_mic, width=28, icon="mic")

        # Tooltip dinamico (atualizado por _check_mic_disponivel)
        self.mic_tooltip = _Tooltip(self.mic_btn, "procurando microfone...")

        # Estado interno
        self._mic_estado = "off"        # "off" | "on" | "rec"
        self._mic_device_nome = None    # ultima deteccao

        self._cam_btn_x = S - 146
        self._cam_btn_y = 20
        self.cam_btn = PillButton(self.input_frame, "CAM", command=self._toggle_camera, width=28, icon="cam")
        self.cam_btn.place(x=self._cam_btn_x, y=self._cam_btn_y, width=28, height=28)
        self.cam_tooltip = _Tooltip(self.cam_btn, "Verificando webcam...")
        self._cam_estado = "off"
        self._cam_connected = False
        self._cam_nome = None

        # Inicia polling de disponibilidade do mic (3s - reagir rapido a
        # plug/unplug do AirPod)
        self._check_mic_disponivel()
        self._check_camera_disponivel()

        self.withdraw()

    # ==================== RESIZE RESPONSIVO ====================
    def _on_resize(self, evt):
        """Handler do <Configure>. Dispara em cada pixel de drag - filtramos
        no_ops pra nao re-layoutar sem motivo (flood de eventos)."""
        # <Configure> dispara pra widgets filhos tambem - so liga no toplevel
        if evt.widget is not self:
            return
        w = int(evt.width)
        h = int(evt.height)
        if w < self._min_size or h < self._min_size:
            return
        if w == self._S_atual_w and h == self._S_atual_h:
            return
        self._S_atual_w = w
        self._S_atual_h = h
        self._relayout(w, h)

    def _relayout(self, w, h):
        """Reposiciona todos os widgets baseado no tamanho atual.

        Layout:
          +------------------------------------------------+
          | >_                                   [ticker]  |   ^
          |                                                |   |
          |              [[ ANIMACAO ORB ]]                |   orb_h (= w * orb_fracao)
          |                                                |   v
          +------------------------------------------------+
          |                                                |
          |          [ historico fade-upward ]             |
          |                                                |
          +------------------------------------------------+
          |  [ input .............. ]   mic   arrow        |   input_h (fixo)
          +------------------------------------------------+
        """
        orb_h = int(min(w, h) * CONFIG['orb_fracao'])
        metrics = self._layout_metrics(w, h)
        # input_h agora e dinamico - cresce com o texto digitado
        input_h = self._input_h
        hist_y = orb_h
        hist_h = max(80, h - orb_h - input_h)
        input_y = h - input_h

        # Orb (ocupa largura total, altura proporcional)
        try:
            self.orb_bg.place_configure(x=0, y=0, width=w, height=orb_h)
            self.orb_bg.set_tamanho(w, orb_h)
        except Exception:
            pass

        # Terminal (canto sup esq) - posicao fixa, so re-afirma
        try:
            self.terminal_btn.place_configure(
                x=metrics["margin"], y=metrics["top_y"] + 2, width=32, height=22
            )
        except Exception:
            pass
        try:
            self.system_badge.place_configure(
                x=metrics["margin"] + 38,
                y=metrics["top_y"],
                width=metrics["system_w"],
                height=metrics["system_h"],
            )
        except Exception:
            pass

        try:
            self.mode_strip.place_configure(
                x=metrics["mode_x"], y=metrics["top_y"] + 1, width=metrics["mode_w"], height=26
            )
        except Exception:
            pass

        try:
            self.approval_card.place_configure(
                x=metrics["margin"],
                y=metrics["top_y"] + 54,
                width=metrics["card_w"],
                height=metrics["approval_h"],
            )
            self.workspace_card.place_configure(
                x=metrics["right_x"],
                y=metrics["top_y"] + 98,
                width=metrics["card_w"],
                height=metrics["workspace_h"],
            )
            self.monitor_card.place_configure(
                x=metrics["right_x"],
                y=metrics["top_y"] + 192,
                width=metrics["card_w"],
                height=metrics["monitor_h"],
            )
        except Exception:
            pass

        # Log ticker (canto sup dir) - encosta na borda direita
        try:
            self.log_ticker.place_configure(
                x=w - metrics["ticker_w"] - metrics["margin"],
                y=metrics["top_y"],
                width=metrics["ticker_w"],
                height=metrics["ticker_h"],
            )
        except Exception:
            pass

        # Historico (centro, entre orb e input)
        try:
            self.chat_frame.place_configure(x=10, y=hist_y + 4, width=w - 20, height=hist_h - 8)
        except Exception:
            pass

        # Divider (linha fina)
        try:
            self._divider.place_forget()
        except Exception:
            pass

        # Input frame (rodape)
        try:
            self.input_frame.place_configure(x=0, y=input_y, width=w, height=input_h)
            self.composer_shell.place_configure(x=12, y=8, width=w - 24, height=input_h - 14)
        except Exception:
            pass

        # Input: largura proporcional (deixa area compacta para cam/mic/send).
        # Altura acompanha o numero de linhas visiveis do texto digitado.
        text_h = max(20, self._input_linhas_atual * self._input_line_h + 8)
        controls_reserved = 150
        input_box_w = max(160, w - 56 - controls_reserved)
        try:
            self.input_box.place_configure(
                x=28, y=18, width=input_box_w, height=text_h + 2,
            )
            self.input_field.place_configure(
                x=0, y=0, width=input_box_w - 10, height=text_h,
            )
        except Exception:
            pass

        try:
            if self._input_overflow:
                self.input_scroll.place(x=input_box_w - 10, y=0, width=8, height=text_h)
                self.input_field.place_configure(width=input_box_w - 12)
            else:
                self.input_scroll.place_forget()
                self.input_field.place_configure(width=input_box_w - 4)
        except Exception:
            pass

        # Botoes: ancorados na parte baixa do rodape pra ficarem fixos
        # mesmo quando o input cresce pra cima.
        try:
            self.send_btn.place_configure(x=w - 58, y=input_h - 44, width=34, height=34)
        except Exception:
            pass

        # Mic icon: guarda as coords pra reaparecer no lugar certo quando
        # detectar device. Se esta visivel agora, reposiciona.
        self._mic_btn_x = w - 108
        self._mic_btn_y = input_h - 41
        try:
            if self._mic_estado in ("ready", "on", "rec", "off"):
                self.mic_btn.place_configure(
                    x=self._mic_btn_x, y=self._mic_btn_y,
                    width=28, height=28,
                )
        except Exception:
            pass
        self._cam_btn_x = w - 146
        self._cam_btn_y = input_h - 41
        try:
            self.cam_btn.place_configure(
                x=self._cam_btn_x, y=self._cam_btn_y,
                width=28, height=28,
            )
        except Exception:
            pass

    # ==================== PLACEHOLDER DO INPUT ====================
    # tk.Text nao tem placeholder nativo - simulamos inserindo o texto dim
    # e removendo no primeiro FocusIn. Volta no FocusOut se o campo estiver
    # vazio. Importante: get('1.0','end-1c') pra nao pegar o '\n' final que
    # o Text sempre carrega.
    def _mostrar_placeholder(self):
        try:
            if self.input_field.get("1.0", "end-1c") == "":
                self.input_field.insert("1.0", self._placeholder_text)
                self.input_field.configure(fg=CONFIG['cor_texto_dim'])
                self._placeholder_on = True
                # Zera o flag Modified pra nao disparar resize falso
                self.input_field.edit_modified(False)
        except tk.TclError:
            pass

    def _esconder_placeholder(self):
        if self._placeholder_on:
            try:
                self.input_field.delete("1.0", "end")
                self.input_field.configure(fg=CONFIG['cor_texto'])
                self._placeholder_on = False
                self.input_field.edit_modified(False)
            except tk.TclError:
                pass

    def _on_focus_in(self, _evt):
        self._esconder_placeholder()

    def _on_focus_out(self, _evt):
        self._mostrar_placeholder()

    def _colar_clipboard(self, _evt=None):
        try:
            texto = self.clipboard_get()
        except tk.TclError:
            return "break"
        if not texto:
            return "break"
        try:
            self._esconder_placeholder()
            try:
                if self.input_field.tag_ranges("sel"):
                    self.input_field.delete("sel.first", "sel.last")
            except tk.TclError:
                pass
            self.input_field.insert("insert", texto)
            self.input_field.configure(fg=CONFIG['cor_texto'])
            self.input_field.edit_modified(False)
            self._recalcular_input_h()
            self.input_field.focus_set()
        except tk.TclError:
            pass
        return "break"

    def _menu_input_contexto(self, evt):
        try:
            menu = tk.Menu(
                self,
                tearoff=0,
                bg="#07120f",
                fg=CONFIG['cor_orb_base'],
                activebackground="#10231d",
                activeforeground=CONFIG['cor_texto'],
                bd=0,
            )
            menu.add_command(label="Colar", command=self._colar_clipboard)
            menu.tk_popup(evt.x_root, evt.y_root)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
        return "break"

    # ==================== AUTO-RESIZE DO INPUT ====================
    # Conforme o texto cresce (wrap por palavra), a caixa sobe - empurrando
    # o historico pra cima. Cap em _input_linhas_max (acima disso, scroll
    # interno). Idempotente: se a altura nao mudou, nao re-layouta.
    def _on_input_modified(self):
        """<<Modified>> dispara uma unica vez ate resetar a flag.
        Usamos ele pra pegar paste, undo, corte - coisas que <KeyRelease>
        perde. Reseta o flag e recalcula altura.
        """
        try:
            if not self.input_field.edit_modified():
                return
            self.input_field.edit_modified(False)
            self._recalcular_input_h()
        except tk.TclError:
            pass

    def _recalcular_input_h(self):
        """Conta linhas visuais (apos word-wrap) e recalcula a altura do
        input frame. Chama _relayout pra cascata: historico encolhe, input
        cresce pra cima.
        """
        try:
            # Conta linhas visuais (nao logicas) - o Text com wrap='word'
            # quebra automaticamente. displaylines='all' retorna o numero
            # total de linhas renderizadas.
            #
            # Truque: pede o bbox da ultima coluna da ultima linha e divide
            # pelo line_h pra saber em qual linha visual cai. Mais robusto
            # que contar '\n' (que ignora o wrap).
            end_idx = self.input_field.index("end-1c")
            # count '-displaylines' entre "1.0" e end retorna quantas linhas
            # visuais existem no conteudo. Disponivel em Tk 8.5+.
            linhas = self.input_field.count("1.0", end_idx, "displaylines")
            if linhas is None:
                linhas = 1
            else:
                linhas = int(linhas[0]) if isinstance(linhas, tuple) else int(linhas)
            if linhas < 1:
                linhas = 1

            # Cap no maximo - acima disso o Text scrolla internamente
            linhas_vis = min(linhas, self._input_linhas_max)
            overflow = linhas > self._input_linhas_max

            if linhas_vis == self._input_linhas_atual and overflow == self._input_overflow:
                return                                  # no-op: mesma altura

            self._input_linhas_atual = linhas_vis
            self._input_overflow = overflow

            # Nova altura do rodape: linhas * line_h + padding
            novo_h = linhas_vis * self._input_line_h + self._input_padding_v
            # Nunca menor que a altura minima configurada
            minimo = CONFIG['input_altura']
            self._input_h = max(minimo, novo_h)

            # Dispara o relayout completo (encolhe historico, sobe input)
            self._relayout(self._S_atual_w, self._S_atual_h)
        except tk.TclError:
            pass
        except Exception:
            pass

    # ==================== CICLO DE VIDA ====================
    def mostrar(self):
        if self.visible:
            self.lift(); self.focus_force(); self.input_field.focus_set()
            return
        self.deiconify()
        self.visible = True
        S = CONFIG['expanded_size']
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = sw - S - 60
        y = sh - S - 100
        self.geometry(f"+{x}+{y}")
        self.lift(); self.focus_force(); self.input_field.focus_set()

    def set_mode_badge(self, mode_short: str, mode_desc: str, color: str, primary_mode: str = "analyst"):
        try:
            for key, btn in self.mode_buttons.items():
                active = key == primary_mode
                btn.configure(
                    fg=(color if active else CONFIG['cor_texto_dim']),
                    bg=("#112822" if active else "#07120f"),
                )
            if primary_mode == "admin":
                self._action_mode = "terminal"
                self.terminal_btn.configure(text=">_", fg=color)
                self.terminal_btn.place_configure(width=32, height=22)
                self.terminal_tooltip.set_text("Abrir Terminal administrativo")
            else:
                self._action_mode = "hidden"
                self.terminal_btn.place_configure(width=0, height=0)
        except tk.TclError:
            pass

    def set_approval_card(self, main: str, sub: str):
        try:
            accent = CONFIG['cor_erro'] if "pendente" in main else CONFIG['cor_texto_dim']
            self.approval_card.update_content(main, sub, accent=accent)
        except tk.TclError:
            pass

    def set_workspace_card(self, main: str, sub: str):
        try:
            self.workspace_card.update_content(main, sub, accent=CONFIG['cor_orb_base'])
        except tk.TclError:
            pass

    def set_monitor_preview(self, image_path: str | None, caption: str):
        try:
            self.monitor_card.update_preview(
                image_path=image_path,
                caption=caption,
                accent=CONFIG['cor_voce'],
            )
        except tk.TclError:
            pass

    def set_system_stats(self, cpu: str, mem: str, load: str, accent: str | None = None):
        try:
            self.system_badge.update_metrics(cpu, mem, load, accent=accent or CONFIG['cor_orb_base'])
        except tk.TclError:
            pass

    def set_risk_badge(self, level: str | None, detail: str = ""):
        mapping = {
            "risk_low": ("● baixo risco", "#4edc9b", "#0a1714"),
            "risk_med": ("● risco moderado", "#ffcc55", "#18140a"),
            "risk_high": ("● risco alto", "#ff6b6b", "#190d10"),
            "risk_blocked": ("● bloqueado", "#ff3366", "#1b0a10"),
        }
        if not level or level not in mapping:
            try:
                self.risk_badge.place_forget()
            except Exception:
                pass
            return
        title, fg, bg = mapping[level]
        text = title if not detail else f"{title} · {detail}"
        try:
            self.risk_badge.configure(text=text[:88], fg=fg, bg=bg)
            self.risk_badge.place(x=18, y=4, width=min(max(150, len(text) * 6), max(220, self.chat_frame.winfo_width() - 36)), height=20)
            if self._risk_badge_hide_job is not None:
                try:
                    self.after_cancel(self._risk_badge_hide_job)
                except Exception:
                    pass
            self._risk_badge_hide_job = self.after(8000, lambda: self.set_risk_badge(None))
        except tk.TclError:
            pass

    def esconder(self):
        self.withdraw()
        self.visible = False

    # ==================== ESTADO (idle/pensando/falando/...) ====================
    def set_estado(self, estado):
        """Muda o estado global da janela: orb + botao send↔stop."""
        self.orb_bg.set_estado(estado)
        # Enquanto Jarvis trabalha, o botao ↑ vira ■ (stop/reset).
        if estado in ("pensando", "falando", "ouvindo"):
            self.set_send_mode("stop")
        else:
            self.set_send_mode("send")

    def set_send_mode(self, modo):
        """Alterna visual+acao do botao direito entre 'send' e 'stop'."""
        if modo == self._send_mode:
            return
        self._send_mode = modo
        if modo == "send":
            self.send_btn.set_state("on", "SEND")
        else:  # stop
            self.send_btn.set_state("stop", "STOP")

    def _on_send_click(self):
        """Clique no botao direito: envia ou interrompe, dependendo do modo."""
        if self._send_mode == "stop":
            self.app.on_stop_reset()
        else:
            self.app.on_send()

    def _on_action_button(self):
        if self._action_mode == "terminal":
            self._abrir_terminal()
            return

    # ==================== LOG VIEWER (clique no ticker) ====================
    def _toggle_log_viewer(self):
        """Abre (ou foca) a janela com o log completo. Chamado ao clicar
        no ticker de codigo no canto superior direito.
        """
        try:
            if self._log_viewer is None:
                self._log_viewer = LogViewerWindow(self.app)
            if self._log_viewer.visible:
                self._log_viewer.lift()
                self._log_viewer.focus_force()
            else:
                self._log_viewer.mostrar()
        except Exception as e:
            print(f"[LogViewer] erro ao abrir: {e}")

    # ==================== TERMINAL (clique no icone >_) ====================
    def _abrir_terminal(self):
        """Abre Terminal.app ja carregado com o cheat sheet do Jarvis.

        Carrega scripts/jarvis_rc.sh como rcfile do bash - isso:
          1. Imprime banner colorido com status dos servicos
          2. Define funcoes jarvis-start/stop/restart/log-voz/check/etc
          3. Deixa o shell interativo pronto pra operar

        Fallback: se o rcfile nao existir (deploy parcial), abre Terminal
        plain em ~/Jarvis como antes.
        """
        if not self.app._ensure_mode_for_action(
            "terminal.open",
            "Abrir um terminal operacional fica restrito ao modo ADMIN.",
        ):
            return
        try:
            jarvis_dir = Path.home() / "Jarvis"
            rcfile = jarvis_dir / "scripts" / "jarvis_rc.sh"

            if rcfile.is_file():
                # AppleScript: abre janela nova do Terminal e roda bash
                # interativo com o rcfile. 'do script' sem 'in window' cria
                # uma janela fresca, nao polui terminais existentes.
                cmd_shell = f'cd "{jarvis_dir}" && bash --rcfile "{rcfile}" -i'
                # Escapa aspas duplas pro AppleScript
                cmd_escapado = cmd_shell.replace('"', '\\"')
                applescript = (
                    f'tell application "Terminal"\n'
                    f'  activate\n'
                    f'  do script "{cmd_escapado}"\n'
                    f'end tell'
                )
                subprocess.Popen(
                    ["osascript", "-e", applescript],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                # Fallback: Terminal simples no diretorio
                subprocess.Popen(
                    ["open", "-a", "Terminal", str(jarvis_dir)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except Exception as e:
            print(f"[terminal] erro ao abrir: {e}")

    # ==================== CHAT: log + fade-upward ====================
    def log(self, quem, texto):
        """Adiciona msg no historico e re-renderiza com fade pra cima."""
        try:
            texto = str(texto or "").strip()
            if not texto:
                return
            if texto.startswith("[[RISK:") or texto.startswith("[RISK:"):
                return
            if self._is_telemetry_message(quem, texto):
                self._telemetry_messages.append((quem, texto))
                if len(self._telemetry_messages) > 120:
                    self._telemetry_messages = self._telemetry_messages[-120:]
                LOG_BUS.write_line(f"[chat-telemetry] {texto}")
                return
            self._messages.append((quem, texto))
            # Trim de mensagens antigas
            maxN = CONFIG['max_mensagens']
            if len(self._messages) > maxN:
                self._messages = self._messages[-maxN:]
            self._render_chat()
        except tk.TclError:
            pass

    @staticmethod
    def _is_telemetry_message(quem, texto):
        if quem == "telemetry":
            return True
        if quem in {"risk_low", "risk_med", "risk_high", "risk_blocked"}:
            return True
        if quem == "erro":
            return False
        txt = str(texto or "").strip().lower()
        if not txt:
            return False
        for pat in _TELEMETRY_PATTERNS:
            if pat.search(txt):
                return True
        return False

    def _render_chat(self):
        """Re-renderiza tudo aplicando gradiente de transparencia.
        Msgs dentro de fade_window tem fade gradativo (aesthetic).
        Msgs mais antigas ficam com cor 'dim' constante mas legivel,
        pra o usuario poder scrollar pra cima e LER o historico.
        """
        try:
            self.chat_box.configure(state="normal")
            self.chat_box.delete("1.0", "end")

            total_msgs = self._messages         # ate max_mensagens (~40)
            ntotal = len(total_msgs)
            fade_win = max(1, CONFIG['fade_window'])
            bg = CONFIG['cor_fundo']

            # Remove tags antigas
            for tag in list(self.chat_box.tag_names()):
                if tag.startswith("msg_"):
                    self.chat_box.tag_delete(tag)

            # Renderiza TUDO — a scrollbar precisa ter algo pra mostrar.
            # Cap do fade em 0.55 pra mensagem antiga ainda ser legivel.
            FADE_CAP = 0.55

            for idx, (quem, texto) in enumerate(total_msgs):
                dist_bottom = ntotal - 1 - idx            # 0=recente, grande=antiga

                if dist_bottom < fade_win:
                    # Dentro da fade_window: gradiente suave
                    if fade_win == 1:
                        t = 0.0
                    else:
                        t = (dist_bottom / (fade_win - 1)) * FADE_CAP
                else:
                    # Fora da fade_window: dim constante e legivel
                    t = FADE_CAP

                cor_base = self._cor_por_quem(quem)
                cor = self._interp_color(cor_base, bg, t)

                tag = f"msg_{idx}"
                self.chat_box.insert("end", f"{texto}\n\n", (tag,))
                self.chat_box.tag_config(tag, foreground=cor)

            # Scroll sempre pra ultima linha (so se usuario ainda estava no fim)
            self.chat_box.see("end")
            self.chat_box.configure(state="disabled")
        except tk.TclError:
            pass

    @staticmethod
    def _cor_por_quem(quem):
        return {
            "voce":    CONFIG['cor_voce'],
            "jarvis":  CONFIG['cor_jarvis'],
            "sistema": CONFIG['cor_sistema'],
            "erro":    CONFIG['cor_erro'],
            "risk_low": "#4edc9b",
            "risk_med": "#ffcc55",
            "risk_high": "#ff6b6b",
            "risk_blocked": "#ff3366",
        }.get(quem, CONFIG['cor_texto'])

    @staticmethod
    def _interp_color(fg_hex, bg_hex, t):
        """Interpola linearmente entre fg e bg. t=0 => fg, t=1 => bg."""
        t = max(0.0, min(1.0, t))
        fr = int(fg_hex[1:3], 16); fg_ = int(fg_hex[3:5], 16); fb = int(fg_hex[5:7], 16)
        br = int(bg_hex[1:3], 16); bgn = int(bg_hex[3:5], 16); bb = int(bg_hex[5:7], 16)
        r = int(fr + (br - fr) * t)
        g = int(fg_ + (bgn - fg_) * t)
        b = int(fb + (bb - fb) * t)
        return f"#{r:02x}{g:02x}{b:02x}"

    def limpar_input(self):
        # Texto limpo -> volta pra 1 linha e reseta altura
        try:
            self._esconder_placeholder()
            self.input_field.delete("1.0", "end")
            self.input_field.edit_modified(False)
        except tk.TclError:
            pass
        # Forca recalculo pra voltar pra altura minima
        self._input_linhas_atual = 0        # forca !=1 na checagem seguinte
        self._recalcular_input_h()

    def limpar_chat(self):
        """Apaga todo o historico. Usado pelo botao Stop/Reset."""
        try:
            self._messages = []
            self.chat_box.configure(state="normal")
            self.chat_box.delete("1.0", "end")
            self.chat_box.configure(state="disabled")
        except tk.TclError:
            pass

    # ==================== MIC: polling + status visual ====================
    def _detectar_mic(self):
        """Retorna (disponivel: bool, nome_device: str|None).
        Busca o default input device; se nao tiver, varre a lista inteira
        procurando qualquer device com max_input_channels > 0.
        """
        if not TEM_AUDIO:
            return False, None
        try:
            # Default input device (respeita o que o macOS escolheu -
            # AirPods assumem automaticamente quando conectam)
            default = sd.query_devices(kind='input')
            if default and default.get('max_input_channels', 0) > 0:
                return True, default.get('name')
        except Exception:
            pass
        # Fallback: primeiro device com input
        try:
            for dev in sd.query_devices():
                if dev.get('max_input_channels', 0) > 0:
                    return True, dev.get('name')
        except Exception:
            pass
        return False, None

    def _aplicar_estado_mic(self, estado, tooltip_txt):
        """Estados:
        - 'missing': sem microfone, icone cortado
        - 'ready'  : microfone conectado, icone cinza
        - 'on'/'rec': microfone ativo, pontinho verde/vermelho
        """
        try:
            if estado in {"off", "missing"}:
                self.mic_btn.set_state("missing", "OFF")
            elif estado == "ready":
                self.mic_btn.set_state("ready", "")
            else:
                detail = "REC" if estado == "rec" else "ON"
                self.mic_btn.set_state(estado, detail)
            self.mic_btn.place(
                x=self._mic_btn_x, y=self._mic_btn_y,
                width=28, height=28,
            )
            self.mic_tooltip.set_text(tooltip_txt)
        except tk.TclError:
            pass
        self._mic_estado = estado

    def _detectar_camera(self):
        try:
            proc = subprocess.run(
                ["system_profiler", "SPCameraDataType"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            out = (proc.stdout or "").strip()
            if out and "No video capture devices were found" not in out:
                for line in out.splitlines():
                    line = line.strip().strip(":")
                    if line and "Camera" not in line and "Model ID" not in line:
                        return True, line
                return True, "Webcam"
        except Exception:
            pass
        return False, None

    def _aplicar_estado_camera(self, estado, tooltip_txt):
        try:
            if estado == "on":
                self.cam_btn.set_state("on", "ON")
            elif estado == "ready":
                self.cam_btn.set_state("ready", "")
            else:
                self.cam_btn.set_state("missing", "OFF")
            self.cam_tooltip.set_text(tooltip_txt)
        except tk.TclError:
            pass
        self._cam_estado = estado

    def _check_camera_disponivel(self):
        disponivel, nome = self._detectar_camera()
        self._cam_connected = disponivel
        self._cam_nome = nome
        if disponivel:
            tip = f"Webcam: {nome}\n(clique para ligar/desligar)"
            estado = "on" if self._cam_estado == "on" else "ready"
            self._aplicar_estado_camera(estado, tip)
        else:
            self._aplicar_estado_camera("missing", "Nenhuma webcam detectada")
        try:
            self.after(10000, self._check_camera_disponivel)
        except tk.TclError:
            pass

    def _toggle_camera(self):
        if not self._cam_connected:
            self.log("erro", "Nenhuma webcam detectada para ativar.")
            return
        novo = "ready" if self._cam_estado == "on" else "on"
        self._aplicar_estado_camera(
            novo,
            f"Webcam: {self._cam_nome or 'dispositivo'}\n(clique para ligar/desligar)",
        )
        msg = "Webcam ligada para acompanhamento." if novo == "on" else "Webcam desligada."
        self.log("sistema", msg)

    def _check_mic_disponivel(self):
        """Polling (3s) do default input device. Detecta plug/unplug do
        AirPod + muda visual + loga evento quando o dispositivo muda.
        NAO sobrescreve o estado 'rec' (gravacao em andamento).
        """
        disponivel, nome = self._detectar_mic()

        # Mudanca de dispositivo? (plug/unplug do AirPod, troca pra fone, etc)
        if nome != self._mic_device_nome:
            prev = self._mic_device_nome
            self._mic_device_nome = nome
            if disponivel and nome:
                print(f"[mic] entrada: {nome}", flush=True)
            elif prev is not None:
                print(f"[mic] sem microfone disponivel "
                      f"(anterior: {prev})", flush=True)

        # So atualiza visual se NAO estiver gravando (senao sobrescreveria
        # o vermelho de "rec" com o neon de "on")
        if self._mic_estado != "rec":
            if disponivel:
                tip = f"Microfone: {nome}\n(clique pra falar)"
                self._aplicar_estado_mic("ready", tip)
            else:
                tip = "Nenhum microfone detectado\n(conecte um headset ou AirPod)"
                self._aplicar_estado_mic("missing", tip)

        # Reagenda (3s em vez de 5s pra reagir mais rapido ao AirPod)
        try:
            self.after(3000, self._check_mic_disponivel)
        except tk.TclError:
            pass

    def mic_btn_ativo(self, ativo):
        """Feedback visual de gravacao. Chamado pelo app.on_mic()."""
        if ativo:
            nome = self._mic_device_nome or "microfone"
            self._aplicar_estado_mic("rec", f"Gravando em: {nome}")
        else:
            # Volta pro estado atual (re-deteta na hora em vez de esperar 3s)
            disponivel, nome = self._detectar_mic()
            if disponivel:
                self._aplicar_estado_mic(
                    "ready", f"Microfone: {nome}\n(clique pra falar)"
                )
            else:
                self._aplicar_estado_mic(
                    "missing",
                    "Nenhum microfone detectado\n"
                    "(conecte um headset ou AirPod)"
                )

    # ==================== INDICADOR "PENSANDO..." ====================
    # Mesma API da versao anterior. Renderiza como mensagem de sistema
    # temporaria que e removida quando a resposta chega.

    _PENSANDO_KEY = "__pensando__"
    _SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

    def mostrar_pensando(self, estagio: str = "pensando"):
        self._pensando_estagio = estagio
        self._pensando_ativo = True
        self._pensando_frame = 0
        self.after(0, self._inserir_pensando)

    def atualizar_pensando(self, estagio: str):
        self._pensando_estagio = estagio

    def remover_pensando(self):
        self._pensando_ativo = False
        self.after(0, self._apagar_pensando)

    def _inserir_pensando(self):
        """Injeta entrada 'pensando' no final do buffer como msg de sistema."""
        try:
            self._apagar_pensando()
            spinner = self._SPINNER_FRAMES[0]
            self._messages.append(
                ("sistema", f"{self._PENSANDO_KEY}{spinner}  {self._pensando_estagio}...")
            )
            self._render_chat()
        except tk.TclError:
            return
        self._animar_pensando()

    def _animar_pensando(self):
        if not getattr(self, "_pensando_ativo", False):
            return
        try:
            # Procura a mensagem de pensando (prefixada com _PENSANDO_KEY)
            for i in range(len(self._messages) - 1, -1, -1):
                quem, txt = self._messages[i]
                if txt.startswith(self._PENSANDO_KEY):
                    self._pensando_frame = (self._pensando_frame + 1) % len(self._SPINNER_FRAMES)
                    spinner = self._SPINNER_FRAMES[self._pensando_frame]
                    self._messages[i] = (
                        "sistema",
                        f"{self._PENSANDO_KEY}{spinner}  {self._pensando_estagio}..."
                    )
                    self._render_chat_preservando_marcador()
                    break
        except tk.TclError:
            return
        self.after(100, self._animar_pensando)

    def _apagar_pensando(self):
        try:
            before = len(self._messages)
            self._messages = [m for m in self._messages
                              if not m[1].startswith(self._PENSANDO_KEY)]
            if len(self._messages) != before:
                self._render_chat()
        except tk.TclError:
            pass

    def _render_chat_preservando_marcador(self):
        """Como _render_chat mas remove o prefixo _PENSANDO_KEY na exibicao."""
        try:
            self.chat_box.configure(state="normal")
            self.chat_box.delete("1.0", "end")
            fade_win = max(1, CONFIG['fade_window'])
            bg = CONFIG['cor_fundo']
            visiveis = self._messages[-fade_win:]
            nvis = len(visiveis)
            for tag in list(self.chat_box.tag_names()):
                if tag.startswith("msg_"):
                    self.chat_box.tag_delete(tag)
            for idx, (quem, texto) in enumerate(visiveis):
                if texto.startswith(self._PENSANDO_KEY):
                    texto = texto[len(self._PENSANDO_KEY):]
                if nvis == 1:
                    t = 0.0
                else:
                    dist_bottom = (nvis - 1 - idx)
                    t = (dist_bottom / (nvis - 1)) * 0.92
                cor_base = self._cor_por_quem(quem)
                cor = self._interp_color(cor_base, bg, t)
                tag = f"msg_{idx}"
                self.chat_box.insert("end", f"{texto}\n\n", (tag,))
                self.chat_box.tag_config(tag, foreground=cor)
            self.chat_box.see("end")
            self.chat_box.configure(state="disabled")
        except tk.TclError:
            pass


# ========== APP (orchestrador) ==========
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


class JarvisApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.withdraw()  # root invisivel - serve so de event loop
        self.audio = AudioAnalyzer()
        self.mode_controller = ModeController() if TEM_SECURITY_CORE else None
        self.workspace = WorkspaceManager() if TEM_WORKSPACE_CORE else None
        self._monitor_window = None
        self._monitor_dir = Path.home() / "Jarvis" / "cache" / "monitor"
        self._monitor_dir.mkdir(parents=True, exist_ok=True)
        self._monitor_last_path = None
        self._monitor_last_caption = "Monitor aguardando atividade"
        self._monitor_poll_job = None
        self._monitor_active_state = "idle"
        if self.workspace is not None:
            try:
                self.workspace.ensure()
            except Exception:
                pass

        # Janelas filhas
        self.gadget = OrbGadget(self)
        self.expanded = ExpandedChat(self)

        # Atalho global
        self.listener_atalho = None
        self._setup_atalho_global()

        # Guarda re-entrancia: True enquanto uma phrase-skill esta rodando.
        # Evita que um segundo trigger (voz ou texto) dispare outro Chromium
        # sobre o mesmo user_data_dir -> causa comum de "looping".
        self._skill_em_andamento = False
        self._pending_conversation_action = None

        # Primeira mensagem no chat (fica pronto pra quando abrir).
        # Le motor real do tts_engine.txt - nao confia no default do CONFIG.
        _engine_now, _voz_now = _motor_ativo()
        _rotulo_motor = {
            "xtts": "XTTS neural (Claribel Dervla)",
            "say":  f"macOS say ({_voz_now})",
            "piper": f"Piper ({_voz_now})",
            "off": "desligada no modo Lite",
        }.get(_engine_now, f"{_engine_now}:{_voz_now}")
        self._sync_mode_ui(announce=False)
        modo_txt = self._current_mode_spec().label_pt if TEM_SECURITY_CORE else "Padrao"
        modo_carga = "Lite" if RUNTIME_MODE == "lite" else "Full"
        self.expanded.log("sistema", f"Jarvis online ({modo_carga}). Voz: {_rotulo_motor}. "
                                     f"Whisper: {'OK' if TEM_WHISPER else 'FALTANDO'}. "
                                     f"Modo: {modo_txt}.")
        self.publish_monitor_event(
            kind="status",
            message=("Monitor em espera no Lite. Use /monitor snap para captura manual."
                     if RUNTIME_MODE == "lite"
                     else "Monitor online. Clique no card para ampliar."),
            image_path=None,
        )
        self._refresh_operational_panels()

    def _current_mode(self):
        if TEM_SECURITY_CORE and self.mode_controller is not None:
            return self.mode_controller.current_mode
        return None

    def _current_mode_spec(self):
        if TEM_SECURITY_CORE and self.mode_controller is not None:
            return get_mode_spec(self.mode_controller.current_mode)
        class _Fallback:
            label_pt = "Padrao"
            short_label = "DEFAULT"
            description_pt = "Modo de compatibilidade"
            color = CONFIG['cor_orb_base']
        return _Fallback()

    def _sync_mode_ui(self, announce: bool = False):
        spec = self._current_mode_spec()
        if spec.mode == OperationMode.ADMIN:
            primary_mode = "admin"
        elif spec.mode == OperationMode.EXECUTE:
            primary_mode = "operator"
        else:
            primary_mode = "analyst"
        try:
            self.expanded.set_mode_badge(
                spec.short_label,
                spec.description_pt,
                spec.color,
                primary_mode=primary_mode,
            )
        except Exception:
            pass
        if announce:
            self.expanded.log(
                "sistema",
                f"Modo ativo: {spec.label_pt}. {spec.description_pt}.",
            )
        self._refresh_operational_panels()

    def set_primary_mode(self, primary_mode: str):
        mapping = {
            "analyst": OperationMode.RESEARCH,
            "operator": OperationMode.EXECUTE,
            "admin": OperationMode.ADMIN,
        }
        mode = mapping.get(str(primary_mode).strip().lower())
        if mode is None:
            return
        self.set_operation_mode(mode.value)

    def _run_background_shell(self, command: str):
        try:
            subprocess.Popen(
                ["bash", "-lc", command],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except Exception as e:
            self.expanded.log("erro", f"Nao consegui disparar comando de sistema: {e}")

    def restart_jarvis_services(self):
        self.expanded.log("sistema", "Reiniciando Jarvis e servicos de voz...")
        self._run_background_shell('source "$HOME/Jarvis/scripts/jarvis_rc.sh" >/dev/null 2>&1; jarvis-restart')

    def stop_jarvis_services(self):
        self.expanded.log("sistema", "Parando Jarvis e servicos de voz...")
        self._run_background_shell('source "$HOME/Jarvis/scripts/jarvis_rc.sh" >/dev/null 2>&1; jarvis-stop')

    def _workspace_stats(self):
        if self.workspace is None:
            return None
        try:
            return self.workspace.stats()
        except Exception:
            return None

    def _workspace_recent(self, limit: int = 5):
        if self.workspace is None:
            return []
        try:
            return self.workspace.recent_artifacts(limit=limit)
        except Exception:
            return []

    def _workspace_write_allowed(self, reason: str, *, admin_only: bool = False) -> bool:
        key = "workspace.admin" if admin_only else "workspace.write"
        return self._ensure_mode_for_action(key, reason)

    def _preface_for_user_input(self, texto: str) -> str:
        raw = texto.strip()
        low = raw.lower()
        if _is_open_safari_request(raw):
            return "Vou abrir o Safari."
        q = _google_query_from_text(raw)
        if q:
            return f"Vou pesquisar no Google: {q}."
        if any(low.startswith(p) for p in ("abra ", "abre ", "open ", "acessa ", "acesse ", "pesquise ", "procure ", "va para ", "vá para ")):
            return "Vou cuidar disso agora."
        if "navegador" in low or "safari" in low or "chrome" in low:
            return "Vou verificar isso no navegador."
        if "o que" in low or "como" in low or "por que" in low or "por quê" in low or "explique" in low or "defina" in low:
            return "Ok, um momento, vou checar as informacoes antes de responder."
        if raw.endswith("?"):
            return "Humm... deixa eu verificar antes de te responder."
        return "Ok, um momento. Vou verificar isso agora."

    def _say_and_log(self, texto: str):
        self.expanded.log("jarvis", texto)
        self.set_estado("falando")
        falar(texto)
        self.after(200, self._esperar_fim_fala)

    def _open_safari_urls(self, urls: list[str]):
        ok_count = 0
        errors = []
        for url in urls:
            url = str(url or "").strip()
            if not url:
                continue
            try:
                proc = subprocess.run(
                    ["/usr/bin/open", "-b", "com.apple.Safari", url],
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                if proc.returncode != 0:
                    msg = (proc.stderr or proc.stdout or "").strip()
                    # Fallback: deixa o macOS escolher o handler da URL.
                    proc = subprocess.run(
                        ["/usr/bin/open", url],
                        capture_output=True,
                        text=True,
                        timeout=8,
                    )
                    if proc.returncode != 0:
                        msg2 = (proc.stderr or proc.stdout or msg or "open retornou erro").strip()
                        raise RuntimeError(msg2)
                ok_count += 1
                time.sleep(0.2)
            except Exception as e:
                errors.append(f"{url}: {e}")

        if ok_count:
            try:
                subprocess.run(
                    ["/usr/bin/osascript", "-e", 'tell application "Safari" to activate'],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
            except Exception:
                pass
            self.after(0, lambda: self.expanded.log("sistema", f"Safari recebeu {ok_count} aba(s)."))

        if errors:
            msg = "Nao consegui abrir no Safari:\n" + "\n".join(f"- {e}" for e in errors[:3])
            self.after(0, lambda m=msg: self.expanded.log("erro", m))

    def _weather_phrase(self) -> str:
        try:
            with urlopen("https://wttr.in/?format=%C|%t", timeout=2.0) as resp:
                raw = resp.read().decode("utf-8", errors="ignore").strip()
            cond, temp = (raw.split("|", 1) + [""])[:2]
            cond_low = cond.lower()
            if any(k in cond_low for k in ("rain", "shower", "drizzle", "thunder")):
                clima = "chuvoso"
            elif any(k in cond_low for k in ("cloud", "overcast")):
                clima = "nublado"
            elif any(k in cond_low for k in ("clear", "sunny")):
                clima = "agradavel"
            else:
                clima = cond.lower() or "estavel"
            return f"O tempo la fora parece {clima}" + (f", {temp}" if temp else "")
        except Exception:
            return "Nao consegui confirmar o clima agora"

    def _handle_direct_intent(self, texto: str) -> bool:
        raw = texto.strip()

        if self._pending_conversation_action and _is_yes(raw):
            action = self._pending_conversation_action
            self._pending_conversation_action = None
            if action == "open_morning_routine":
                if not self._ensure_mode_for_action(
                    "skill.execute",
                    "Abrir sua rotina no Safari precisa do modo operador.",
                ):
                    self._pending_conversation_action = action
                    return True
                self._say_and_log("Perfeito. Vou abrir sua rotina basica no Safari.")
                threading.Thread(target=self._open_safari_urls, args=(ROUTINE_URLS,), daemon=True).start()
                return True

        if _is_greeting(raw):
            self._say_and_log("Estou bem, e voce? O que vamos fazer hoje?")
            return True

        if _is_qual_a_boa(raw):
            agora = datetime.now()
            dias = [
                "segunda-feira", "terca-feira", "quarta-feira",
                "quinta-feira", "sexta-feira", "sabado", "domingo",
            ]
            data = agora.strftime("%d/%m/%Y")
            hora = agora.strftime("%H:%M")
            clima = self._weather_phrase()
            self._pending_conversation_action = "open_morning_routine"
            self._say_and_log(
                f"Hoje e {dias[agora.weekday()]}, {data}. {clima}. "
                f"Sao exatamente {hora}. Gostaria que eu abra o Safari na rotina basica?"
            )
            return True

        if _is_open_safari_request(raw):
            if not self._ensure_mode_for_action(
                "skill.execute",
                "Abrir o Safari precisa do modo operador.",
            ):
                return True
            target_url = _browser_url_from_text(raw) or "https://www.google.com"
            self._say_and_log("Claro. Vou abrir o Safari.")
            threading.Thread(target=self._open_safari_urls, args=([target_url],), daemon=True).start()
            return True

        query = _google_query_from_text(raw)
        if query:
            if not self._ensure_mode_for_action(
                "skill.execute",
                "Pesquisar no Google pelo navegador precisa do modo operador.",
            ):
                return True
            url = "https://www.google.com/search?q=" + quote_plus(query)
            self._say_and_log(f"Vou pesquisar no Google: {query}.")
            threading.Thread(target=self._open_safari_urls, args=([url],), daemon=True).start()
            return True

        return False

    def _system_stats_snapshot(self):
        cpu_val = "--"
        mem_val = "--"
        load_val = "--"
        accent = CONFIG['cor_orb_base']

        try:
            if TEM_PSUTIL:
                cpu = psutil.cpu_percent(interval=None)
                mem = psutil.virtual_memory().percent
                cpu_val = f"{cpu:>3.0f}%"
                mem_val = f"{mem:>3.0f}%"
        except Exception:
            pass

        try:
            load1 = os.getloadavg()[0]
            load_val = f"{load1:.2f}"
            if cpu_val == "--":
                cpu_val = f"{load1:.1f}"
        except Exception:
            pass

        try:
            metric = 0.0
            if cpu_val.endswith("%"):
                metric = max(metric, float(cpu_val[:-1]))
            if mem_val.endswith("%"):
                metric = max(metric, float(mem_val[:-1]))
            if metric >= 85:
                accent = CONFIG['cor_erro']
            elif metric >= 60:
                accent = "#ffaa00"
        except Exception:
            pass

        return cpu_val, mem_val, load_val, accent

    def _refresh_operational_panels(self):
        try:
            cpu, mem, load, accent = self._system_stats_snapshot()
            self.expanded.set_system_stats(cpu, mem, load, accent=accent)
        except Exception:
            pass

        try:
            pending = count_pending_approvals() if TEM_SECURITY_CORE else 0
            approvals = list_approvals(limit=1, status="pending") if TEM_SECURITY_CORE else []
            top = approvals[0] if approvals else None
            if top:
                sub = f"{top.get('title','review')[:28]}\n{top.get('reason','')[:34]}"
            else:
                sub = "Nenhuma acao aguardando review"
            main = f"{pending} pendente{'s' if pending != 1 else ''}"
            self.expanded.set_approval_card(main, sub)
        except Exception:
            pass

        try:
            stats = self._workspace_stats()
            if stats:
                main = f"{stats['task_open']} open · {stats['task_in_progress']} active"
                recent = stats.get("recent") or []
                if recent:
                    top = recent[0]
                    sub = (
                        f"research {stats['research_docs']}  reports {stats['reports']}\n"
                        f"last {top.get('kind','item')}: {top.get('title','')[:22]}"
                    )
                else:
                    sub = (
                        f"research {stats['research_docs']}  reports {stats['reports']}\n"
                        f"auctions {stats['auction_files']}  memory {stats['memory_notes']}"
                    )
            else:
                main = "Workspace indisponivel"
                sub = "Gerente do workspace nao carregado"
            self.expanded.set_workspace_card(main, sub)
        except Exception:
            pass

        try:
            self.after(2000, self._refresh_operational_panels)
        except Exception:
            pass

    def _capture_screen_frame(self) -> str | None:
        path = self._monitor_dir / f"screen-{int(time.time() * 1000)}.png"
        try:
            if TEM_PIL:
                from PIL import ImageGrab  # type: ignore
                img = ImageGrab.grab()
                img.save(path)
                return str(path)
        except Exception:
            pass
        try:
            subprocess.run(
                ["screencapture", "-x", str(path)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
            if path.exists():
                return str(path)
        except Exception:
            pass
        return None

    def _monitor_tick(self):
        self._monitor_poll_job = None
        if RUNTIME_MODE == "lite":
            return
        if self._monitor_active_state not in ("pensando", "falando", "ouvindo"):
            return
        path = self._capture_screen_frame()
        if path:
            self._push_monitor_frame(path, f"Jarvis em {self._monitor_active_state}")
        try:
            self._monitor_poll_job = self.after(1800, self._monitor_tick)
        except Exception:
            self._monitor_poll_job = None

    def _set_monitor_activity_state(self, estado: str):
        self._monitor_active_state = estado
        if RUNTIME_MODE == "lite":
            if self._monitor_poll_job is not None:
                try:
                    self.after_cancel(self._monitor_poll_job)
                except Exception:
                    pass
                self._monitor_poll_job = None
            return
        if estado in ("pensando", "falando", "ouvindo"):
            if self._monitor_poll_job is None:
                try:
                    self._monitor_poll_job = self.after(250, self._monitor_tick)
                except Exception:
                    self._monitor_poll_job = None
        else:
            if self._monitor_poll_job is not None:
                try:
                    self.after_cancel(self._monitor_poll_job)
                except Exception:
                    pass
                self._monitor_poll_job = None

    def _push_monitor_frame(self, image_path: str | None, caption: str):
        if image_path and Path(image_path).exists():
            self._monitor_last_path = image_path
        if caption:
            self._monitor_last_caption = caption
        try:
            self.expanded.set_monitor_preview(self._monitor_last_path, self._monitor_last_caption)
        except Exception:
            pass
        try:
            if self._monitor_window is not None:
                self._monitor_window.update_frame(
                    image_path=self._monitor_last_path,
                    caption=self._monitor_last_caption,
                )
        except Exception:
            pass

    def publish_monitor_event(self, *, kind: str, message: str, image_path: str | None = None):
        def _apply():
            caption = f"{kind.upper()} · {message}" if kind else message
            self._push_monitor_frame(image_path, caption)
        try:
            self.after(0, _apply)
        except Exception:
            _apply()

    def show_monitor_window(self):
        try:
            if self._monitor_window is None:
                self._monitor_window = ActivityMonitorWindow(self)
            self._monitor_window.update_frame(
                image_path=self._monitor_last_path,
                caption=self._monitor_last_caption,
            )
            self._monitor_window.mostrar()
        except Exception as e:
            self.expanded.log("erro", f"Monitor visual indisponivel: {e}")

    def show_approval_summary(self):
        if not TEM_SECURITY_CORE:
            self.expanded.log("erro", f"Core de seguranca indisponivel: {_ERRO_SECURITY_CORE}")
            return
        items = list_approvals(limit=5)
        if not items:
            self.expanded.log("sistema", "Approval Center: nenhuma acao registrada ainda.")
            return
        linhas = ["Approval Center:"]
        for item in items:
            linhas.append(
                f"  - [{item.get('status','?')}] {item.get('title','?')} :: {item.get('reason','')}"
            )
        self.expanded.log("sistema", "\n".join(linhas))

    def show_workspace_summary(self):
        stats = self._workspace_stats()
        if not stats:
            msg = _ERRO_WORKSPACE_CORE if not TEM_WORKSPACE_CORE else "sem estatisticas"
            self.expanded.log("erro", f"Workspace indisponivel: {msg}")
            return
        audit_counts = count_by_level() if TEM_SECURITY_CORE else {}
        linhas = [
            "Workspace local:",
            f"  - root: {stats['root']}",
            f"  - tasks: open={stats['task_open']} active={stats['task_in_progress']} done={stats['task_done']}",
            f"  - research={stats['research_docs']} reports={stats['reports']} memory={stats['memory_notes']}",
            f"  - counties={stats['county_files']} auctions={stats['auction_files']} properties={stats['property_files']}",
            f"  - audit 24h: {audit_counts or {}}",
        ]
        recentes = stats.get("recent") or []
        if recentes:
            linhas.append("  - recent:")
            for item in recentes[:3]:
                linhas.append(f"      {item.get('kind','item')} :: {item.get('title','?')}")
        self.expanded.log("sistema", "\n".join(linhas))

    def set_operation_mode(self, mode):
        if not TEM_SECURITY_CORE or self.mode_controller is None:
            self.expanded.log("erro", f"Core de seguranca indisponivel: {_ERRO_SECURITY_CORE}")
            return
        try:
            novo = self.mode_controller.set_mode(mode)
        except Exception as e:
            self.expanded.log("erro", f"Modo invalido: {mode} ({e})")
            return
        self._sync_mode_ui(announce=True)
        return novo

    def cycle_operation_mode(self):
        if not TEM_SECURITY_CORE or self.mode_controller is None:
            return
        self.mode_controller.cycle_mode()
        self._sync_mode_ui(announce=True)

    def _allowed_modes_for_skill(self, data: dict) -> set:
        if not TEM_SECURITY_CORE:
            return set()
        raw = str(data.get("skill", {}).get("workspace_mode", "")).strip().lower()
        if raw:
            try:
                return {OperationMode(raw)}
            except Exception:
                pass

        meta = data.get("skill", {})
        combined = " ".join(
            str(x) for x in [
                meta.get("name", ""),
                meta.get("description", ""),
            ]
        ).lower()
        if any(k in combined for k in ("research", "pesquisa", "busca", "leilao", "auction")):
            return {OperationMode.RESEARCH, OperationMode.EXECUTE, OperationMode.ADMIN}
        return {OperationMode.EXECUTE, OperationMode.ADMIN}

    def _ensure_mode_for_skill(self, data: dict, skill_name: str) -> bool:
        if not TEM_SECURITY_CORE or self.mode_controller is None:
            return True
        allowed = self._allowed_modes_for_skill(data)
        atual = self.mode_controller.current_mode
        if atual in allowed:
            return True
        self._offer_mode_switch_for_action(
            allowed,
            f"Para executar {skill_name}, eu preciso do modo operador.",
        )
        return False

    def _ensure_mode_for_action(self, action_key: str, reason: str) -> bool:
        if not TEM_SECURITY_CORE or self.mode_controller is None:
            return True
        atual = self.mode_controller.current_mode
        rules = {
            "terminal.open": {OperationMode.ADMIN},
            "skill.execute": {OperationMode.EXECUTE, OperationMode.ADMIN},
            "workspace.write": {OperationMode.DRAFT, OperationMode.EXECUTE, OperationMode.ADMIN},
            "workspace.admin": {OperationMode.ADMIN},
        }
        allowed = rules.get(action_key)
        if not allowed or atual in allowed:
            return True
        self._offer_mode_switch_for_action(allowed, reason)
        return False

    def _offer_mode_switch_for_action(self, allowed: set, reason: str):
        atual = self.mode_controller.current_mode if self.mode_controller is not None else None
        alvo = None
        for candidate in (OperationMode.EXECUTE, OperationMode.ADMIN, OperationMode.RESEARCH, OperationMode.DRAFT):
            if candidate in allowed:
                alvo = candidate
                break
        alvo_spec = get_mode_spec(alvo) if alvo is not None else None
        atual_spec = get_mode_spec(atual) if atual is not None else None
        detalhe = (reason or "").strip()
        if alvo_spec and atual_spec:
            self.expanded.set_risk_badge("risk_med", f"modo {alvo_spec.label_pt.lower()} necessario")
            self.expanded.log(
                "jarvis",
                f"{detalhe} Agora voce esta no modo {atual_spec.label_pt.lower()}. "
                f"Posso assumir o modo {alvo_spec.label_pt.lower()} para continuar com seu pedido?",
            )
        else:
            self.expanded.log("jarvis", detalhe or "Posso mudar o modo para continuar?")

    # ---- estado visual ----
    def set_estado(self, estado):
        self.gadget.set_estado(estado)
        self.expanded.set_estado(estado)
        self._set_monitor_activity_state(estado)

    # ---- toggle janelas ----
    def toggle_chat(self):
        if self.expanded.visible:
            self.expanded.esconder()
        else:
            self.expanded.mostrar()

    def abrir_chat(self):
        self.expanded.mostrar()

    def esconder_chat(self):
        self.expanded.esconder()

    # ---- STOP / RESET ----
    def on_stop_reset(self):
        """Botao vermelho: interrompe TUDO e comeca de novo.

        Ordem (mais urgente primeiro):
          0. SUPERVISOR.stop_all() -> NUCLEAR: cancel_event + SIGTERM/SIGKILL
             em subprocess rastreados + psutil.children(recursive=True) +
             drena /stop do TTS. Threads verificam is_cancelled() e saem.
          1. TTS falando (processos 'say' e 'afplay')
          2. Fila de fala (drena qualquer texto pendente)
          3. Skill em andamento (Chromium do Playwright)
          4. Mic/STT (processos 'sox' e 'whisper-cli')
          5. Reseta flag _skill_em_andamento
          6. Limpa historico do LLM (interpreter.messages)
          7. Limpa chat visual
          8. Volta estado pra 'idle'
        """
        self.expanded.log("sistema", "Interrompendo tudo e resetando chat...")
        self.expanded.set_risk_badge(None)
        # Tira spinner "pensando" se estava animando
        self.expanded.remover_pensando()

        # 0. STOP NUCLEAR — antes de tudo, seta o cancel_event e mata todo
        # subprocess/child rastreado. As etapas 1-4 abaixo viram redundancia
        # de seguranca (caso algo nao tenha sido rastreado).
        if TEM_SUPERVISOR:
            try:
                stats = SUPERVISOR.stop_all(grace_period=1.5)
                # Log curto pro audit trail visual
                if stats.get("procs_sigterm", 0) or stats.get("children_killed", 0):
                    self.expanded.log("sistema",
                        f"Supervisor: {stats.get('procs_sigterm', 0)} SIGTERM, "
                        f"{stats.get('procs_sigkill', 0)} SIGKILL, "
                        f"{stats.get('children_killed', 0)} filhos mortos.")
            except Exception as _e:
                self.expanded.log("sistema", f"Supervisor falhou: {_e}")

        # 1. Mata TTS no meio da frase (say/afplay sao processos macOS)
        for proc in ("say", "afplay"):
            try:
                subprocess.run(["killall", "-9", proc],
                               check=False, timeout=2,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            except Exception:
                pass

        # 2. Drena filas de fala pendentes (input + audio pre-sintetizado)
        try:
            while not fila_fala.empty():
                try:
                    fila_fala.get_nowait()
                    fila_fala.task_done()
                except Exception:
                    break
        except Exception:
            pass
        try:
            while not fila_play.empty():
                try:
                    path = fila_play.get_nowait()
                    # apaga arquivo temp se ainda existir
                    if isinstance(path, str):
                        try:
                            Path(path).unlink()
                        except Exception:
                            pass
                    fila_play.task_done()
                except Exception:
                    break
        except Exception:
            pass
        # zera contador pro estado voltar pra idle imediato
        _zera_fala()

        # 3. Mata Chromium do Playwright (se skill rodando)
        try:
            subprocess.run(["pkill", "-9", "-f", "chrome.*playwright"],
                           check=False, timeout=3,
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        except Exception:
            pass

        # 4. Mata mic (sox) e whisper-cli se estiverem rodando
        for proc in ("sox", "whisper-cli"):
            try:
                subprocess.run(["killall", "-9", proc],
                               check=False, timeout=2,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            except Exception:
                pass

        # Para o AudioAnalyzer visual tambem
        try:
            self.audio.stop()
        except Exception:
            pass
        try:
            self.expanded.mic_btn_ativo(False)
        except Exception:
            pass

        # 5. Libera o guard de skill
        self._skill_em_andamento = False

        # 6. Reseta memoria do LLM (historico da conversa)
        try:
            if interpreter.messages:
                interpreter.messages = []
        except Exception:
            pass
        try:
            # Open Interpreter tem .reset() tambem - belt and suspenders
            interpreter.reset()
        except Exception:
            pass

        # 7. Limpa chat visual
        try:
            self.expanded.limpar_chat()
        except Exception:
            pass

        # 8. Volta estado pra idle
        self.set_estado("idle")
        self.expanded.log("sistema", "Pronto. Chat limpo, historico zerado.")

    def sair(self):
        try:
            if self.listener_atalho:
                self.listener_atalho.stop()
        except Exception:
            pass
        fila_fala.put(None)
        self.quit()
        self.destroy()

    # ---- envio texto ----
    def on_send(self):
        # tk.Text: pega do inicio ate o ultimo char antes do '\n' terminal
        texto = self.expanded.input_field.get("1.0", "end-1c").strip()
        if not texto:
            return
        self.expanded.limpar_input()
        self.expanded.set_risk_badge(None)
        self.expanded.log("voce", texto)

        # Reset do Supervisor: zera o cancel_event e remove procs finalizados.
        # Sem isso, um STOP anterior deixa cancel_event=True e a nova tarefa
        # e abortada imediatamente.
        if TEM_SUPERVISOR:
            try:
                SUPERVISOR.reset()
            except Exception:
                pass

        # Intercepta comandos /skill antes de mandar pro LLM
        if texto.startswith("/mode"):
            threading.Thread(target=self._handle_mode_command,
                             args=(texto,), daemon=True).start()
            return

        if texto.startswith("/workspace"):
            threading.Thread(target=self._handle_workspace_command,
                             args=(texto,), daemon=True).start()
            return

        if texto.startswith("/monitor"):
            threading.Thread(target=self._handle_monitor_command,
                             args=(texto,), daemon=True).start()
            return

        if texto.startswith("/skill") or texto.startswith("/skills"):
            threading.Thread(target=self._handle_skill_command,
                             args=(texto,), daemon=True).start()
            return

        if self._handle_direct_intent(texto):
            return

        # Intercepta phrase triggers (ex: "eai, qual a boa de hoje")
        trigger = match_phrase_trigger(texto)
        if trigger is not None:
            if self._skill_em_andamento:
                self.expanded.log("sistema",
                    "Ja estou rodando uma skill. Espera terminar.")
                return
            self._skill_em_andamento = True
            self.expanded.log("jarvis", self._preface_for_user_input(texto))
            threading.Thread(target=self._rodar_phrase_skill,
                             args=(trigger,), daemon=True).start()
            return

        self.expanded.log("jarvis", self._preface_for_user_input(texto))
        threading.Thread(target=self._processar, args=(texto,), daemon=True).start()

    def _handle_mode_command(self, texto: str):
        partes = texto.split(maxsplit=1)
        arg = partes[1].strip().lower() if len(partes) > 1 else ""

        if not TEM_SECURITY_CORE or self.mode_controller is None:
            self.expanded.log("erro", f"Core de seguranca indisponivel: {_ERRO_SECURITY_CORE}")
            return

        if not arg:
            atual = self._current_mode_spec()
            modos = ", ".join(spec.short_label.lower() for spec in (
                get_mode_spec(OperationMode.OBSERVE),
                get_mode_spec(OperationMode.RESEARCH),
                get_mode_spec(OperationMode.DRAFT),
                get_mode_spec(OperationMode.EXECUTE),
                get_mode_spec(OperationMode.ADMIN),
            ))
            self.expanded.log(
                "sistema",
                f"Modo atual: {atual.short_label}. {atual.description_pt}. "
                f"Disponiveis: {modos}. Uso: /mode <nome> ou clique no badge.",
            )
            return

        if arg == "next":
            self.cycle_operation_mode()
            return

        self.set_operation_mode(arg)

    def _handle_workspace_command(self, texto: str):
        partes = texto.split(maxsplit=1)
        arg = partes[1].strip().lower() if len(partes) > 1 else ""
        if arg in ("", "status", "stats"):
            self.show_workspace_summary()
            return
        if arg == "approvals":
            self.show_approval_summary()
            return
        if arg == "recent":
            items = self._workspace_recent(limit=6)
            if not items:
                self.expanded.log("sistema", "Workspace: nenhum artefato criado ainda.")
                return
            linhas = ["Recentes no workspace:"]
            for item in items:
                linhas.append(f"  - {item.get('kind','item')}: {item.get('title','?')}")
            self.expanded.log("sistema", "\n".join(linhas))
            return

        if arg.startswith("task "):
            self._handle_workspace_task_command(arg[5:].strip())
            return

        if arg.startswith("brief "):
            self._handle_workspace_brief_command(arg[6:].strip())
            return

        for prefix, kind in (("county ", "county"), ("auction ", "auction"), ("property ", "property")):
            if arg.startswith(prefix):
                self._handle_workspace_record_command(kind, arg[len(prefix):].strip())
                return

        self.expanded.log(
            "sistema",
            "Comandos de workspace:\n"
            "  /workspace           - resumo do workspace local\n"
            "  /workspace stats     - mesmo resumo\n"
            "  /workspace approvals - fila de approvals recentes\n"
            "  /workspace recent    - artefatos recentes\n"
            "  /workspace task new <titulo>\n"
            "  /workspace task list\n"
            "  /workspace task start <id-ou-slug>\n"
            "  /workspace task done <id-ou-slug>\n"
            "  /workspace brief <tema>\n"
            "  /workspace county <nome>\n"
            "  /workspace auction <nome>\n"
            "  /workspace property <endereco>",
        )

    def _handle_monitor_command(self, texto: str):
        partes = texto.split(maxsplit=1)
        arg = partes[1].strip().lower() if len(partes) > 1 else ""
        if arg in ("", "open", "show"):
            self.show_monitor_window()
            self.expanded.log("sistema", "Monitor visual aberto.")
            return
        if arg in ("snap", "capture"):
            path = self._capture_screen_frame()
            if path:
                self.publish_monitor_event(kind="snap", message="Captura manual do monitor", image_path=path)
                self.expanded.log("sistema", f"Snapshot capturado: {path}")
            else:
                self.expanded.log("erro", "Nao consegui capturar a tela atual.")
            return
        self.expanded.log(
            "sistema",
            "Comandos de monitor:\n"
            "  /monitor        - abre o monitor visual\n"
            "  /monitor snap   - captura a tela atual manualmente",
        )

    def _handle_workspace_task_command(self, arg: str):
        if self.workspace is None:
            self.expanded.log("erro", "Workspace manager indisponivel.")
            return
        if arg in ("", "list", "ls"):
            items = self.workspace.list_tasks(limit=8)
            if not items:
                self.expanded.log("sistema", "Nenhuma task criada ainda no workspace.")
                return
            linhas = ["Tasks do workspace:"]
            for item in items:
                linhas.append(
                    f"  - [{item.get('status','open')}] {item.get('title','?')} :: {item.get('id','')}"
                )
            self.expanded.log("sistema", "\n".join(linhas))
            return

        if arg.startswith("new "):
            title = arg[4:].strip()
            if not title:
                self.expanded.log("erro", "Uso: /workspace task new <titulo>")
                return
            if not self._workspace_write_allowed("Criar task no workspace requer modo Draft, Execute ou Admin."):
                return
            item = self.workspace.create_task(title, tags=["workspace", "task"])
            self.expanded.log(
                "sistema",
                f"Task criada: {item.title}\n  - path: {item.path}\n  - id: {item.metadata.get('id','')}",
            )
            self._refresh_operational_panels()
            return

        for prefix, status, label in (
            ("start ", "in_progress", "Task movida para in_progress"),
            ("done ", "done", "Task concluida"),
            ("open ", "open", "Task reaberta"),
        ):
            if arg.startswith(prefix):
                ref = arg[len(prefix):].strip()
                if not ref:
                    self.expanded.log("erro", f"Uso: /workspace task {prefix.strip()} <id-ou-slug>")
                    return
                if not self._workspace_write_allowed("Atualizar task no workspace requer modo Draft, Execute ou Admin."):
                    return
                item = self.workspace.update_task_status(ref, status)
                if not item:
                    self.expanded.log("erro", f"Task nao encontrada: {ref}")
                    return
                self.expanded.log("sistema", f"{label}: {item.title}\n  - path: {item.path}")
                self._refresh_operational_panels()
                return

        self.expanded.log(
            "sistema",
            "Uso de task:\n"
            "  /workspace task list\n"
            "  /workspace task new <titulo>\n"
            "  /workspace task start <id-ou-slug>\n"
            "  /workspace task done <id-ou-slug>\n"
            "  /workspace task open <id-ou-slug>",
        )

    def _handle_workspace_brief_command(self, subject: str):
        if self.workspace is None:
            self.expanded.log("erro", "Workspace manager indisponivel.")
            return
        if not subject:
            self.expanded.log("erro", "Uso: /workspace brief <tema>")
            return
        if not self._workspace_write_allowed("Criar research brief requer modo Draft, Execute ou Admin."):
            return
        item = self.workspace.create_research_brief(
            subject,
            category="general_research",
            objective=f"Organize a research packet for {subject}.",
        )
        self.expanded.log(
            "sistema",
            f"Research brief criado: {item.title}\n  - path: {item.path}",
        )
        self._refresh_operational_panels()

    def _handle_workspace_record_command(self, kind: str, name: str):
        if self.workspace is None:
            self.expanded.log("erro", "Workspace manager indisponivel.")
            return
        if not name:
            self.expanded.log("erro", f"Uso: /workspace {kind} <nome>")
            return
        if not self._workspace_write_allowed(f"Criar registro de {kind} requer modo Draft, Execute ou Admin."):
            return
        item = self.workspace.create_record(kind, name)
        self.expanded.log(
            "sistema",
            f"Registro criado: {item.title}\n  - tipo: {kind}\n  - path: {item.path}",
        )
        self._refresh_operational_panels()

    # ---- comandos /skill ----
    def _handle_skill_command(self, texto: str):
        if not TEM_SKILLS:
            self.expanded.log(
                "erro",
                f"Runtime de skills indisponivel: {_ERRO_SKILLS}. "
                "Rode: bash ~/Jarvis/instalar_skills.sh"
            )
            return

        partes = texto.split(maxsplit=2)
        cmd = partes[1] if len(partes) > 1 else ""

        if cmd == "" or cmd == "list" or cmd == "ls":
            skills = listar_skills()
            if not skills:
                self.expanded.log(
                    "sistema",
                    "Nenhuma skill em ~/Jarvis/skills/*.toml. "
                    "Copie um exemplo de ~/Jarvis/skills/_exemplos/ para criar a sua."
                )
                return
            linhas = ["Skills disponiveis:"]
            for s in skills:
                v = f" v{s['version']}" if s['version'] else ""
                linhas.append(f"  - {s['name']}{v}: {s['description']}")
            linhas.append("\nRodar: /skill run <nome>")
            self.expanded.log("sistema", "\n".join(linhas))
            return

        if cmd == "help" or cmd == "?":
            self.expanded.log("sistema",
                "Comandos:\n"
                "  /skill                 - lista skills\n"
                "  /skill run <nome>      - executa skill (pede OK nas acoes sensiveis)\n"
                "  /skill info <nome>     - mostra passos da skill\n"
                "  /skill exemplos        - lista exemplos pra copiar\n"
                "  /skill help            - esta ajuda\n"
                "\nMais: ~/Jarvis/skills/README.md"
            )
            return

        if cmd == "exemplos":
            base = Path.home() / "Jarvis" / "skills" / "_exemplos"
            if not base.exists():
                self.expanded.log("erro", f"Pasta de exemplos nao existe: {base}")
                return
            linhas = ["Exemplos em ~/Jarvis/skills/_exemplos/:"]
            for p in sorted(base.glob("*.toml")):
                linhas.append(f"  - {p.name}")
            linhas.append("\nPara usar: copie para ~/Jarvis/skills/<seu_nome>.toml "
                          "e edite.")
            self.expanded.log("sistema", "\n".join(linhas))
            return

        if cmd == "info":
            nome = partes[2] if len(partes) > 2 else ""
            if not nome:
                self.expanded.log("erro", "Uso: /skill info <nome>")
                return
            try:
                data = carregar_skill(nome)
            except Exception as e:
                self.expanded.log("erro", f"Nao consegui carregar '{nome}': {e}")
                return
            meta = data.get("skill", {})
            steps = data.get("step", [])
            linhas = [
                f"Skill: {meta.get('name', nome)}",
                f"Versao: {meta.get('version','-')}",
                f"Descricao: {meta.get('description','-')}",
                f"Modo: {meta.get('workspace_mode','auto')}",
                f"Sensiveis: {meta.get('requires_confirm', ['browser.click','shell','submit'])}",
                f"Passos ({len(steps)}):"
            ]
            for i, s in enumerate(steps, 1):
                acao = s.get("action","?")
                detalhe = (
                    s.get("url") or s.get("selector")
                    or s.get("cmd") or s.get("prompt") or s.get("msg") or ""
                )
                linhas.append(f"  {i}. {acao}  {detalhe}")
            self.expanded.log("sistema", "\n".join(linhas))
            return

        if cmd == "run":
            nome = partes[2] if len(partes) > 2 else ""
            if not nome:
                self.expanded.log("erro", "Uso: /skill run <nome>")
                return
            try:
                data = carregar_skill(nome)
            except Exception as e:
                self.expanded.log("erro", f"Skill nao encontrada: {e}")
                return

            if not self._ensure_mode_for_skill(data, nome):
                return

            gate = ConfirmGate(self, log_fn=self.expanded.log)
            runner = SkillRunner(
                confirm_gate=gate,
                log_fn=self.expanded.log,
                headless=False,  # navegador visivel para voce ver
                event_fn=lambda kind, msg, image: self.publish_monitor_event(
                    kind=kind, message=msg, image_path=image
                ),
            )
            self.set_estado("pensando")
            try:
                resultado = runner.executar(data)
            except Exception as e:
                self.expanded.log("erro", f"Runner falhou: {e}")
                self.set_estado("erro")
                self.after(2000, lambda: self.set_estado("idle"))
                return

            if resultado.aborted:
                self.expanded.log("sistema", f"Skill '{resultado.skill_name}' cancelada.")
            elif resultado.ok:
                self.expanded.log("sistema",
                    f"Skill '{resultado.skill_name}' OK. "
                    f"{len(resultado.steps)} passos executados.")
            else:
                self.expanded.log("erro",
                    f"Skill '{resultado.skill_name}' falhou: {resultado.erro}")
            self.set_estado("idle")
            return

        self.expanded.log("erro",
            f"Comando desconhecido: /skill {cmd}. Digite '/skill help'.")

    # ---- mic ----
    def on_mic(self):
        if not TEM_WHISPER:
            self.expanded.log("erro", "Whisper.cpp nao instalado. "
                                      "Rode ~/Jarvis/instalar_whisper.sh")
            return
        self.expanded.mic_btn_ativo(True)
        self.set_estado("ouvindo")
        self.audio.start()
        self.expanded.log("sistema", f"Ouvindo ({CONFIG['mic_segundos']}s)...")
        threading.Thread(target=self._mic_thread, daemon=True).start()

    def mic_rapido(self):
        """Disparado do menu do gadget - abre chat e grava."""
        self.abrir_chat()
        self.after(300, self.on_mic)

    def _mic_thread(self):
        texto = gravar_e_transcrever(CONFIG['mic_segundos'])
        self.audio.stop()
        self.expanded.mic_btn_ativo(False)
        if texto and not texto.startswith("["):
            self.expanded.log("voce", texto)
            if self._handle_direct_intent(texto):
                return
            # phrase trigger primeiro (antes do LLM)
            trigger = match_phrase_trigger(texto)
            if trigger is not None:
                if self._skill_em_andamento:
                    self.expanded.log("sistema",
                        "Ja estou rodando uma skill. Espera terminar.")
                    self.set_estado("idle")
                    return
                self._skill_em_andamento = True
                self._rodar_phrase_skill(trigger)
            else:
                self._processar(texto)
        else:
            self.expanded.log("erro", f"Nao entendi: {texto}")
            self.set_estado("idle")

    # ---- phrase trigger (roda skill direto em vez do LLM) ----
    def _rodar_phrase_skill(self, trigger: dict):
        """Roda a skill associada a um trigger e fala o template com o context.

        IMPORTANTE: envolvido em try/finally pra SEMPRE resetar
        self._skill_em_andamento no fim, mesmo em erro/excecao.
        Sem isso, um erro deixaria o Jarvis travado achando que ainda
        esta rodando, e todos os triggers seguintes seriam ignorados.
        """
        try:
            self._rodar_phrase_skill_impl(trigger)
        finally:
            self._skill_em_andamento = False

    def _rodar_phrase_skill_impl(self, trigger: dict):
        if not TEM_SKILLS:
            self.expanded.log(
                "erro",
                f"Skills indisponiveis: {_ERRO_SKILLS}. Rode bash ~/Jarvis/instalar_skills.sh"
            )
            self.set_estado("erro")
            self.after(2000, lambda: self.set_estado("idle"))
            return

        nome = trigger["skill"]
        try:
            data = carregar_skill(nome)
        except Exception as e:
            self.expanded.log("erro", f"Skill '{nome}' nao encontrada: {e}")
            self.set_estado("erro")
            self.after(2000, lambda: self.set_estado("idle"))
            return

        if not self._ensure_mode_for_skill(data, nome):
            self.set_estado("idle")
            return

        gate = ConfirmGate(self, log_fn=self.expanded.log)
        runner = SkillRunner(
            confirm_gate=gate,
            log_fn=self.expanded.log,
            headless=False,
            event_fn=lambda kind, msg, image: self.publish_monitor_event(
                kind=kind, message=msg, image_path=image
            ),
        )
        self.expanded.log("jarvis", f"Sim senhor, vou executar {nome}.")
        self.set_estado("pensando")
        try:
            # skip_initial_confirm=True -> por voz, sem popup de "rodar?"
            resultado = runner.executar(data, skip_initial_confirm=True)
        except Exception as e:
            self.expanded.log("erro", f"Runner falhou: {e}")
            self.set_estado("erro")
            self.after(2000, lambda: self.set_estado("idle"))
            return

        ctx = resultado.context or {}

        # --- enriquecimento: resumo do capital ---
        if "capital_raw" in ctx:
            ctx["capital_resumo"] = _resumir_capital(ctx["capital_raw"])

        # --- enriquecimento: parsing da pagina Auctions ---
        if "auctions_page_text" in ctx:
            parsed = _parse_auction_page(ctx["auctions_page_text"])
            ctx["auctions_coming_up"]     = parsed["coming_up"]     or "nenhum"
            ctx["auctions_registered"]    = parsed["registered"]    or "nenhum"
            ctx["auctions_time_register"] = parsed["time_register"] or "nenhum"
            print(
                f"[parse] coming_up={parsed['coming_up']} "
                f"registered={parsed['registered']} "
                f"time_register={parsed['time_register']}"
            )

        # --- merge de defaults pra template.format nao estourar ---
        defaults = dict(trigger.get("defaults", {}))
        for k, v in defaults.items():
            ctx.setdefault(k, v)

        if resultado.ok and not resultado.aborted:
            template = trigger.get("resposta", "Skill {_skill_name} executada.")
            try:
                fala = template.format(**ctx)
            except Exception as e:
                self.expanded.log("erro", f"Template falhou: {e}. Falando fallback.")
                fala = trigger.get("resposta_fallback", template)
            self.expanded.log("jarvis", fala)
            self.set_estado("falando")
            falar(fala)
            self.after(200, self._esperar_fim_fala)
        else:
            fallback = trigger.get("resposta_fallback",
                                   f"A skill {nome} nao completou.")
            self.expanded.log("erro",
                f"Skill '{nome}' falhou: {resultado.erro or 'abortada'}")
            self.set_estado("falando")
            falar(fallback)
            self.after(200, self._esperar_fim_fala)

    # ---- processar via LLM (STREAMING) ----
    def _processar(self, texto):
        self.set_estado("pensando")
        # Feedback visual no chat enquanto LLM mastiga a resposta.
        # Sem isso, LLM local (Qwen 7B) leva 3-15s e parece travado.
        self.expanded.mostrar_pensando("pensando")

        # Filler sonoro imediato ("hum deixa eu pensar...") enquanto o Qwen
        # produz o 1o token (3-4s no M4). Tapa o silencio, nao sobrepoe com
        # a resposta real - o pipeline garante ordem.
        # So toca se pipeline esta vazio (evita empilhar filler se usuario
        # manda 2 perguntas rapidas).
        try:
            if CONFIG.get("tts_fillers") and not _fala_pendente():
                idioma_user = _detectar_idioma(texto)
                tocar_filler(idioma_user)
        except Exception:
            pass

        try:
            # STREAMING: consome tokens do LLM incrementalmente e joga
            # sentencas completas no pipeline de TTS conforme saem. Jarvis
            # comeca a falar enquanto Qwen ainda ta gerando -> latencia
            # percebida vai de 3-15s pra ~1s ate a 1a fala.
            #
            # DIAGNOSTICO: em alguns setups o OpenInterpreter (+ Ollama) nao
            # honra stream=True de verdade - ele acumula tudo e yielda 1 chunk
            # gigante no final. Logamos metricas pra saber o que ta rolando.
            resposta_total = ""
            buffer = ""
            primeira_fala_emitida = False
            riscos_emitidos = set()
            t_start = time.time()
            t_primeiro_chunk = None
            t_primeira_fala = None
            num_chunks = 0
            num_deltas = 0
            primeiro_tipo = None

            def _mudar_indicador_pra_voz():
                """Troca 'pensando' -> 'sintetizando voz' (XTTS) ou some (say)."""
                engine, _ = _motor_ativo()
                if engine == "xtts":
                    self.expanded.atualizar_pensando("sintetizando voz")
                else:
                    self.expanded.remover_pensando()

            def _extrair_delta(chunk):
                """Tenta varios formatos conhecidos do OpenInterpreter:
                - {'type':'message','content':'...'}  - formato padrao
                - {'role':'assistant','type':'message','content':'...'}
                - {'role':'assistant','content':'...'}  - sem type
                - [{'role':'assistant','content':'...'}]  - lista
                - {'choices':[{'delta':{'content':'...'}}]}  - formato OpenAI raw
                Retorna string (vazia se nao achou texto util).
                """
                if chunk is None:
                    return ""
                if isinstance(chunk, str):
                    return chunk
                if isinstance(chunk, dict):
                    tipo = chunk.get("type")
                    # Ignora chunks que NAO sao texto assistente (code, console, etc)
                    if tipo in ("code", "console", "image", "confirmation"):
                        return ""
                    if tipo == "message" and chunk.get("content"):
                        c = chunk["content"]
                        return c if isinstance(c, str) else ""
                    # Formato sem type: role=assistant + content string
                    if chunk.get("role") == "assistant":
                        c = chunk.get("content", "")
                        if isinstance(c, str) and c:
                            return c
                    # Formato OpenAI raw (se passar direto do Ollama)
                    choices = chunk.get("choices")
                    if isinstance(choices, list) and choices:
                        delta = choices[0].get("delta") or choices[0].get("message") or {}
                        c = delta.get("content", "")
                        if isinstance(c, str):
                            return c
                    return ""
                if isinstance(chunk, list):
                    # Itera e concatena tudo que for assistente
                    partes = []
                    for c in chunk:
                        p = _extrair_delta(c)
                        if p:
                            partes.append(p)
                    return "".join(partes)
                return ""

            for chunk in interpreter.chat(texto, display=False, stream=True):
                num_chunks += 1
                if t_primeiro_chunk is None:
                    t_primeiro_chunk = time.time()
                    primeiro_tipo = (
                        type(chunk).__name__
                        + (
                            f" tipo={chunk.get('type', '?')}"
                            if isinstance(chunk, dict) else ""
                        )
                    )
                    ms = int((t_primeiro_chunk - t_start) * 1000)
                    print(f"[stream] 1o chunk em {ms}ms ({primeiro_tipo})")

                delta = _extrair_delta(chunk)
                if not delta:
                    continue
                num_deltas += 1

                buffer += delta
                resposta_total += delta

                sentencas, buffer = _extrair_sentencas_prontas(buffer)
                for s in sentencas:
                    fala_humana, sinais = _extract_visual_signals_and_speech(s)
                    for role, msg in sinais:
                        sig = (role, msg)
                        if sig not in riscos_emitidos:
                            riscos_emitidos.add(sig)
                            LOG_BUS.write_line(f"[risk] {msg}")
                            self.expanded.set_risk_badge(role, msg)
                    if not fala_humana:
                        continue
                    if not primeira_fala_emitida:
                        _mudar_indicador_pra_voz()
                        self.set_estado("falando")
                        primeira_fala_emitida = True
                        t_primeira_fala = time.time()
                        ms = int((t_primeira_fala - t_start) * 1000)
                        print(f"[stream] 1a sentenca emitida em {ms}ms: {fala_humana[:60]!r}")
                    spoken = falar(fala_humana)
                    if spoken:
                        self.expanded.log("jarvis", spoken)

            # LLM terminou. Flush do tail (ultima sentenca que pode nao ter
            # ".!?" no final, ou resposta inteira se veio sem pontuacao).
            tail = buffer.strip()

            # Fallback defensivo: se stream=True nao deu nada, pega do
            # messages (comportamento antigo).
            if not resposta_total.strip():
                for msg in reversed(interpreter.messages):
                    if msg.get("role") == "assistant" and msg.get("type") == "message":
                        conteudo = msg.get("content", "") or ""
                        if conteudo:
                            tail = conteudo.strip()
                        break

            if tail:
                fala_humana, sinais = _extract_visual_signals_and_speech(tail)
                for role, msg in sinais:
                    sig = (role, msg)
                    if sig not in riscos_emitidos:
                        riscos_emitidos.add(sig)
                        LOG_BUS.write_line(f"[risk] {msg}")
                        self.expanded.set_risk_badge(role, msg)
                if fala_humana:
                    if not primeira_fala_emitida:
                        _mudar_indicador_pra_voz()
                        self.set_estado("falando")
                        primeira_fala_emitida = True
                        t_primeira_fala = time.time()
                    spoken = falar(fala_humana)
                    if spoken:
                        self.expanded.log("jarvis", spoken)

            # Relatorio final: se nao houve streaming real, printamos warning.
            t_fim = time.time()
            tempo_total = int((t_fim - t_start) * 1000)
            tempo_1a_fala = (
                int((t_primeira_fala - t_start) * 1000)
                if t_primeira_fala else -1
            )
            print(
                f"[stream] fim: chunks={num_chunks} deltas={num_deltas} "
                f"total={tempo_total}ms 1a_fala={tempo_1a_fala}ms "
                f"resp_len={len(resposta_total)}"
            )
            # Heuristica: se demorou quase tanto ate a 1a fala quanto o total,
            # o stream nao foi progressivo - interpreter/Ollama segurou tudo.
            if (
                tempo_1a_fala > 0
                and tempo_total > 1500
                and tempo_1a_fala > tempo_total * 0.85
            ):
                print(
                    "[stream] AVISO: 1a fala saiu perto do fim do turno - "
                    "OpenInterpreter provavelmente nao esta streamando de verdade. "
                    "Considere bypass direto ao Ollama."
                )

            if primeira_fala_emitida:
                # Some com o indicador assim que 1a fala ja ta tocando.
                self.after(500, self.expanded.remover_pensando)
                self.after(200, self._esperar_fim_fala)
            else:
                # LLM retornou vazio - nao fala nada.
                self.expanded.remover_pensando()
                self.set_estado("idle")
        except Exception as e:
            self.expanded.remover_pensando()
            self.expanded.log("erro", f"Erro: {e}")
            self.set_estado("erro")
            self.after(2000, lambda: self.set_estado("idle"))

    def _esperar_fim_fala(self):
        # Pipeline: fala so acaba quando nao tem mais chunk pra sintetizar
        # nem pra tocar (contador _fala_em_voo cobre ambos).
        if not _fala_pendente():
            self.set_estado("idle")
        else:
            self.after(300, self._esperar_fim_fala)

    # ---- atalho global Ctrl+Alt+J ----
    def _setup_atalho_global(self):
        if not TEM_PYNPUT:
            return
        teclas_ativas = set()

        def on_press(key):
            teclas_ativas.add(key)
            ctrl_ok = any(k in teclas_ativas for k in
                          (pk.Key.ctrl, pk.Key.ctrl_l, pk.Key.ctrl_r))
            alt_ok = any(k in teclas_ativas for k in
                         (pk.Key.alt, pk.Key.alt_l, pk.Key.alt_r))
            try:
                j_ok = any(hasattr(k, 'char') and k.char and k.char.lower() == 'j'
                           for k in teclas_ativas)
            except Exception:
                j_ok = False
            if ctrl_ok and alt_ok and j_ok:
                self.after(0, self.toggle_chat)

        def on_release(key):
            teclas_ativas.discard(key)

        try:
            self.listener_atalho = pk.Listener(on_press=on_press, on_release=on_release)
            self.listener_atalho.daemon = True
            self.listener_atalho.start()
        except Exception as e:
            print(f"[Atalho] {e}")


# ========== MAIN ==========
if __name__ == "__main__":
    if "--check" in sys.argv:
        print("=== Jarvis GUI v4 (gadget mode) ===")
        print(f"customtkinter : OK")
        print(f"sounddevice   : {'OK' if TEM_AUDIO else 'FALTANDO'}")
        print(f"pynput        : {'OK' if TEM_PYNPUT else 'FALTANDO (sem atalho global)'}")
        print(f"whisper.cpp   : {'OK' if TEM_WHISPER else 'FALTANDO'}")
        eng, voz = _motor_ativo()
        print(f"TTS motor     : {eng}")
        print(f"TTS voz       : {voz}")
        print(f"Gadget        : {CONFIG['gadget_size']}px, alpha {CONFIG['gadget_alpha']}")
        print(f"Posicao       : {CONFIG['pos_file']}")
        sys.exit(0)

    if "--teste-voz" in sys.argv:
        falar("Ola. Hoje vamos revisar o workspace local. "
              "O agente esta pronto para pesquisar, organizar tarefas e ajudar com automacoes seguras.")
        fila_fala.join()
        fila_play.join()
        sys.exit(0)

    app = JarvisApp()
    try:
        app.mainloop()
    finally:
        fila_fala.put(None)
