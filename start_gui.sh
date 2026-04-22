#!/bin/bash
set -euo pipefail

JARVIS_DIR="$HOME/Jarvis"
VENV_PY="$JARVIS_DIR/venv/bin/python"
GUI_SCRIPT="$JARVIS_DIR/jarvis_gui.py"
TTS_SCRIPT="$JARVIS_DIR/tts_xtts/server.py"
TTS_PLIST="$HOME/Library/LaunchAgents/com.jarvis.local.tts.plist"
TTS_LABEL="com.jarvis.local.tts"
TTS_PORT=11435
RUNTIME_MODE_FILE="$JARVIS_DIR/runtime_mode.txt"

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

tts_health() {
    curl -s --max-time 1 "http://127.0.0.1:${TTS_PORT}/health" >/dev/null 2>&1
}

start_tts() {
    if tts_health; then
        return 0
    fi
    if [ -f "$TTS_PLIST" ]; then
        launchctl load "$TTS_PLIST" 2>/dev/null || true
        launchctl kickstart -k "gui/$(id -u)/$TTS_LABEL" 2>/dev/null || true
    else
        "$VENV_PY" "$TTS_SCRIPT" >/tmp/jarvis-xtts.out.log 2>/tmp/jarvis-xtts.err.log &
    fi
    echo "[jarvis] XTTS iniciado em background; GUI vai abrir enquanto a voz aquece." >&2
}

stop_tts() {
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

if [ "$(runtime_mode)" = "full" ]; then
    start_tts
else
    stop_tts
    echo "[jarvis] Modo Lite: XTTS desligado para abrir rapido." >&2
fi
"$VENV_PY" "$GUI_SCRIPT"
