#!/bin/bash
# =================================================================
# diagnosticar_disco.sh  -  decide se vale ficar com XTTS
#
#   Responde 3 perguntas:
#   1. Quanto tenho livre?
#   2. O que esta comendo o espaco?
#   3. O que dou pra limpar COM SEGURANCA (sem quebrar nada)?
#
# Uso:
#   bash ~/Jarvis/diagnosticar_disco.sh
# =================================================================

echo "=========================================="
echo "  DIAGNOSTICO DE DISCO"
echo "=========================================="
echo

echo "=== 1. Espaco livre no disco principal ==="
df -h / | awk 'NR==1 || NR==2 {print "   "$0}'
echo
echo "   REGRA: XTTS precisa de pelo menos 10GB livres"
echo "          pra MPS graph cache + swap temporario."
echo

echo "=== 2. Top 10 pastas da sua home que mais pesam ==="
du -sh "$HOME"/* 2>/dev/null | sort -rh | head -10 | sed 's/^/   /'
echo

echo "=== 3. Caches do sistema (seguro pra limpar) ==="
echo
printf "   %-50s  %s\n" "Pasta" "Tamanho"
printf "   %-50s  %s\n" "-----" "-------"

check_cache() {
    local path="$1"
    local label="$2"
    if [ -d "$path" ]; then
        local size=$(du -sh "$path" 2>/dev/null | cut -f1)
        printf "   %-50s  %s\n" "$label" "$size"
    fi
}

check_cache "$HOME/Library/Caches" "~/Library/Caches (cache geral do macOS)"
check_cache "$HOME/Library/Caches/pip" "~/Library/Caches/pip (cache Python)"
check_cache "$HOME/Library/Caches/Google" "~/Library/Caches/Google (Chrome)"
check_cache "$HOME/Library/Caches/com.apple.Safari" "~/Library/Caches/Safari"
check_cache "$HOME/Downloads" "~/Downloads"
check_cache "$HOME/.Trash" "~/.Trash (lixeira)"
check_cache "$HOME/Library/Application Support/tts" "XTTS model cache (~2GB)"
check_cache "$HOME/Jarvis/browser-profiles" "Jarvis/browser-profiles (perfis Chromium)"
check_cache "$HOME/Jarvis/whisper.cpp" "Jarvis/whisper.cpp"
check_cache "$HOME/Jarvis/piper-models" "Jarvis/piper-models"
check_cache "$HOME/Library/Logs" "~/Library/Logs (logs antigos)"
echo

echo "=== 4. Arquivos gigantes (>1GB) em qualquer lugar da home ==="
echo "   (pode demorar ~30s)"
find "$HOME" -type f -size +1G 2>/dev/null | head -20 | while read f; do
    sz=$(du -h "$f" 2>/dev/null | cut -f1)
    printf "   %8s  %s\n" "$sz" "$f"
done
echo

echo "=== 5. Snapshots do Time Machine locais (comem MUITO espaco) ==="
tmutil listlocalsnapshots / 2>/dev/null | sed 's/^/   /' || echo "   (nenhum)"
echo

echo "=========================================="
echo "  COMANDOS PARA LIMPAR COM SEGURANCA"
echo "=========================================="
echo
echo "Limpar cache do pip (Python) - libera 500MB-2GB, nao quebra nada:"
echo "   rm -rf ~/Library/Caches/pip"
echo
echo "Esvaziar lixeira:"
echo "   rm -rf ~/.Trash/*"
echo
echo "Limpar logs antigos (>30 dias):"
echo "   find ~/Library/Logs -type f -mtime +30 -delete 2>/dev/null"
echo
echo "Limpar snapshots Time Machine locais (comem MUITO):"
echo "   sudo tmutil thinlocalsnapshots / 50000000000 4"
echo
echo "Limpar perfis de browser antigos (se nao precisar manter sessoes):"
echo "   rm -rf ~/Jarvis/browser-profiles"
echo
echo "NAO LIMPE (importante pro Jarvis):"
echo "   ~/Jarvis/whisper.cpp       - transcricao de voz"
echo "   ~/Jarvis/whisper-models    - modelo STT"
echo "   ~/Jarvis/venv              - ambiente Python"
echo "   ~/Library/Application Support/tts  - modelo XTTS baixado"
echo "                               (se limpar, baixa 2GB de novo)"
echo
