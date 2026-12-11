#!/usr/bin/env bash
# ============================================================================
# test-clean-boot.sh — Vérifie qu'une image démarre sur une base vide.
#
# Usage : ./scripts/test-clean-boot.sh [image]
# Démarre un conteneur jetable sur le port 4501, crée la base, se connecte à
# l'admin, vérifie /guides et /admin/api/diagnostic, puis nettoie.
# ============================================================================

set -euo pipefail

IMAGE="${1:-websearch-agent:latest}"
PORT="${PORT:-4501}"
NAME="wsa-clean-boot-$$"
DATA="$(mktemp -d)"
COOKIE="$(mktemp)"
PASSWORD="clean-boot-test-$RANDOM"

cleanup() {
    docker rm -f "$NAME" >/dev/null 2>&1 || true
    rm -rf "$DATA" "$COOKIE"
}
trap cleanup EXIT

fail() { printf '[clean-boot] ERREUR: %s\n' "$*" >&2; docker logs "$NAME" 2>&1 | tail -30 || true; exit 1; }

chmod 777 "$DATA"
HASH="$(docker run --rm --entrypoint python "$IMAGE" -c \
    "from argon2 import PasswordHasher; print(PasswordHasher().hash('$PASSWORD'))")"

echo "[clean-boot] démarrage de $IMAGE sur :$PORT (base vide)"
docker run -d --name "$NAME" \
    --read-only --tmpfs /tmp \
    -p "127.0.0.1:${PORT}:4500" \
    -v "$DATA:/app/data" \
    -e ENVIRONMENT=production \
    -e PUBLIC_DOCS=true \
    -e ADMIN_COOKIE_SECURE=false \
    -e ADMIN_USER=admin \
    -e "ADMIN_PASSWORD_HASH=$HASH" \
    -e PROVIDER=openrouter \
    -e OPENROUTER_API_KEY=sk-clean-boot-test \
    -e SEARXNG_URL=http://127.0.0.1:9 \
    "$IMAGE" >/dev/null

for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then break; fi
    sleep 1
done

health="$(curl -fsS "http://127.0.0.1:${PORT}/health" 2>/dev/null)" || fail "/health injoignable"
printf '%s' "$health" | grep -q '"status":"ok"' || fail "/health: $health"
printf '%s' "$health" | grep -q '"version"' || fail "/health sans version"

[ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${PORT}/admin/login.html")" = "200" ] \
    || fail "page de login indisponible"
curl -fsS "http://127.0.0.1:${PORT}/guides" | grep -q "Documentation" || fail "/guides indisponible"
curl -fsS "http://127.0.0.1:${PORT}/guides/file/API.md" | grep -q "API" || fail "/guides/file/API.md indisponible"

login="$(curl -fsS -c "$COOKIE" -H 'Content-Type: application/json' \
    -d "{\"username\":\"admin\",\"password\":\"$PASSWORD\"}" \
    "http://127.0.0.1:${PORT}/admin/api/login")" || fail "login admin refusé"
printf '%s' "$login" | grep -q '"authenticated"' || fail "login: $login"

curl -fsS -b "$COOKIE" "http://127.0.0.1:${PORT}/admin/api/diagnostic" \
    | grep -q '"version"' || fail "diagnostic admin indisponible"
[ "$(curl -s -o /dev/null -w '%{http_code}' -b "$COOKIE" "http://127.0.0.1:${PORT}/admin/api/feedback")" = "200" ] \
    || fail "feedback admin indisponible"

[ -f "$DATA/threads.db" ] || fail "base threads.db non créée"
[ -f "$DATA/settings.json" ] || fail "settings.json non créé"

echo "[clean-boot] OK : base vide, migrations, login, guides, diagnostic, feedback"
