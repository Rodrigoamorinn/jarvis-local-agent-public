#!/bin/bash
# ============================================================
#  JARVIS - Instalador de dependencias do runtime de skills
#  Uso: bash ~/Jarvis/instalar_skills.sh
# ============================================================
set -e

JARVIS_DIR="$HOME/Jarvis"
VENV_PY="$JARVIS_DIR/venv/bin/python"
VENV_PIP="$JARVIS_DIR/venv/bin/pip"

echo "================================================"
echo "  JARVIS - Instalando runtime de skills"
echo "================================================"

# 1. venv
if [ ! -f "$VENV_PY" ]; then
    echo "  ERRO: venv nao encontrado em $VENV_PY"
    exit 1
fi

# 2. playwright + tomli (fallback para Python <3.11)
echo ""
echo "[1/3] Instalando pacotes Python (playwright, tomli)..."
"$VENV_PIP" install --upgrade playwright tomli

# 3. chromium (navegador do playwright)
echo ""
echo "[2/3] Baixando Chromium do Playwright (~170 MB)..."
"$VENV_PY" -m playwright install chromium

# 4. criar pastas se nao existirem
echo ""
echo "[3/3] Criando estrutura..."
mkdir -p "$JARVIS_DIR/skills"
mkdir -p "$JARVIS_DIR/skills/_exemplos"
mkdir -p "$JARVIS_DIR/skills_runtime"
mkdir -p "$JARVIS_DIR/logs"

echo ""
echo "================================================"
echo "  Runtime instalado."
echo "================================================"
echo ""
echo "COMO GUARDAR CREDENCIAIS NO KEYCHAIN:"
echo "  security add-generic-password -s jarvis-skills -a meu_user  -w 'usuario'"
echo "  security add-generic-password -s jarvis-skills -a meu_senha -w 'senha'"
echo ""
echo "TESTAR NO CHAT DO JARVIS:"
echo "  /skill              -> lista"
echo "  /skill run navegar_e_ler"
echo ""
