# ============================================================
#  JARVIS - Console helper
#
#  Carregado via:  bash --rcfile ~/Jarvis/scripts/jarvis_rc.sh -i
#  Dispara quando voce clica no icone >_ da GUI do Jarvis.
#
#  Objetivo: deixar os comandos operacionais do Jarvis a um
#  nome de funcao de distancia, sem precisar decorar paths,
#  labels de launchd ou tail -f longo.
# ============================================================

# ---- Herda o ambiente do shell do usuario (aliases, PATH, etc) ----
if [ -f "$HOME/.bashrc" ]; then . "$HOME/.bashrc"; fi
if [ -f "$HOME/.bash_profile" ]; then . "$HOME/.bash_profile"; fi
# .zshrc nao roda em bash; garantimos PATH util pro ambiente local
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

JARVIS_DIR="$HOME/Jarvis"
JARVIS_VENV="$JARVIS_DIR/venv"
JARVIS_LOG="$JARVIS_DIR/logs/jarvis.out.log"
JARVIS_ERR="$JARVIS_DIR/logs/jarvis.err.log"
AUDIT_LOG="$JARVIS_DIR/logs/security_audit.log"
if [ ! -f "$AUDIT_LOG" ] && [ -f "$JARVIS_DIR/logs/audit.jsonl" ]; then
    AUDIT_LOG="$JARVIS_DIR/logs/audit.jsonl"
fi
TTS_LOG_OUT="$HOME/Library/Logs/jarvis.tts.out.log"
TTS_LOG_ERR="$HOME/Library/Logs/jarvis.tts.err.log"
TTS_PORT=11435
LABEL_JARVIS="com.jarvis.local"
LABEL_TTS="com.jarvis.local.tts"
LAUNCHD_GUI_DOMAIN="gui/$(id -u)"
PLIST_JARVIS="$HOME/Library/LaunchAgents/${LABEL_JARVIS}.plist"
PLIST_TTS="$HOME/Library/LaunchAgents/${LABEL_TTS}.plist"
RUNTIME_MODE_FILE="$JARVIS_DIR/runtime_mode.txt"

cd "$JARVIS_DIR" 2>/dev/null

# ---- Cores pro banner ----
C_CYAN=$'\033[38;5;51m'
C_DIM=$'\033[38;5;244m'
C_GREEN=$'\033[38;5;82m'
C_YELLOW=$'\033[38;5;220m'
C_RED=$'\033[38;5;203m'
C_BOLD=$'\033[1m'
C_RST=$'\033[0m'

# ============================================================
#  FUNCOES DE CONTROLE
# ============================================================

_launchd_print() {
    launchctl print "${LAUNCHD_GUI_DOMAIN}/$1" 2>/dev/null
}

_launchd_exists() {
    _launchd_print "$1" >/dev/null
}

_launchd_pid() {
    _launchd_print "$1" | awk '/^[[:space:]]+pid = / { print $3; exit }'
}

_launchd_state() {
    _launchd_print "$1" | awk -F'= ' '/^[[:space:]]+state = / { print $2; exit }'
}

_process_pid() {
    pgrep -f "$1" 2>/dev/null | head -n 1
}

_tts_health() {
    curl -s --max-time 1 "http://127.0.0.1:$TTS_PORT/health" >/dev/null 2>&1
}

_ollama_health() {
    curl -s --max-time 1 "http://127.0.0.1:11434/api/tags" >/dev/null 2>&1
}

_runtime_mode() {
    local mode
    if [ -f "$RUNTIME_MODE_FILE" ]; then
        mode=$(tr '[:upper:]' '[:lower:]' < "$RUNTIME_MODE_FILE" | head -n 1 | tr -d '[:space:]')
    else
        mode="lite"
    fi
    case "$mode" in
        full|completo) echo "full" ;;
        *) echo "lite" ;;
    esac
}

_set_runtime_mode() {
    mkdir -p "$JARVIS_DIR"
    printf "%s\n" "$1" > "$RUNTIME_MODE_FILE"
}

_launchd_bootstrap_or_kickstart() {
    local label="$1"
    local plist="$2"
    if [ ! -f "$plist" ]; then
        return 1
    fi
    if _launchd_exists "$label"; then
        launchctl kickstart -k "${LAUNCHD_GUI_DOMAIN}/${label}" >/dev/null 2>&1 || true
    else
        launchctl bootstrap "${LAUNCHD_GUI_DOMAIN}" "$plist" >/dev/null 2>&1 \
            || launchctl load "$plist" >/dev/null 2>&1 \
            || return 1
    fi
    return 0
}

