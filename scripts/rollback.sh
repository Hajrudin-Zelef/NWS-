#!/usr/bin/env bash
# ============================================================================
# rollback.sh — Retour arrière : restaure une sauvegarde puis redémarre.
#
# Usage : ./scripts/rollback.sh backups/preupgrade-YYYYmmdd-HHMMSS.tar.gz
# ============================================================================

set -euo pipefail

BACKUP="${1:?Usage: ./scripts/rollback.sh backups/<archive>.tar.gz}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

COMPOSE=(docker compose -f docker-compose.yml)
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:4500/health}"

log() { printf '[rollback] %s\n' "$*"; }
fail() { printf '[rollback] ERREUR: %s\n' "$*" >&2; exit 1; }

[ -f "$BACKUP" ] || fail "archive introuvable: $BACKUP"

log "restauration de $BACKUP"
./restore.sh "$BACKUP" || fail "restauration échouée"

log "redémarrage"
"${COMPOSE[@]}" up -d --build websearch-agent searxng || fail "redémarrage échoué"

log "attente de $HEALTH_URL"
for _ in $(seq 1 40); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
        log "rollback OK"
        exit 0
    fi
    sleep 2
done

fail "health check toujours en échec après rollback"
