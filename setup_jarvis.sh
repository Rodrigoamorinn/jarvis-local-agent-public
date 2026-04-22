#!/bin/bash
# ============================================================
#  JARVIS LOCAL - Setup Script
#  Target: Mac mini M4 / 16GB RAM / macOS Tahoe
#  Open-source setup helper
# ============================================================

set -e

echo ""
echo "=========================================="
echo "  JARVIS LOCAL - INSTALACAO"
echo "  Mac mini M4 / 16GB / macOS Tahoe"
echo "=========================================="
echo ""

# --- [1/6] Homebrew ---
if ! command -v brew &> /dev/null; then
    echo "[1/6] Instalando Homebrew..."
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    # Add brew to PATH for Apple Silicon
    echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> ~/.zprofile
    eval "$(/opt/homebrew/bin/brew shellenv)"
else
    echo "[1/6] Homebrew ja instalado OK"
fi

# --- [2/6] Ollama ---
echo ""
echo "[2/6] Instalando Ollama (motor do LLM)..."
if ! command -v ollama &> /dev/null; then
    brew install ollama
else
    echo "      Ollama ja instalado OK"
fi

# --- [3/6] Start Ollama service ---
echo ""
echo "[3/6] Iniciando servico Ollama em background..."
brew services start ollama || true
sleep 3

# --- [4/6] Download model ---
echo ""
echo "[4/6] Baixando modelo qwen2.5:7b (~4.7GB)..."
echo "      Leva 5-15 min dependendo da sua internet."
ollama pull qwen2.5:7b

# --- [5/6] Python + Open Interpreter ---
echo ""
echo "[5/6] Instalando Python e Open Interpreter..."
brew install python@3.12 || echo "Python ja instalado"

pip3 install --upgrade --break-system-packages \
    open-interpreter \
    pyautogui \
    playwright \
    rich \
    requests \
    beautifulsoup4

echo "      Instalando Chromium (para automacao web)..."
playwright install chromium

# --- [6/6] Voice (opcional) ---
echo ""
echo "[6/6] Instalando camada de voz (opcional)..."
brew install whisper-cpp || echo "whisper-cpp ja instalado"

# --- Create folders ---
mkdir -p ~/Jarvis

echo ""
echo "=========================================="
echo "  INSTALACAO COMPLETA"
echo "=========================================="
echo ""
echo "PROXIMOS PASSOS MANUAIS (importante):"
echo ""
echo "1. Abrir Ajustes do Sistema > Privacidade e Seguranca"
echo "   - Acessibilidade   -> adicionar Terminal"
echo "   - Gravacao de Tela -> adicionar Terminal"
echo "   (sem isso o agente nao consegue controlar o mouse/tela)"
echo ""
echo "2. Testar o Jarvis:"
echo "   bash ~/Jarvis/start_gui.sh"
echo ""
echo "   Ou direto pelo CLI:"
echo "   interpreter --model ollama/qwen2.5:7b"
echo ""
echo "3. Teste rapido sem agente (so o LLM):"
echo "   ollama run qwen2.5:7b"
echo ""