_launchd_stop_job() {
    local label="$1"
    local plist="$2"
    if _launchd_exists "$label"; then
        launchctl bootout "${LAUNCHD_GUI_DOMAIN}/${label}" >/dev/null 2>&1 \
            || launchctl unload "$plist" >/dev/null 2>&1 \
            || true
    elif [ -f "$plist" ]; then
        launchctl unload "$plist" >/dev/null 2>&1 || true
    fi
}

jarvis-status() {
    echo "${C_BOLD}Status do Jarvis${C_RST}"
    echo "${C_DIM}----------------------------------------${C_RST}"
    local gui_pid gui_launcher_pid gui_state tts_pid tts_state
    local runtime_mode
    runtime_mode=$(_runtime_mode)
    if [ "$runtime_mode" = "full" ]; then
        echo "${C_CYAN}[MODE]${C_RST} Jarvis Full        (GUI + XTTS + monitor completo)"
    else
        echo "${C_GREEN}[MODE]${C_RST} Jarvis Lite        (GUI rapida, voz neural desligada)"
    fi
    gui_pid=$(_process_pid "jarvis_gui.py")
    gui_launcher_pid=$(_launchd_pid "$LABEL_JARVIS")
    gui_state=$(_launchd_state "$LABEL_JARVIS")
    tts_pid=$(_launchd_pid "$LABEL_TTS")
    tts_state=$(_launchd_state "$LABEL_TTS")

    if [ -n "$gui_pid" ]; then
        echo "${C_GREEN}[RUN]${C_RST}  GUI Jarvis         (PID $gui_pid)"
    elif _launchd_exists "$LABEL_JARVIS"; then
        if [ "${gui_state:-}" = "running" ]; then
            if [ -n "$gui_launcher_pid" ]; then
                echo "${C_GREEN}[RUN]${C_RST}  GUI Jarvis         (launcher PID $gui_launcher_pid)"
            else
                echo "${C_GREEN}[RUN]${C_RST}  GUI Jarvis         (launchd ativo)"
            fi
        elif [ -n "$gui_launcher_pid" ]; then
            echo "${C_YELLOW}[BOOT]${C_RST} GUI Jarvis         (launcher PID $gui_launcher_pid, estado ${gui_state:-desconhecido})"
        else
            echo "${C_YELLOW}[BOOT]${C_RST} GUI Jarvis         (estado ${gui_state:-desconhecido})"
        fi
    else
        echo "${C_RED}[OFF]${C_RST}  GUI Jarvis"
    fi

    if _tts_health; then
        echo "${C_GREEN}[RUN]${C_RST}  XTTS voice server  (porta $TTS_PORT)"
    elif _launchd_exists "$LABEL_TTS"; then
        if [ "${tts_state:-}" = "running" ]; then
            if [ -n "$tts_pid" ]; then
                echo "${C_GREEN}[RUN]${C_RST}  XTTS voice server  (PID $tts_pid, aquecendo endpoint)"
            else
                echo "${C_GREEN}[RUN]${C_RST}  XTTS voice server  (launchd ativo, aquecendo endpoint)"
            fi
        elif [ -n "$tts_pid" ]; then
            echo "${C_YELLOW}[BOOT]${C_RST} XTTS voice server  (PID $tts_pid, estado ${tts_state:-desconhecido})"
        else
            echo "${C_YELLOW}[BOOT]${C_RST} XTTS voice server  (estado ${tts_state:-desconhecido})"
        fi
    else
        echo "${C_RED}[OFF]${C_RST}  XTTS voice server"
    fi

    if _tts_health; then
        echo "${C_GREEN}[OK]${C_RST}   TTS responde em :$TTS_PORT"
    elif _launchd_exists "$LABEL_TTS"; then
        echo "${C_YELLOW}[BOOT]${C_RST} TTS aquecendo / ainda nao respondeu em :$TTS_PORT"
    else
        echo "${C_YELLOW}[??]${C_RST}   TTS nao responde em :$TTS_PORT"
    fi

    if _ollama_health; then
        echo "${C_GREEN}[OK]${C_RST}   Ollama responde em :11434"
    else
        echo "${C_YELLOW}[??]${C_RST}   Ollama nao responde em :11434"
    fi
}

