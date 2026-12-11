#!/bin/bash
# ============================================================================
# ssl-wait.sh — Attend que le DNS de $DOMAIN resolve puis lance setup-ssl.sh.
# Variables : DOMAIN (obligatoire), APP_DIR.
# ============================================================================

APP_DIR="${APP_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
DOMAIN="${DOMAIN:?Définir DOMAIN}"
export DOMAIN
CHECK_INTERVAL=60  # secondes

echo "[ssl-wait] Demarrage — verification DNS toutes les ${CHECK_INTERVAL}s pour ${DOMAIN}"

while true; do
    IP=$(dig +short ${DOMAIN} @8.8.8.8 A 2>/dev/null | head -1)
    PUBLIC_IP=$(curl -s ifconfig.me 2>/dev/null)

    if [ -n "$IP" ] && [ "$IP" = "$PUBLIC_IP" ]; then
        echo "[ssl-wait] DNS resolu: ${DOMAIN} -> ${IP} (= IP publique)"
        echo "[ssl-wait] Lancement de setup-ssl.sh..."
        bash "$APP_DIR/scripts/setup-ssl.sh"
        exit 0
    fi

    if [ -n "$IP" ]; then
        echo "[ssl-wait] ${DOMAIN} -> ${IP} (attendu: ${PUBLIC_IP}) — different, retry..."
    else
        echo "[ssl-wait] ${DOMAIN} non resolu — retry..."
    fi

    sleep $CHECK_INTERVAL
done
