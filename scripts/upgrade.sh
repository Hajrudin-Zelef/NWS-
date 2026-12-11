#!/usr/bin/env bash
# ============================================================================
# upgrade.sh — Mise à jour : sauvegarde, migrations, redémarrage, health.
#
# Usage : ./scripts/upgrade.sh
# Variables : HEALTH_URL (defaut http://127.0.0.1:4500/health)
# ============================================================================

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

COMPOSE=(docker compose -f docker-compose.yml)
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:4500/health}"

log() { printf '[upgrade] %s\n' "$*"; }
fail() { printf '[upgrade] ERREUR: %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || fail "docker introuvable"
docker compose version >/dev/null 2>&1 || fail "docker compose introuvable"

mkdir -p backups
log "sauvegarde pré-mise à jour"
./backup.sh "backups/preupgrade-$(date +%Y%m%d-%H%M%S)" >/dev/null \
    || fail "sauvegarde impossible, mise à jour annulée"

log "build de la nouvelle image"
GIT_COMMIT="$(git rev-parse --short=12 HEAD 2>/dev/null || true)"
"${COMPOSE[@]}" build --build-arg GIT_COMMIT="$GIT_COMMIT" websearch-agent || fail "build échoué"

log "arrêt de l'application"
"${COMPOSE[@]}" stop websearch-agent || true

log "migrations"
"${COMPOSE[@]}" run --rm --no-deps --entrypoint python websearch-agent scripts/migrate.py \
    || fail "migration échouée (sauvegarde disponible dans backups/)"

log "redémarrage"
"${COMPOSE[@]}" up -d --no-build websearch-agent searxng || fail "redémarrage échoué"

log "attente de $HEALTH_URL"
for _ in $(seq 1 40); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
        log "mise à jour OK"
        ./scripts/smoke.sh || fail "smoke test échoué"
        exit 0
    fi
    sleep 2
done

fail "health check échoué — restaurez avec ./scripts/rollback.sh backups/<archive>.tar.gz"