jarvis-stop() {
    echo "${C_YELLOW}Parando Jarvis (GUI + XTTS)...${C_RST}"
    _launchd_stop_job "$LABEL_JARVIS" "$PLIST_JARVIS"
    # Mata qualquer residual (caso tenha sido rodado manualmente)
    pkill -f "jarvis_gui.py" 2>/dev/null
    jarvis-tts-stop >/dev/null
    echo "${C_GREEN}OK.${C_RST} GUI e XTTS encerrados juntos."
}

jarvis-start() {
    _set_runtime_mode "lite"
    echo "${C_GREEN}Iniciando Jarvis Lite (GUI rapida, sem XTTS pesado)...${C_RST}"
    jarvis-tts-stop >/dev/null
    if ! _launchd_bootstrap_or_kickstart "$LABEL_JARVIS" "$PLIST_JARVIS"; then
        echo "${C_RED}[erro]${C_RST} Nao consegui iniciar o LaunchAgent da GUI."
        echo "        Verifique se existe: $PLIST_JARVIS"
    fi
    sleep 1
    jarvis-status
}

jarvis-start-full() {
    _set_runtime_mode "full"
    echo "${C_GREEN}Iniciando Jarvis Full (GUI + XTTS)...${C_RST}"
    jarvis-tts-start >/dev/null &
    if ! _launchd_bootstrap_or_kickstart "$LABEL_JARVIS" "$PLIST_JARVIS"; then
        echo "${C_RED}[erro]${C_RST} Nao consegui iniciar o LaunchAgent da GUI."
        echo "        Verifique se existe: $PLIST_JARVIS"
    fi
    sleep 1
    jarvis-status
}

jarvis-restart() {
    jarvis-stop
    sleep 1
    jarvis-start
}

jarvis-restart-full() {
    jarvis-stop
    sleep 1
    jarvis-start-full
}

jarvis-mode-lite() {
    _set_runtime_mode "lite"
    jarvis-tts-stop >/dev/null
    echo "${C_GREEN}OK.${C_RST} Modo Lite salvo. Use jarvis-restart para reabrir leve."
}

jarvis-mode-full() {
    _set_runtime_mode "full"
    echo "${C_GREEN}OK.${C_RST} Modo Full salvo. Use jarvis-restart-full para reabrir completo."
}

jarvis-tts-stop() {
    echo "${C_YELLOW}Parando XTTS voice server...${C_RST}"
    _launchd_stop_job "$LABEL_TTS" "$PLIST_TTS"
    pkill -f "tts_xtts/server.py" 2>/dev/null
    echo "${C_GREEN}OK.${C_RST}"
}

jarvis-tts-start() {
    echo "${C_GREEN}Iniciando XTTS voice server...${C_RST}"
    if ! _launchd_bootstrap_or_kickstart "$LABEL_TTS" "$PLIST_TTS"; then
        echo "${C_RED}[erro]${C_RST} Nao consegui iniciar o XTTS pelo LaunchAgent."
        echo "        Verifique se existe: $PLIST_TTS"
        return 1
    fi
    echo "XTTS aquecendo em background (~20-30s)..."
    for i in $(seq 1 35); do
        if _tts_health; then
            echo "${C_GREEN}[OK]${C_RST} XTTS pronto em ${i}s."
            return 0
        fi
        sleep 1
    done
    echo "${C_YELLOW}[??]${C_RST} XTTS ainda aquecendo ou nao respondeu em 35s."
}

jarvis-tts-restart() {
    jarvis-tts-stop
    sleep 1
    jarvis-tts-start
}

# ============================================================
#  FUNCOES DE LOG (tail -f com Ctrl+C pra sair)
# ============================================================

jarvis-log() {
    echo "${C_CYAN}Tail do log do Jarvis (Ctrl+C para sair)${C_RST}"
    tail -n 40 -f "$JARVIS_LOG" 2>/dev/null
}

jarvis-log-err() {
    echo "${C_RED}Tail do log de erros (Ctrl+C para sair)${C_RST}"
    tail -n 40 -f "$JARVIS_ERR" 2>/dev/null
}

jarvis-log-voz() {
    echo "${C_CYAN}Tail do log do XTTS (out+err, Ctrl+C para sair)${C_RST}"
    # tail dos dois arquivos ao mesmo tempo
    tail -n 40 -f "$TTS_LOG_OUT" "$TTS_LOG_ERR" 2>/dev/null
}

