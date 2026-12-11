#!/usr/bin/env bash
# ============================================================================
# support-bundle.sh — Archive de diagnostic à transmettre au support.
# N'inclut ni .env ni data/settings.json (aucun secret).
#
# Usage : ./scripts/support-bundle.sh [dossier_de_sortie]
# ============================================================================

set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP_DIR"
OUT_DIR="${1:-$APP_DIR/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$OUT_DIR"

printf 'version: %s\n' "$(cat VERSION 2>/dev/null || echo inconnue)" > "$STAGE/version.txt"
uname -a >> "$STAGE/version.txt" 2>&1 || true
python3 --version >> "$STAGE/version.txt" 2>&1 || true

python3 scripts/doctor.py > "$STAGE/doctor.txt" 2>&1 || true
python3 scripts/doctor.py --json > "$STAGE/doctor.json" 2>&1 || true

if command -v docker >/dev/null 2>&1; then
    docker compose -f docker-compose.yml ps > "$STAGE/containers.txt" 2>&1 || true
    docker compose -f docker-compose.yml logs --tail 300 websearch-agent \
        > "$STAGE/app.log" 2>&1 || true
    df -h >> "$STAGE/disk.txt" 2>&1 || true
fi

ARCHIVE="$OUT_DIR/support-$STAMP.tar.gz"
tar -czf "$ARCHIVE" -C "$STAGE" .
chmod 600 "$ARCHIVE"
echo "Bundle : $ARCHIVE"
echo "Contenu : version, doctor, conteneurs, logs applicatifs, disque."
echo "Aucun secret (.env, settings.json) n'est inclus."
