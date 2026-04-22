#!/bin/bash
# =================================================================
# diagnosticar_xtts.sh  -  mostra o que esta quebrado no XTTS
#
#   Responde:
#   1. Servidor esta rodando?
#   2. Com que env vars?
#   3. Qual e o erro de verdade (tail dos logs)?
#   4. Sintese direta funciona? (bypass do Jarvis)
#
# Uso:
#   bash ~/Jarvis/diagnosticar_xtts.sh
# =================================================================

echo "=== 1. Processo do servidor XTTS ==="
pgrep -afl "tts_xtts/server.py" || echo "   (servidor NAO esta rodando)"
echo

echo "=== 2. Env vars do processo ==="
PID=$(pgrep -f "tts_xtts/server.py" | head -1)
if [ -n "$PID" ]; then
    # ps eww mostra ambiente do processo
    ps eww "$PID" | tr ' ' '\n' | grep -E "^XTTS_|^COQUI_" || echo "   (nenhum XTTS_* / COQUI_* no env do processo)"
else
    echo "   (sem pid, pula)"
fi
echo

echo "=== 3. Arquivo minha_voz.wav - existe e tem formato ok? ==="
VOZ="$HOME/Jarvis/tts_xtts/minha_voz.wav"
if [ -f "$VOZ" ]; then
    echo "   SIM existe: $VOZ ($(du -h "$VOZ" | cut -f1))"
    echo
    echo "   Metadata (afinfo):"
    afinfo "$VOZ" 2>&1 | head -20 | sed 's/^/      /'
    echo
    echo "   Requisitos do XTTS v2 para cloning:"
    echo "     - WAV mono (1 canal)"
    echo "     - 6-10 segundos (min 3s, max ~30s)"
    echo "     - 22050 Hz (ideal, mas ele resampla)"
    echo "     - PCM 16-bit"
    echo "     - Fala clara, sem musica/ruido de fundo"
    echo
    echo "   Se seu WAV nao bate com isso, converte assim:"
    echo "     sox minha_voz.wav -r 22050 -c 1 -b 16 minha_voz_ok.wav trim 0 10"
    echo "     mv minha_voz_ok.wav minha_voz.wav"
else
    echo "   NAO: $VOZ nao existe"
    echo "   -> sem esse arquivo, usa speaker default (Claribel Dervla)"
fi
echo

echo "=== 4. /health ==="
curl -s http://127.0.0.1:11435/health || echo "   (servidor nao responde)"
echo
echo

echo "=== 5. Teste de sintese direto (bypass do Jarvis) ==="
echo "   POST /speak_to_file com texto curto em PT..."
RESP=$(curl -s -w "\nHTTP_CODE=%{http_code}" -X POST http://127.0.0.1:11435/speak_to_file \
    -H "Content-Type: application/json" \
    -d '{"text": "Ola, teste de sintese.", "language": "pt", "output_path": "/tmp/xtts_debug.wav"}')
echo "$RESP"
echo

echo "=== 6. Ultimas 30 linhas do STDOUT do servidor ==="
if [ -f "$HOME/Library/Logs/jarvis.tts.out.log" ]; then
    tail -30 "$HOME/Library/Logs/jarvis.tts.out.log"
else
    echo "   (log nao existe - servidor nao foi iniciado via LaunchAgent)"
    echo "   procurando em outro lugar:"
    pgrep -fa "tts_xtts/server.py" || true
fi
echo

echo "=== 7. Ultimas 30 linhas do STDERR (onde o traceback real vai parar) ==="
if [ -f "$HOME/Library/Logs/jarvis.tts.err.log" ]; then
    tail -30 "$HOME/Library/Logs/jarvis.tts.err.log"
else
    echo "   (nao tem stderr separado - se rodou manual com '&', erro foi pro terminal)"
fi
echo

echo "=== FIM ==="
echo
echo "Se /speak_to_file retornou 500 com erro especifico, ele esta acima."
echo "Me manda a saida toda."
