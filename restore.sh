#!/usr/bin/env bash
# ============================================================================
# restore.sh — Restauration d'une sauvegarde WebSearch Agent.
#
# Usage : ./restore.sh <archive.tar.gz>
# Variables :
#   APP_DIR     racine de l'application (defaut : dossier du script)
#   NO_SERVICE  1 pour ne pas arrêter/redémarrer les conteneurs
#   KEEP_ENV    1 pour conserver le .env actuel (defaut 0 = restaurer celui de l'archive)
# ============================================================================

set -euo pipefail

BACKUP="${1:?Usage: ./restore.sh <archive.tar.gz>}"
APP_DIR="${APP_DIR:-$(cd "$(dirname "$0")" && pwd)}"
NO_SERVICE="${NO_SERVICE:-0}"
KEEP_ENV="${KEEP_ENV:-0}"

fail() { printf '[restore] ERREUR: %s\n' "$*" >&2; exit 1; }

[ -f "$BACKUP" ] || fail "archive introuvable: $BACKUP"
mkdir -p "$APP_DIR/data" "$APP_DIR/logs"

TEMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TEMP_DIR"' EXIT

echo "[restore] extraction"
tar -xzf "$BACKUP" -C "$TEMP_DIR" || fail "archive illisible"
EXTRACTED="$(find "$TEMP_DIR" -maxdepth 3 -name MANIFEST.txt -print | head -1 | xargs -r dirname)"
[ -n "$EXTRACTED" ] || EXTRACTED="$TEMP_DIR"

if [ -f "$EXTRACTED/SHA256SUMS" ]; then
    echo "[restore] vérification des checksums"
    (cd "$EXTRACTED" && sha256sum -c --quiet SHA256SUMS) || fail "checksums invalides"
fi

if [ "$NO_SERVICE" != "1" ]; then
    echo "[restore] arrêt du service"
    if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1 \
        && [ -f "$APP_DIR/docker-compose.yml" ]; then
        (cd "$APP_DIR" && docker compose -f docker-compose.yml stop websearch-agent) || true
    elif command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet websearch-agent 2>/dev/null; then
        sudo systemctl stop websearch-agent || true
    fi
fi

if [ -f "$APP_DIR/.env" ]; then
    cp -p "$APP_DIR/.env" "$APP_DIR/.env.bak.$(date +%Y%m%d-%H%M%S)"
    echo "[restore] .env actuel conservé en .env.bak.*"
fi

echo "[restore] fichiers d'exploitation"
for file in docker-compose.yml Dockerfile docker-entrypoint.sh requirements.txt \
            requirements.lock.txt VERSION CHANGELOG.md install.sh backup.sh restore.sh \
            searxng-settings.example.yml websearch-agent.service; do
    if [ -f "$EXTRACTED/$file" ]; then
        cp -p "$EXTRACTED/$file" "$APP_DIR/$file"
        echo "  ok  $file"
    fi
done
if [ "$KEEP_ENV" != "1" ] && [ -f "$EXTRACTED/.env" ]; then
    cp -p "$EXTRACTED/.env" "$APP_DIR/.env"
    echo "  ok  .env"
fi
if [ -d "$EXTRACTED/scripts" ]; then
    mkdir -p "$APP_DIR/scripts"
    cp -a "$EXTRACTED/scripts/." "$APP_DIR/scripts/"
    chmod +x "$APP_DIR"/scripts/*.sh "$APP_DIR"/scripts/*.py 2>/dev/null || true
    echo "  ok  scripts/"
fi

echo "[restore] bases de données"
for db in threads.db api_calls.db metrics.db; do
    if [ -f "$EXTRACTED/data/$db" ]; then
        rm -f "$APP_DIR/data/$db-wal" "$APP_DIR/data/$db-shm"
        cp -p "$EXTRACTED/data/$db" "$APP_DIR/data/$db"
        echo "  ok  $db"
    fi
done

echo "[restore] configuration"
for file in "$EXTRACTED"/data/*.json "$EXTRACTED"/data/*.jsonl; do
    [ -e "$file" ] || continue
    cp -p "$file" "$APP_DIR/data/$(basename "$file")"
    echo "  ok  $(basename "$file")"
done

if [ -d "$EXTRACTED/data/corpus-overlay" ]; then
    rm -rf "$APP_DIR/data/corpus-overlay"
    cp -a "$EXTRACTED/data/corpus-overlay" "$APP_DIR/data/corpus-overlay"
    echo "  ok  corpus-overlay/"
fi
if [ -f "$EXTRACTED/data/corpus.sqlite" ]; then
    cp -p "$EXTRACTED/data/corpus.sqlite" "$APP_DIR/data/corpus.sqlite"
    echo "  ok  corpus.sqlite"
fi
if [ -f "$EXTRACTED/data/searxng-settings.yml" ]; then
    cp -p "$EXTRACTED/data/searxng-settings.yml" "$APP_DIR/data/searxng-settings.yml"
    echo "  ok  searxng-settings.yml"
fi
if [ -d "$EXTRACTED/data/searxng" ]; then
    cp -a "$EXTRACTED/data/searxng/." "$APP_DIR/data/searxng/"
    echo "  ok  data/searxng/"
fi

chmod 700 "$APP_DIR/data" "$APP_DIR/backups" 2>/dev/null || true
chmod 600 "$APP_DIR/.env" 2>/dev/null || true
chmod 600 "$APP_DIR/data/settings.json" 2>/dev/null || true
if [ "$(id -u)" = "0" ] && [ -d "$APP_DIR/data" ]; then
    chown -R 1000:1000 "$APP_DIR/data" || true
fi

if [ "$NO_SERVICE" != "1" ]; then
    echo "[restore] redémarrage"
    (cd "$APP_DIR" && docker compose -f docker-compose.yml up -d --build websearch-agent) \
        || fail "redémarrage échoué"
fi

echo "[restore] terminé"
