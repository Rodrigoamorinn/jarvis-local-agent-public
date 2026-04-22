#!/bin/bash
# ============================================================
#  JARVIS - Instalador do Whisper.cpp (STT)
#  Uso: bash ~/Jarvis/instalar_whisper.sh
# ============================================================
set -e

JARVIS_DIR="$HOME/Jarvis"
WHISPER_DIR="$JARVIS_DIR/whisper.cpp"
MODELO="$JARVIS_DIR/whisper-models/ggml-base.bin"

echo "================================================"
echo "  JARVIS - Instalando Whisper.cpp"
echo "================================================"

# 1. Verificar dependencias
echo ""
echo "[1/5] Checando dependencias..."

if ! command -v git &> /dev/null; then
    echo "  git nao encontrado. Instalando via brew..."
    brew install git
fi

if ! command -v cmake &> /dev/null; then
    echo "  cmake nao encontrado. Instalando via brew..."
    brew install cmake
fi

if ! command -v sox &> /dev/null; then
    echo "  sox nao encontrado (usado para gravar do mic). Instalando..."
    brew install sox
fi

echo "  OK: git, cmake, sox disponiveis."

# 2. Clonar whisper.cpp se nao existe
echo ""
echo "[2/5] Clonando whisper.cpp..."
if [ ! -d "$WHISPER_DIR" ]; then
    cd "$JARVIS_DIR"
    git clone https://github.com/ggml-org/whisper.cpp.git
    echo "  OK: clonado em $WHISPER_DIR"
else
    echo "  OK: $WHISPER_DIR ja existe, pulando clone."
fi

# 3. Compilar com cmake (Metal/Core ML ativado por padrao no Mac)
echo ""
echo "[3/5] Compilando (isso pode demorar 1-2 minutos)..."
cd "$WHISPER_DIR"

# Limpa build antigo se existir e estiver incompleto
if [ -d "build" ] && [ ! -f "build/bin/whisper-cli" ]; then
    echo "  Build antigo incompleto, limpando..."
    rm -rf build
fi

cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_METAL=ON
cmake --build build --config Release -j

# 4. Verificar binario
echo ""
echo "[4/5] Verificando binario..."
if [ -f "$WHISPER_DIR/build/bin/whisper-cli" ]; then
    echo "  OK: $WHISPER_DIR/build/bin/whisper-cli"
else
    echo "  ERRO: whisper-cli nao foi gerado!"
    exit 1
fi

# 5. Verificar modelo
echo ""
echo "[5/5] Verificando modelo..."
if [ -f "$MODELO" ]; then
    TAMANHO=$(du -h "$MODELO" | cut -f1)
    echo "  OK: $MODELO ($TAMANHO)"
else
    echo "  Modelo nao encontrado, baixando ggml-base.bin..."
    mkdir -p "$JARVIS_DIR/whisper-models"
    curl -L -o "$MODELO" \
      "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin"
    echo "  OK: modelo baixado."
fi

echo ""
echo "================================================"
echo "  Whisper.cpp instalado com sucesso."
echo "  Teste: ~/Jarvis/venv/bin/python ~/Jarvis/jarvis_gui.py --check"
echo "  Rodar: ~/Jarvis/venv/bin/python ~/Jarvis/jarvis_gui.py"
echo "================================================"
