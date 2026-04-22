#!/bin/bash
# =================================================================
# instalar_xtts.sh  -  instala XTTS v2 (Coqui TTS) no Jarvis
#
#   XTTS v2 = modelo neural multilingual que fala PT e EN
#   com a MESMA voz. Roda 100% local. ~2GB de modelo na 1a rodada.
#
# O que faz:
#   1. Instala coqui-tts + torch no venv do Jarvis
#   2. Baixa o modelo (~2GB) aceitando a licensa CPML (pessoal/nao-comercial)
#   3. Faz um teste de sintese (PT + EN) pra confirmar que tudo funciona
#   4. Cria diretorio pra servidor rodar
#
# Uso:
#   bash ~/Jarvis/instalar_xtts.sh
#
# Depois de instalar, pra subir o servidor:
#   ~/Jarvis/venv/bin/python ~/Jarvis/tts_xtts/server.py
#
# Ou pra auto-start (LaunchAgent):
#   launchctl load ~/Library/LaunchAgents/com.jarvis.local.tts.plist
# =================================================================

set -e

VENV="$HOME/Jarvis/venv"
PY="$VENV/bin/python"
PIP="$VENV/bin/pip"
TTS_DIR="$HOME/Jarvis/tts_xtts"

echo "=========================================="
echo "  XTTS v2 - Instalacao no Jarvis"
echo "=========================================="
echo

# --- 1. Checagens ---
if [ ! -x "$PIP" ]; then
    echo "ERRO: venv do Jarvis nao encontrado em $VENV"
    echo "       Roda primeiro: bash ~/Jarvis/instalar.sh"
    exit 1
fi

mkdir -p "$TTS_DIR"

# --- 2. Aviso de tamanho ---
echo "ATENCAO:"
echo "  - Vai instalar ~1.5GB de pacotes pip (torch + coqui-tts)"
echo "  - Primeira sintese baixa ~2GB de modelo (cachea em ~/Library/Application Support/tts)"
echo "  - Total em disco: ~3.5GB"
echo
echo "  Licensa: Coqui CPML (uso pessoal / nao-comercial) - aceita automaticamente"
echo
read -p "Continuar? [s/N] " resp
if [[ ! "$resp" =~ ^[sSyY]$ ]]; then
    echo "abortado."
    exit 0
fi

# --- 3. Instala pacotes pip ---
echo
echo "[1/4] Instalando coqui-tts + torch no venv..."
"$PIP" install --upgrade pip
"$PIP" install -r "$TTS_DIR/requirements.txt"

# --- 4. Verifica MPS (GPU Apple Silicon) ---
echo
echo "[2/4] Checando aceleracao MPS..."
"$PY" -c "
import torch
print(f'  torch version: {torch.__version__}')
print(f'  MPS disponivel: {torch.backends.mps.is_available()}')
print(f'  MPS built: {torch.backends.mps.is_built()}')
"

# --- 5. Pre-carrega modelo (baixa ~2GB na 1a vez) ---
echo
echo "[3/4] Baixando modelo XTTS v2 (~2GB, demora 2-5min na 1a vez)..."
echo "       (vai aparecer barra de progresso do Coqui)"
export COQUI_TOS_AGREED=1
"$PY" -c "
import os
os.environ['COQUI_TOS_AGREED'] = '1'
from TTS.api import TTS
print('  carregando modelo...')
tts = TTS(model_name='tts_models/multilingual/multi-dataset/xtts_v2')
print('  modelo OK:', tts.model_name)
print('  speakers disponiveis:', len(tts.speakers) if hasattr(tts, 'speakers') else '?')
"

# --- 6. Teste de sintese (PT + EN na mesma voz) ---
echo
echo "[4/4] Teste de sintese (PT + EN com mesma voz)..."
"$PY" -c "
import os
os.environ['COQUI_TOS_AGREED'] = '1'
import torch
from TTS.api import TTS

device = 'mps' if torch.backends.mps.is_available() else 'cpu'
print(f'  device: {device}')

tts = TTS(model_name='tts_models/multilingual/multi-dataset/xtts_v2').to(device)
speaker = 'Claribel Dervla'

out_pt = '/tmp/xtts_test_pt.wav'
out_en = '/tmp/xtts_test_en.wav'

print('  sintetizando PT...')
tts.tts_to_file(
    text='Ola. O Jarvis agora tem voz neural.',
    language='pt',
    speaker=speaker,
    file_path=out_pt,
)
print(f'  OK: {out_pt}')

print('  sintetizando EN...')
tts.tts_to_file(
    text='Hello. Jarvis now has neural voice.',
    language='en',
    speaker=speaker,
    file_path=out_en,
)
print(f'  OK: {out_en}')
"

# --- 7. Toca os arquivos pra confirmar ---
echo
echo "Tocando teste PT..."
afplay /tmp/xtts_test_pt.wav
sleep 0.3
echo "Tocando teste EN (mesma voz)..."
afplay /tmp/xtts_test_en.wav

echo
echo "=========================================="
echo "  INSTALACAO OK"
echo "=========================================="
echo
echo "Proximos passos:"
echo
echo "  1. Sobe o servidor XTTS (mantem modelo em memoria):"
echo "       $PY $TTS_DIR/server.py"
echo
echo "     OU com auto-start:"
echo "       launchctl load ~/Library/LaunchAgents/com.jarvis.local.tts.plist"
echo
echo "  2. Ativa XTTS no Jarvis:"
echo "       echo 'xtts:default' > ~/Jarvis/tts_engine.txt"
echo
echo "  3. Reinicia o Jarvis. Pronto - voz neural PT+EN."
echo
echo "Pra trocar a voz (speakers built-in do XTTS v2):"
echo "  export XTTS_SPEAKER='Daisy Studious'   # feminina didatica"
echo "  export XTTS_SPEAKER='Viktor Eka'       # masculina grave"
echo "  export XTTS_SPEAKER='Aaron Dreschner'  # masculina narrativa"
echo
echo "Pra clonar sua PROPRIA voz (WAV de 6-10s limpo):"
echo "  export XTTS_SPEAKER_WAV=~/Jarvis/tts_xtts/minha_voz.wav"
echo
