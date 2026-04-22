#!/bin/bash
set -euo pipefail

JARVIS_DIR="$HOME/Jarvis"
TTS_PORT=11435
PIPER_DIR="$JARVIS_DIR/piper-models"

echo "========================================"
echo "JARVIS VOICE PROBE"
echo "========================================"
echo ""

echo "[1] XTTS"
if curl -s --max-time 2 "http://127.0.0.1:${TTS_PORT}/health" >/dev/null 2>&1; then
  echo "  - XTTS: online em :${TTS_PORT}"
else
  echo "  - XTTS: offline em :${TTS_PORT}"
fi
echo ""

echo "[2] macOS say"
if command -v say >/dev/null 2>&1; then
  echo "  - vozes relevantes:"
  say -v '?' | grep -Ei 'luciana|samantha|felipe|allison|ava|premium' | sed 's/^/    /' || true
else
  echo "  - comando say nao encontrado"
fi
echo ""

echo "[3] Piper"
if [ -d "$PIPER_DIR" ]; then
  found=0
  for f in "$PIPER_DIR"/*.onnx; do
    [ -f "$f" ] || continue
    found=1
    echo "    - $(basename "$f" .onnx)"
  done
  if [ "$found" -eq 0 ]; then
    echo "  - sem modelos .onnx em $PIPER_DIR"
  else
    echo "  - modelos acima encontrados em $PIPER_DIR"
  fi
else
  echo "  - pasta $PIPER_DIR nao existe"
fi
echo ""

echo "[4] Recomendacao pratica"
echo "  - mais natural: XTTS"
echo "  - mais rapido e ainda agradavel: say premium (se instalado)"
echo "  - melhor equilibrio local leve: Piper"
echo ""
