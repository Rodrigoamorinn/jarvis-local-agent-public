#!/bin/bash
# ============================================================
#  JARVIS - Baixar voz do Piper (Hugging Face)
#  Uso:
#      bash ~/Jarvis/instalar_voz_piper.sh              # edresson (padrao novo)
#      bash ~/Jarvis/instalar_voz_piper.sh edresson     # idem
#      bash ~/Jarvis/instalar_voz_piper.sh faber        # volta pra faber-medium
#      bash ~/Jarvis/instalar_voz_piper.sh cadu         # tenta cadu se existir
# ============================================================
set -e

JARVIS_DIR="$HOME/Jarvis"
PIPER_DIR="$JARVIS_DIR/piper-models"
ACTIVE_FILE="$PIPER_DIR/active_voice.txt"
VOZ="${1:-edresson}"

mkdir -p "$PIPER_DIR"

baixar() {
    local subdir="$1"   # ex: pt_BR/edresson/low
    local name="$2"     # ex: pt_BR-edresson-low
    local base="https://huggingface.co/rhasspy/piper-voices/resolve/main/${subdir}"
    echo "[Piper] Baixando ${name}..."
    curl -L --fail -o "${PIPER_DIR}/${name}.onnx"       "${base}/${name}.onnx"
    curl -L --fail -o "${PIPER_DIR}/${name}.onnx.json"  "${base}/${name}.onnx.json"
    echo "${name}" > "${ACTIVE_FILE}"
    echo "[Piper] OK. Voz ativa: ${name}"
}

case "$VOZ" in
    edresson)
        baixar "pt/pt_BR/edresson/low" "pt_BR-edresson-low"
        ;;
    faber)
        baixar "pt/pt_BR/faber/medium" "pt_BR-faber-medium"
        ;;
    cadu)
        # nao ha garantia que este caminho exista no repo oficial
        baixar "pt/pt_BR/cadu/medium" "pt_BR-cadu-medium" || {
            echo "[Piper] 'cadu' nao disponivel no repo. Volte para edresson ou faber."
            exit 1
        }
        ;;
    tugao)
        baixar "pt/pt_PT/tugao/medium" "pt_PT-tugao-medium"
        ;;
    *)
        echo "Voz desconhecida: $VOZ"
        echo "Disponiveis: edresson, faber, cadu, tugao"
        exit 1
        ;;
esac

echo ""
echo "Para trocar depois:"
echo "  bash ~/Jarvis/instalar_voz_piper.sh faber"
echo ""
echo "Testar:"
echo "  ~/Jarvis/venv/bin/python ~/Jarvis/jarvis_gui.py --teste-voz"
