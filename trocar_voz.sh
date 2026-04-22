#!/bin/bash
# ============================================================
#  JARVIS - Trocar motor e voz do TTS
#
#  Uso:
#    bash ~/Jarvis/trocar_voz.sh xtts              # XTTS neural (default, Claribel Dervla PT+EN)
#    bash ~/Jarvis/trocar_voz.sh luciana           # macOS say -v Luciana (fallback rapido)
#    bash ~/Jarvis/trocar_voz.sh luciana-premium   # Luciana Premium (se baixada)
#    bash ~/Jarvis/trocar_voz.sh samantha          # EN-US nativa do macOS
#    bash ~/Jarvis/trocar_voz.sh alex              # EN-US masculina do macOS
#    bash ~/Jarvis/trocar_voz.sh lista             # mostra vozes say instaladas
#
#  Motor ativo fica em ~/Jarvis/tts_engine.txt
#  Formato: "engine:voz"   ex: "xtts:default" ou "say:Luciana"
# ============================================================
set -e

JARVIS_DIR="$HOME/Jarvis"
ENGINE_FILE="$JARVIS_DIR/tts_engine.txt"
VOZ="${1:-xtts}"

escrever() {
    echo "$1" > "$ENGINE_FILE"
    echo "[voz] ativa: $1"
    echo ""
    echo "Para efetivar no Jarvis que ja esta rodando:"
    echo "  launchctl stop com.jarvis.local && launchctl start com.jarvis.local"
    echo ""
    echo "Testar a voz agora sem abrir GUI:"
    echo "  ~/Jarvis/venv/bin/python ~/Jarvis/jarvis_gui.py --teste-voz"
}

testar_voz_say() {
    local nome="$1"
    say -v "$nome" -r 185 "Ola, testando a voz $nome" 2>/dev/null || {
        echo "[ERRO] voz '$nome' nao existe no seu macOS."
        echo "Rode: bash ~/Jarvis/trocar_voz.sh lista"
        exit 1
    }
}

case "$VOZ" in
    lista)
        echo "Vozes 'say' em portugues do Brasil instaladas:"
        say -v '?' | grep -E "pt_BR|pt-BR" || echo "  (nenhuma)"
        echo ""
        echo "Vozes em ingles (EN-US) instaladas:"
        say -v '?' | grep -E "en_US|en-US" | head -15
        echo ""
        echo "Para baixar Luciana Premium:"
        echo "  System Settings > Accessibility > Spoken Content >"
        echo "  System Voice > Portuguese (Brazil) > baixar 'Luciana (Premium)'"
        exit 0
        ;;

    xtts)
        # Verifica se o servidor XTTS esta de pe
        if curl -s http://127.0.0.1:11435/health | grep -q '"status": "ready"'; then
            echo "[xtts] servidor OK em :11435"
        else
            echo "[xtts] AVISO: servidor XTTS nao responde em :11435"
            echo "  Inicie com: ~/Jarvis/venv/bin/python ~/Jarvis/tts_xtts/server.py"
            echo "  Ou instale o LaunchAgent: bash ~/Jarvis/instalar_xtts.sh"
        fi
        escrever "xtts:default"
        ;;

    luciana)
        testar_voz_say "Luciana"
        escrever "say:Luciana"
        ;;

    luciana-premium)
        if say -v "Luciana (Premium)" -r 185 "teste" &>/dev/null; then
            escrever "say:Luciana (Premium)"
        elif say -v "Luciana (Enhanced)" -r 185 "teste" &>/dev/null; then
            escrever "say:Luciana (Enhanced)"
        else
            echo "[ERRO] Luciana Premium/Enhanced nao instalada."
            echo ""
            echo "Para baixar:"
            echo "  1. Apple menu > System Settings"
            echo "  2. Accessibility > Spoken Content"
            echo "  3. System Voice > gerencie vozes"
            echo "  4. Portuguese (Brazil) > clique em 'Luciana (Premium)' pra baixar (~500MB)"
            echo ""
            echo "Ativando a Luciana padrao enquanto isso..."
            testar_voz_say "Luciana"
            escrever "say:Luciana"
        fi
        ;;

    samantha)
        testar_voz_say "Samantha"
        escrever "say:Samantha"
        ;;

    alex)
        testar_voz_say "Alex"
        escrever "say:Alex"
        ;;

    *)
        # se o usuario passar um nome de voz say arbitrario (ex: "Fred"), tenta
        if say -v "$VOZ" -r 185 "teste" &>/dev/null; then
            escrever "say:$VOZ"
        else
            echo "Voz desconhecida: $VOZ"
            echo ""
            echo "Opcoes:"
            echo "  xtts                   (neural multilingue, PADRAO)"
            echo "  luciana, luciana-premium, samantha, alex"
            echo "  lista                  (mostra todas as vozes say do sistema)"
            exit 1
        fi
        ;;
esac
