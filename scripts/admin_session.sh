# Bash reads this as its rc file. Zsh sources it after the user's .zshrc.
if [ -n "${BASH_VERSION:-}" ] && [ -r "$HOME/.bashrc" ]; then
    . "$HOME/.bashrc"
fi

# Apply the selected cluster after user startup. Keep shorthand aliases, but
# resolve both native client names through the checked cluster bin directory.
unalias kubectl talosctl 2>/dev/null || true
unset -f kubectl talosctl 2>/dev/null || true
export HOMELAB_ADMIN_SESSION="$HOMELAB_SESSION_DIR"
export KUBECONFIG="$HOMELAB_SESSION_DIR/kubeconfig"
export TALOSCONFIG="$HOMELAB_SESSION_DIR/talosconfig"
export PATH="$HOMELAB_SESSION_BIN:$PATH"
readonly _admin_cluster=$HOMELAB_SESSION_CLUSTER _admin_expires=$HOMELAB_SESSION_EXPIRES
unset HOMELAB_SESSION_DIR HOMELAB_SESSION_BIN HOMELAB_SESSION_CLUSTER HOMELAB_SESSION_EXPIRES

_admin_prompt() {
    local remaining lifetime
    remaining=$((_admin_expires - $(date +%s)))
    if (( remaining <= 0 )); then
        lifetime=expired
    else
        lifetime="$((remaining / 3600))h$((remaining / 60 % 60))m"
    fi
    # A theme may replace PS1 between prompts. Strip only our previous prefix.
    PS1=${PS1#"${_admin_prefix-}"}
    _admin_prefix="[$_admin_cluster,$lifetime] "
    PS1="$_admin_prefix$PS1"
}

if [ -n "${BASH_VERSION:-}" ]; then
    PROMPT_COMMAND+=(_admin_prompt)
else
    precmd_functions+=(_admin_prompt)
fi

# A plain interactive exit closes the session successfully even after Ctrl-C.
# Keep explicit statuses and the inherited status of subshells intact.
function exit {
    local previous=$?
    if (( $# )); then
        builtin exit "$@"
    elif (( ${BASH_SUBSHELL:-0} || ${ZSH_SUBSHELL:-0} )); then
        builtin exit "$previous"
    else
        builtin exit 0
    fi
}
