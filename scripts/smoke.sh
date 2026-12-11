#!/usr/bin/env bash
# ============================================================================
# smoke.sh — Vérification post-déploiement (sans authentification).
#
# Usage : ./scripts/smoke.sh
# Variables : BASE_URL (defaut http://127.0.0.1:4500)
# ============================================================================

set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:4500}"
fail() { printf '[smoke] ERREUR: %s\n' "$*" >&2; exit 1; }

code() { curl -s -o /dev/null -w '%{http_code}' "$1"; }

health="$(curl -fsS "$BASE_URL/health" 2>/dev/null)" || fail "/health injoignable"
printf '%s' "$health" | grep -q '"status":"ok"' || fail "/health ne renvoie pas status=ok: $health"
printf '%s' "$health" | grep -q '"version"' || fail "/health sans version"

api="$(curl -fsS "$BASE_URL/api" 2>/dev/null)" || fail "/api injoignable"
printf '%s' "$api" | grep -q '"endpoints"' || fail "/api sans endpoints"

login_code="$(code "$BASE_URL/admin/login.html")"
case "$login_code" in
    200|302) ;;
    *) fail "/admin/login.html renvoie $login_code" ;;
esac

feedback_code="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE_URL/feedback" \
    -H 'Content-Type: application/json' \
    -d '{"request_id":"smoke-test","rating":"up"}')"
case "$feedback_code" in
    401|422) ;;
    *) fail "/feedback renvoie $feedback_code (attendu 401 ou 422)" ;;
esac

printf '[smoke] OK (%s)\n' "$BASE_URL"
