#!/bin/bash
# ============================================================
#  JARVIS - Instalar autostart no login do Mac
#  Uso: bash ~/Jarvis/instalar_autostart.sh
# ============================================================
set -e

JARVIS_DIR="$HOME/Jarvis"
LAUNCHER="$JARVIS_DIR/launchers/Jarvis Project"
AGENTS_DIR="$HOME/Library/LaunchAgents"
PLIST="$AGENTS_DIR/com.jarvis.local.plist"
LABEL="com.jarvis.local"

echo "================================================"
echo "  JARVIS - Autostart no login"
echo "================================================"

# 1. Verificar arquivos necessarios
echo ""
echo "[1/4] Verificando arquivos..."
if [ ! -f "$LAUNCHER" ]; then
    echo "  ERRO: $LAUNCHER nao existe."
    echo "  (Esse script precisa estar junto do start_jarvis_login.sh)"
    exit 1
fi
chmod +x "$LAUNCHER"
mkdir -p "$JARVIS_DIR/logs"
echo "  OK: launcher pronto em $LAUNCHER"

# 2. Criar pasta dos LaunchAgents
mkdir -p "$AGENTS_DIR"

# 3. Criar plist
echo ""
echo "[2/4] Gerando LaunchAgent plist..."
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${LABEL}</string>

    <key>ProgramArguments</key>
    <array>
        <string>${LAUNCHER}</string>
    </array>

    <key>RunAtLoad</key>
    <true/>

    <key>KeepAlive</key>
    <false/>

    <key>ProcessType</key>
    <string>Interactive</string>

    <key>StandardOutPath</key>
    <string>${JARVIS_DIR}/logs/jarvis.out.log</string>

    <key>StandardErrorPath</key>
    <string>${JARVIS_DIR}/logs/jarvis.err.log</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
        <key>HOME</key>
        <string>${HOME}</string>
    </dict>
</dict>
</plist>
EOF
echo "  OK: $PLIST"

# 4. Recarregar no launchctl
echo ""
echo "[3/4] Carregando no launchctl..."
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "  OK: LaunchAgent carregado."

# 5. Dicas finais
echo ""
echo "[4/4] Pronto."
echo ""
echo "================================================"
echo "  Instalado. O Jarvis abrira sempre que voce"
echo "  fizer login no Mac."
echo "================================================"
echo ""
echo "TESTAR AGORA (sem precisar dar logout/login):"
echo "  launchctl start ${LABEL}"
echo ""
echo "VER LOGS:"
echo "  tail -f $JARVIS_DIR/logs/jarvis.log"
echo ""
echo "PARAR O PROCESSO ATUAL (sem desinstalar):"
echo "  launchctl stop ${LABEL}"
echo ""
echo "DESATIVAR O AUTOSTART (mantem o arquivo):"
echo "  launchctl unload $PLIST"
echo ""
echo "DESINSTALAR COMPLETAMENTE:"
echo "  launchctl unload $PLIST && rm $PLIST"
echo ""
