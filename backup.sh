#!/usr/bin/env bash
# ============================================================================
# backup.sh — Sauvegarde complète de WebSearch Agent.
#
# Usage : ./backup.sh [destination]   (defaut backups/websearch-backup-<ts>)
# Variables :
#   APP_DIR       racine de l'application (defaut : dossier du script)
#   KEEP_LAST     nombre d'archives websearch-backup-* à conserver (0 = tout)
#   INCLUDE_LOGS  1 pour inclure data/logs (defaut 0)
#   INCLUDE_CORPUS_INDEX  1 pour inclure data/corpus.sqlite (defaut 0)
# ============================================================================

set -euo pipefail
umask 077

APP_DIR="${APP_DIR:-$(cd "$(dirname "$0")" && pwd)}"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
DEST="${1:-$APP_DIR/backups/websearch-backup-$TIMESTAMP}"

echo "WebSearch Agent — backup"
echo "Source      : $APP_DIR"
echo "Destination : $DEST"

mkdir -p "$DEST/data" "$DEST/logs"

copy_file() {
    local src="$1" dst="$2"
    if [ -e "$src" ]; then
        cp -p "$src" "$dst"
        echo "  ok  $(basename "$src")"
    else
        echo "  --  $(basename "$src") absent"
    fi
}

# Sauvegarde SQLite en ligne (WAL inclus), repli sur une copie simple.
sqlite_backup() {
    local src="$1" dst="$2"
    python3 - "$src" "$dst" <<'PY' 2>/dev/null || cp -p "$src" "$dst"
import sqlite3, sys
source, target = sys.argv[1], sys.argv[2]
con = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
out = sqlite3.connect(target)
with out:
    con.backup(out)
out.close()
con.close()
PY
}

echo ""
echo "Bases de données"
for db in threads.db api_calls.db metrics.db; do
    if [ -f "$APP_DIR/data/$db" ]; then
        sqlite_backup "$APP_DIR/data/$db" "$DEST/data/$db"
        echo "  ok  $db"
    else
        echo "  --  $db absent"
    fi
done

echo ""
echo "Configuration (JSON / JSONL)"
for file in "$APP_DIR"/data/*.json "$APP_DIR"/data/*.jsonl; do
    [ -e "$file" ] || continue
    copy_file "$file" "$DEST/data/$(basename "$file")"
done

echo ""
echo "Corpus modifiable"
if [ -d "$APP_DIR/data/corpus-overlay" ]; then
    cp -a "$APP_DIR/data/corpus-overlay" "$DEST/data/corpus-overlay"
    echo "  ok  corpus-overlay/"
else
    echo "  --  corpus-overlay/ absent"
fi
if [ "${INCLUDE_CORPUS_INDEX:-0}" = "1" ] && [ -f "$APP_DIR/data/corpus.sqlite" ]; then
    sqlite_backup "$APP_DIR/data/corpus.sqlite" "$DEST/data/corpus.sqlite"
    echo "  ok  corpus.sqlite"
fi

echo ""
echo "SearXNG"
copy_file "$APP_DIR/data/searxng-settings.yml" "$DEST/data/searxng-settings.yml"
if [ -d "$APP_DIR/data/searxng" ]; then
    cp -a "$APP_DIR/data/searxng" "$DEST/data/searxng"
    echo "  ok  data/searxng/"
fi

echo ""
echo "Fichiers d'exploitation"
copy_file "$APP_DIR/.env" "$DEST/.env"
[ -f "$DEST/.env" ] && chmod 600 "$DEST/.env"
for file in docker-compose.yml Dockerfile docker-entrypoint.sh requirements.txt \
            requirements.lock.txt VERSION CHANGELOG.md install.sh backup.sh restore.sh \
            searxng-settings.example.yml websearch-agent.service; do
    copy_file "$APP_DIR/$file" "$DEST/$file"
done
if [ -d "$APP_DIR/scripts" ]; then
    cp -a "$APP_DIR/scripts" "$DEST/scripts"
    echo "  ok  scripts/"
fi
if [ "${INCLUDE_LOGS:-0}" = "1" ] && [ -d "$APP_DIR/data/logs" ]; then
    cp -a "$APP_DIR/data/logs" "$DEST/logs/"
    echo "  ok  data/logs/"
fi

cat > "$DEST/MANIFEST.txt" <<EOF
WebSearch Agent — backup
Date      : $(date -Iseconds)
Hôte      : $(hostname 2>/dev/null || echo inconnu)
Version   : $(cat "$APP_DIR/VERSION" 2>/dev/null || echo inconnue)
Contenu   : bases SQLite, JSON/JSONL de data/, corpus-overlay, config SearXNG,
            .env (SENSIBLE), fichiers d'exploitation, scripts/.

Restauration :
  ./restore.sh <archive.tar.gz>
Puis :
  docker compose -f docker-compose.yml up -d --build websearch-agent
EOF

(cd "$DEST" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
echo "  ok  MANIFEST.txt + SHA256SUMS"

ARCHIVE="$DEST.tar.gz"
tar -czf "$ARCHIVE" -C "$(dirname "$DEST")" "$(basename "$DEST")"
chmod 600 "$ARCHIVE"

if [ "${KEEP_LAST:-0}" -gt 0 ] 2>/dev/null; then
    dir="$(dirname "$DEST")"
    ls -1t "$dir"/websearch-backup-*.tar.gz 2>/dev/null \
        | tail -n +$((KEEP_LAST + 1)) \
        | while read -r old; do rm -f "$old" && echo "  purge $old"; done
fi

echo ""
echo "Archive : $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1))"
echo "ATTENTION : cette archive contient .env (clés API). Ne la partagez pas."
