#!/usr/bin/env bash
# ============================================================================
# deploy.sh — Déploiement Docker avec sauvegarde et rollback automatique.
#
# Usage : ./scripts/deploy.sh
# Variables :
#   HEALTH_URL   (defaut http://127.0.0.1:4500/health)
#   HEALTH_TRIES (defaut 40 essais de 2 s)
#   SKIP_BACKUP  (1 pour sauter la sauvegarde pré-déploiement)
# ============================================================================

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

COMPOSE=(docker compose -f docker-compose.yml)
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:4500/health}"
HEALTH_TRIES="${HEALTH_TRIES:-40}"
IMAGE="websearch-agent:latest"
ROLLBACK_IMAGE="websearch-agent:rollback"

log() { printf '[deploy] %s\n' "$*"; }
fail() { printf '[deploy] ERREUR: %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || fail "docker introuvable"
docker compose version >/dev/null 2>&1 || fail "docker compose introuvable"

mkdir -p backups
if [ "${SKIP_BACKUP:-0}" != "1" ]; then
    log "sauvegarde pré-déploiement"
    ./backup.sh "backups/predeploy-$(date +%Y%m%d-%H%M%S)" >/dev/null \
        || fail "sauvegarde impossible, déploiement annulé"
else
    log "sauvegarde ignorée (SKIP_BACKUP=1)"
fi

if docker image inspect "$IMAGE" >/dev/null 2>&1; then
    log "image actuelle conservée pour rollback"
    docker tag "$IMAGE" "$ROLLBACK_IMAGE"
else
    log "aucune image précédente (premier déploiement)"
fi

log "build de l'image"
GIT_COMMIT="$(git rev-parse --short=12 HEAD 2>/dev/null || true)"
"${COMPOSE[@]}" build --build-arg GIT_COMMIT="$GIT_COMMIT" websearch-agent || fail "build échoué"

log "démarrage"
"${COMPOSE[@]}" up -d --no-build websearch-agent searxng || fail "démarrage échoué"

log "attente de $HEALTH_URL"
for _ in $(seq 1 "$HEALTH_TRIES"); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
        log "déploiement OK"
        ./scripts/smoke.sh || fail "smoke test échoué"
        exit 0
    fi
    sleep 2
done

log "health check échoué, rollback"
"${COMPOSE[@]}" logs --tail 40 websearch-agent >&2 || true
if docker image inspect "$ROLLBACK_IMAGE" >/dev/null 2>&1; then
    docker tag "$ROLLBACK_IMAGE" "$IMAGE"
    "${COMPOSE[@]}" up -d --no-build --force-recreate websearch-agent searxng || true
    log "image précédente restaurée"
else
    log "aucune image précédente à restaurer"
fi
exit 1