jarvis-log-audit() {
    echo "${C_YELLOW}Log de seguranca (decisoes do guard)${C_RST}"
    if [ ! -f "$AUDIT_LOG" ]; then
        echo "${C_YELLOW}[aviso]${C_RST} Ainda nao achei log de auditoria em:"
        echo "         $JARVIS_DIR/logs/security_audit.log"
        echo "         $JARVIS_DIR/logs/audit.jsonl"
        return 0
    fi
    if command -v jq >/dev/null 2>&1; then
        tail -n 30 "$AUDIT_LOG" 2>/dev/null | jq -C '.'
    else
        tail -n 30 "$AUDIT_LOG" 2>/dev/null
    fi
}

# ============================================================
#  DIAGNOSTICO E VERIFICACAO
# ============================================================

jarvis-check() {
    echo "${C_BOLD}Checagem rapida de integridade${C_RST}"
    echo "${C_DIM}----------------------------------------${C_RST}"

    # venv
    if [ -x "$JARVIS_VENV/bin/python" ]; then
        echo "${C_GREEN}[OK]${C_RST} venv    : $($JARVIS_VENV/bin/python --version 2>&1)"
    else
        echo "${C_RED}[FAIL]${C_RST} venv    : nao encontrado em $JARVIS_VENV"
    fi

    # modulos criticos
    "$JARVIS_VENV/bin/python" -c "import customtkinter, interpreter" 2>/dev/null \
        && echo "${C_GREEN}[OK]${C_RST} modulos : customtkinter + interpreter" \
        || echo "${C_RED}[FAIL]${C_RST} modulos : customtkinter/interpreter ausente"

    # mic
    "$JARVIS_VENV/bin/python" -c "import sounddevice as sd; d=sd.query_devices(kind='input'); print(d.get('name','?'))" 2>/dev/null \
        | xargs -I{} echo "${C_GREEN}[OK]${C_RST} mic     : {}" \
        || echo "${C_YELLOW}[??]${C_RST}   mic     : sem device default"

    # TTS porta
    if _tts_health; then
        echo "${C_GREEN}[OK]${C_RST} TTS     : responde em 127.0.0.1:$TTS_PORT"
    elif _launchd_exists "$LABEL_TTS"; then
        echo "${C_YELLOW}[BOOT]${C_RST} TTS     : launchd ativo, mas o endpoint ainda aquece"
    else
        echo "${C_RED}[FAIL]${C_RST} TTS     : nao responde em :$TTS_PORT"
    fi

    # Ollama porta (11434)
    if _ollama_health; then
        echo "${C_GREEN}[OK]${C_RST} Ollama  : responde em 127.0.0.1:11434"
    else
        echo "${C_YELLOW}[??]${C_RST} Ollama  : nao responde em :11434"
    fi

    # skills
    local n_skills
    n_skills=$(ls "$JARVIS_DIR/skills/"*.toml 2>/dev/null | wc -l | tr -d ' ')
    echo "${C_GREEN}[OK]${C_RST} skills  : $n_skills arquivos em ~/Jarvis/skills/"

    # audit log tamanho
    if [ -f "$AUDIT_LOG" ]; then
        local sz
        sz=$(du -h "$AUDIT_LOG" | cut -f1)
        echo "${C_GREEN}[OK]${C_RST} audit   : $sz em $AUDIT_LOG"
    fi
}

jarvis-tts-ping() {
    echo "${C_CYAN}Pingando TTS em 127.0.0.1:$TTS_PORT...${C_RST}"
    if curl -s --max-time 3 "http://127.0.0.1:$TTS_PORT/health"; then
        echo ""
        echo "${C_GREEN}OK.${C_RST}"
    else
        echo "${C_RED}FAIL. TTS nao respondeu.${C_RST}"
    fi
}

jarvis-voice-check() {
    local probe="$JARVIS_DIR/scripts/voice_probe.sh"
    if [ ! -f "$probe" ]; then
        echo "${C_RED}[erro] Nao achei $probe${C_RST}"
        return 1
    fi
    bash "$probe"
}

jarvis-skills() {
    echo "${C_BOLD}Skills instaladas${C_RST}"
    echo "${C_DIM}----------------------------------------${C_RST}"
    for f in "$JARVIS_DIR/skills/"*.toml "$JARVIS_DIR/skills/learned/"*.toml; do
        [ -f "$f" ] || continue
        local nome desc
        nome=$(basename "$f" .toml)
        desc=$(grep -E '^description' "$f" | head -1 | sed 's/.*= *//;s/"//g')
        printf "  ${C_GREEN}%-30s${C_RST} %s\n" "$nome" "$desc"
    done
}

jarvis-cd() {
    cd "$JARVIS_DIR"
    echo "Agora em: $JARVIS_DIR"
}

