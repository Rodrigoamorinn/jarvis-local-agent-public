#!/bin/bash
# ============================================================
#  JARVIS - Launcher para autostart no login
#  Chamado pelo LaunchAgent com.jarvis.local.plist
# ============================================================

LOGDIR="$HOME/Jarvis/logs"
mkdir -p "$LOGDIR"
LOG="$LOGDIR/jarvis.log"
TTS_LABEL="com.jarvis.local.tts"
TTS_PLIST="$HOME/Library/LaunchAgents/${TTS_LABEL}.plist"
TTS_PORT=11435
VENV_PY="$HOME/Jarvis/venv/bin/python"
TTS_SCRIPT="$HOME/Jarvis/tts_xtts/server.py"
RUNTIME_MODE_FILE="$HOME/Jarvis/runtime_mode.txt"

runtime_mode() {
    if [ -f "$RUNTIME_MODE_FILE" ]; then
        mode="$(tr '[:upper:]' '[:lower:]' < "$RUNTIME_MODE_FILE" | head -n 1 | tr -d '[:space:]')"
    else
        mode="lite"
    fi
    case "$mode" in
        full|completo) echo "full" ;;
        *) echo "lite" ;;
    esac
}

echo "" >> "$LOG"
echo "======================================================" >> "$LOG"
echo "--- $(date) --- Iniciando Jarvis (login autostart)" >> "$LOG"
echo "======================================================" >> "$LOG"

# PATH completo (launchd inicia com PATH minimo)
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

tts_health() {
    curl -s --max-time 1 "http://127.0.0.1:${TTS_PORT}/health" >/dev/null 2>&1
}

start_tts() {
    if tts_health; then
        echo "[login] XTTS ja esta saudavel em :$TTS_PORT" >> "$LOG"
        return 0
    fi
    echo "[login] Subindo XTTS..." >> "$LOG"
    if [ -f "$TTS_PLIST" ]; then
        launchctl load "$TTS_PLIST" 2>/dev/null || true
        launchctl kickstart -k "gui/$(id -u)/$TTS_LABEL" 2>/dev/null || true
    else
        "$VENV_PY" "$TTS_SCRIPT" >> "$LOG" 2>&1 &
    fi
    echo "[login] XTTS subiu em background; GUI vai abrir enquanto a voz aquece." >> "$LOG"
}

stop_tts() {
    echo "[login] Encerrando XTTS junto com o Jarvis..." >> "$LOG"
    if [ -f "$TTS_PLIST" ]; then
        launchctl unload "$TTS_PLIST" 2>/dev/null || true
        launchctl bootout "gui/$(id -u)/$TTS_LABEL" 2>/dev/null || true
    fi
    pkill -f "tts_xtts/server.py" 2>/dev/null || true
}

cleanup() {
    stop_tts
}

trap cleanup EXIT INT TERM

# 1. Espera Ollama ficar disponivel. Lite nao deve travar o boot.
echo "[login] Aguardando Ollama..." >> "$LOG"
OLLAMA_OK=0
MODE="$(runtime_mode)"
if [ "$MODE" = "full" ]; then
    OLLAMA_WAIT=60
else
    OLLAMA_WAIT=12
fi
for i in $(seq 1 "$OLLAMA_WAIT"); do
    if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
        echo "[login] Ollama OK em ${i}s" >> "$LOG"
        OLLAMA_OK=1
        break
    fi
    sleep 1
done

if [ "$OLLAMA_OK" = "0" ]; then
    echo "[login] AVISO: Ollama nao respondeu em ${OLLAMA_WAIT}s. Abrindo Jarvis mesmo assim." >> "$LOG"
    # Tenta abrir Ollama (se o app esta instalado)
    open -a Ollama 2>/dev/null || true
    sleep 3
fi

# 2. Verifica venv e script
SCRIPT="$HOME/Jarvis/jarvis_gui.py"

if [ ! -f "$VENV_PY" ]; then
    echo "[login] ERRO: venv nao encontrado em $VENV_PY" >> "$LOG"
    exit 1
fi
if [ ! -f "$SCRIPT" ]; then
    echo "[login] ERRO: script nao encontrado em $SCRIPT" >> "$LOG"
    exit 1
fi

# 3. Sobe XTTS apenas no modo Full. Lite abre rapido e sem voz neural pesada.
if [ "$MODE" = "full" ]; then
    start_tts
else
    echo "[login] Modo Lite: XTTS desligado para reduzir carga." >> "$LOG"
    stop_tts
fi

# 4. Abre Jarvis GUI
echo "[login] Abrindo jarvis_gui.py em modo ${MODE}..." >> "$LOG"
"$VENV_PY" "$SCRIPT" >> "$LOG" 2>&1
