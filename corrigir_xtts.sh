#!/bin/bash
# =================================================================
# corrigir_xtts.sh  -  conserta XTTS de verdade (versao 2)
#
#   Problema: coqui-tts 0.27.5 (que e a default do pip) esta
#             num estado quebrado - mistura APIs antigas e novas
#             do transformers. Nao instala limpo em lugar nenhum.
#
#   Fix: desce pra coqui-tts 0.24.3 + transformers 4.46.3 (combo
#        estavel documentado e testado).
#
# Uso:
#   bash ~/Jarvis/corrigir_xtts.sh
# =================================================================

set -e

VENV="$HOME/Jarvis/venv"
PY="$VENV/bin/python"
PIP="$VENV/bin/pip"

echo "=========================================="
echo "  XTTS - Fix definitivo (coqui-tts 0.24.3)"
echo "=========================================="
echo

if [ ! -x "$PIP" ]; then
    echo "ERRO: venv do Jarvis nao encontrado em $VENV"
    exit 1
fi

echo "[1/5] Removendo versoes quebradas..."
"$PIP" uninstall -y coqui-tts transformers tokenizers huggingface-hub 2>/dev/null || true
echo

echo "[2/5] Instalando combo estavel (coqui-tts 0.24.3 + transformers 4.46.3)..."
"$PIP" install \
    "coqui-tts==0.24.3" \
    "transformers==4.46.3"
echo

echo "[3/5] Checando versoes finais:"
"$PIP" show coqui-tts 2>/dev/null | grep -E "^(Name|Version)"
"$PIP" show transformers | grep -E "^(Name|Version)"
"$PIP" show tokenizers | grep -E "^(Name|Version)"
echo

echo "[4/5] Testando imports..."
export COQUI_TOS_AGREED=1
"$PY" <<'PYEOF'
import os
os.environ['COQUI_TOS_AGREED'] = '1'
import torch
print(f'  torch: {torch.__version__} (MPS: {torch.backends.mps.is_available()})')
import transformers
print(f'  transformers: {transformers.__version__}')

# ambos os imports que ja quebraram
from transformers.pytorch_utils import isin_mps_friendly
print(f'  isin_mps_friendly: OK')

from TTS.api import TTS
print('  TTS.api: OK')
PYEOF
echo

echo "[5/5] Testando sintese (PT + EN na mesma voz)..."
"$PY" <<'PYEOF'
import os
os.environ['COQUI_TOS_AGREED'] = '1'
import torch
from TTS.api import TTS

device = 'mps' if torch.backends.mps.is_available() else 'cpu'
print(f'  device: {device}')
print('  carregando modelo (1a vez baixa ~2GB, demora)...')
tts = TTS(model_name='tts_models/multilingual/multi-dataset/xtts_v2').to(device)
print(f'  modelo OK')

print('  sintetizando PT...')
tts.tts_to_file(
    text='Ola. O Jarvis agora tem voz neural.',
    language='pt',
    speaker='Claribel Dervla',
    file_path='/tmp/xtts_test_pt.wav',
)
print('  OK /tmp/xtts_test_pt.wav')

print('  sintetizando EN...')
tts.tts_to_file(
    text='Hello. Jarvis now has neural voice.',
    language='en',
    speaker='Claribel Dervla',
    file_path='/tmp/xtts_test_en.wav',
)
print('  OK /tmp/xtts_test_en.wav')
PYEOF

echo
echo "Tocando PT..."
afplay /tmp/xtts_test_pt.wav
sleep 0.3
echo "Tocando EN (mesma voz)..."
afplay /tmp/xtts_test_en.wav

echo
echo "=========================================="
echo "  FIX OK - XTTS funcionando"
echo "=========================================="
echo
echo "Proximos passos:"
echo
echo "  # mata servidor velho (se ficou rodando sem modelo):"
echo "  pkill -f 'tts_xtts/server.py'"
echo
echo "  # sobe servidor:"
echo "  $PY $HOME/Jarvis/tts_xtts/server.py &"
echo
echo "  # testa health:"
echo "  curl http://127.0.0.1:11435/health"
echo
echo "  # ativa no Jarvis:"
echo "  echo 'xtts:default' > $HOME/Jarvis/tts_engine.txt"
echo
echo "  # reinicia Jarvis e fala algo bilingue"
echo
