#!/bin/bash
# P4 connection keepalive — check login status and reconnect if expired.
# Requires P4PASSWD env var or ~/.p4passwd file.

set -euo pipefail

LOG_FILE="${HOME}/.p4_keepalive.log"
MAX_LOG_LINES=500

log() {
    local timestamp
    timestamp=$(date '+%Y-%m-%d %H:%M:%S')
    echo "[$timestamp] $1" >> "$LOG_FILE"
}

truncate_log() {
    if [[ -f "$LOG_FILE" ]] && [[ $(wc -l < "$LOG_FILE") -gt $MAX_LOG_LINES ]]; then
        tail -n "$MAX_LOG_LINES" "$LOG_FILE" > "${LOG_FILE}.tmp"
        mv "${LOG_FILE}.tmp" "$LOG_FILE"
    fi
}

get_password() {
    if [[ -n "${P4PASSWD:-}" ]]; then
        echo "$P4PASSWD"
        return 0
    fi

    local passwd_file="${HOME}/.p4passwd"
    if [[ -f "$passwd_file" ]]; then
        cat "$passwd_file"
        return 0
    fi

    log "ERROR: No password source found. Set P4PASSWD env var or create ~/.p4passwd"
    return 1
}

check_and_reconnect() {
    if p4 login -s &>/dev/null; then
        log "OK: P4 session is active"
        return 0
    fi

    log "WARN: P4 session expired, attempting reconnect..."

    local password
    password=$(get_password) || return 1

    if echo "$password" | p4 login &>/dev/null; then
        log "OK: P4 reconnected successfully"
        return 0
    else
        log "ERROR: P4 reconnect failed"
        return 1
    fi
}

truncate_log
check_and_reconnect