# Abre a janela de grafo visual das skills (hub-and-spoke).
# Standalone: nao depende do GUI principal do Jarvis.
jarvis-graph() {
    local py="$JARVIS_DIR/venv/bin/python"
    [ -x "$py" ] || py="python3"
    local app="$JARVIS_DIR/jarvis_skills_graph.py"
    if [ ! -f "$app" ]; then
        echo "${C_RED}[erro] Nao achei $app${C_RST}"
        return 1
    fi
    echo "${C_DIM}Abrindo grafo das skills...${C_RST}"
    "$py" "$app" &
    disown 2>/dev/null
}

jarvis-help() {
    cat <<HELP

${C_BOLD}${C_CYAN}JARVIS - Console helper${C_RST}
${C_DIM}================================================${C_RST}

${C_BOLD}Controle${C_RST}
  ${C_GREEN}jarvis-status${C_RST}        estado dos servicos principais (GUI + TTS + Ollama)
  ${C_GREEN}jarvis-start${C_RST}         inicia Jarvis Lite (GUI rapida, sem XTTS)
  ${C_GREEN}jarvis-start-full${C_RST}    inicia Jarvis Full (GUI + XTTS)
  ${C_GREEN}jarvis-stop${C_RST}          para GUI + XTTS juntos
  ${C_GREEN}jarvis-restart${C_RST}       reinicia em Lite
  ${C_GREEN}jarvis-restart-full${C_RST}  reinicia em Full
  ${C_GREEN}jarvis-mode-lite${C_RST}     salva modo Lite e derruba XTTS
  ${C_GREEN}jarvis-mode-full${C_RST}     salva modo Full
  ${C_GREEN}jarvis-tts-start${C_RST}     sobe o servidor XTTS
  ${C_GREEN}jarvis-tts-stop${C_RST}      derruba o servidor XTTS
  ${C_GREEN}jarvis-tts-restart${C_RST}   XTTS stop + start

${C_BOLD}Logs (Ctrl+C sai)${C_RST}
  ${C_GREEN}jarvis-log${C_RST}           tail do jarvis.out.log
  ${C_GREEN}jarvis-log-err${C_RST}       tail do jarvis.err.log
  ${C_GREEN}jarvis-log-voz${C_RST}       tail do XTTS (out+err)
  ${C_GREEN}jarvis-log-audit${C_RST}     ultimas 30 decisoes de seguranca

${C_BOLD}Diagnostico${C_RST}
  ${C_GREEN}jarvis-check${C_RST}         checagem rapida (venv, mic, TTS, Ollama, skills)
  ${C_GREEN}jarvis-tts-ping${C_RST}      ping no endpoint do TTS
  ${C_GREEN}jarvis-voice-check${C_RST}   compara opcoes locais de voz
  ${C_GREEN}jarvis-skills${C_RST}        lista skills instaladas + descricao
  ${C_GREEN}jarvis-graph${C_RST}         abre grafo visual das skills (janela nova)
  ${C_GREEN}jarvis-cd${C_RST}            entra em ~/Jarvis

${C_BOLD}Atalhos de dev${C_RST}
  ${C_DIM}source venv/bin/activate${C_RST}       ativa o venv
  ${C_DIM}python jarvis_gui.py${C_RST}           roda GUI em modo foreground
  ${C_DIM}bash diagnosticar_xtts.sh${C_RST}      diagnostica problema de TTS
  ${C_DIM}bash diagnosticar_loop.sh${C_RST}      diagnostica loop/travamento

${C_DIM}Rode 'jarvis-help' a qualquer momento pra ver isso de novo.${C_RST}

HELP
}

# ---- Banner de entrada ----
clear
cat <<BANNER

${C_CYAN}${C_BOLD}     _                  _        ${C_RST}
${C_CYAN}${C_BOLD}    | | __ _ _ ____   _(_)___    ${C_RST}  ${C_DIM}console $(date '+%Y-%m-%d %H:%M')${C_RST}
${C_CYAN}${C_BOLD} _  | |/ _\` | '__\ \ / / / __|  ${C_RST}
${C_CYAN}${C_BOLD}| |_| | (_| | |   \ V /| \__ \   ${C_RST}
${C_CYAN}${C_BOLD} \___/ \__,_|_|    \_/ |_|___/   ${C_RST}

BANNER
jarvis-status
echo ""
jarvis-help

# ---- Prompt customizado (identifica que esta no shell do Jarvis) ----
PS1="${C_CYAN}jarvis${C_RST} ${C_DIM}\w${C_RST} ${C_GREEN}\$${C_RST} "
