#!/bin/bash
# ============================================================
#  Abre no Safari 5 pesquisas do Google - uma por estado do Midwest -
#  pra tax sales auctions no PROXIMO MES.
#
#  Estados: Illinois, Indiana, Missouri, Wisconsin, Iowa.
#
#  Uso:
#    bash buscar_leiloes_midwest.sh              # proximo mes
#    bash buscar_leiloes_midwest.sh "May 2026"   # mes explicito
# ============================================================
set -e

# ---- calcula proximo mes (ex: "May 2026") ----
if [ -n "$1" ]; then
    MES_ANO="$1"
else
    # BSD date (macOS): -v+1m soma 1 mes
    MES_ANO=$(date -v+1m +"%B %Y")
fi

# Google encoding: espaco vira +
MES_ANO_ENC=$(echo "$MES_ANO" | sed 's/ /+/g')

# Estados-alvo (Midwest tax lien / tax deed markets)
ESTADOS=(Illinois Indiana Missouri Wisconsin Iowa)

# Monta URLs
URLS=()
for ESTADO in "${ESTADOS[@]}"; do
    URLS+=("https://www.google.com/search?q=tax+sales+auctions+${ESTADO}+${MES_ANO_ENC}")
done

# AppleScript - abre todas numa unica janela Safari como tabs
osascript <<EOF
tell application "Safari"
    activate
    if (count of windows) = 0 then
        make new document
    end if
    -- aba 1: reusa a aba atual
    set URL of current tab of front window to "${URLS[0]}"
    tell front window
        set current tab to (make new tab with properties {URL:"${URLS[1]}"})
        set current tab to (make new tab with properties {URL:"${URLS[2]}"})
        set current tab to (make new tab with properties {URL:"${URLS[3]}"})
        set current tab to (make new tab with properties {URL:"${URLS[4]}"})
    end tell
end tell
EOF

echo "[ok] 5 abas de busca abertas. Mes alvo: $MES_ANO"
echo "     Estados: ${ESTADOS[*]}"
