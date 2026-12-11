#!/usr/bin/env bash
# Importe une collecte dans le corpus RAG : validation, copie base + dépôt,
# commit/tag, réindexation dans le conteneur.
#
# Usage :
#   ./scripts/import-collect.sh <chemin-local> <nom-collecte> [--dry-run] [--no-tag]
#
# Variables :
#   CORPUS_DIR     défaut ./corpus
#   CORPUS_REPO    défaut ./corpus-repo
#   RAG_CONTAINER  défaut websearch-agent

set -euo pipefail

usage() {
  echo "usage: $0 <chemin-local> <nom-collecte> [--dry-run] [--no-tag]" >&2
  exit 2
}

SRC=""
NAME=""
DRY=0
TAG_ENABLED=1
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    --no-tag) TAG_ENABLED=0 ;;
    -h|--help) usage ;;
    *)
      if [ -z "$SRC" ]; then
        SRC="$arg"
      elif [ -z "$NAME" ]; then
        NAME="$arg"
      else
        usage
      fi
      ;;
  esac
done
[ -n "$SRC" ] && [ -n "$NAME" ] || usage
[ -d "$SRC" ] || { echo "dossier introuvable: $SRC" >&2; exit 1; }

case "$NAME" in
  */*|*..*) echo "nom de collecte invalide: $NAME" >&2; exit 1 ;;
esac

CORPUS="${CORPUS_DIR:-./corpus}"
REPO="${CORPUS_REPO:-./corpus-repo}"
CONTAINER="${RAG_CONTAINER:-websearch-agent}"
TAG="v$(date +%Y-%m-%d)-${NAME}"

# 1. Validation minimale : frontmatter title + keywords, hors INDEX/NOTES.
python3 - "$SRC" <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])
files = [p for p in root.rglob("*.md") if p.name not in ("INDEX.md", "NOTES.md")]
if not files:
    print("ERREUR: aucun chunk .md (hors INDEX/NOTES)", file=sys.stderr)
    raise SystemExit(1)
bad = []
for p in files:
    text = p.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        bad.append((p, "frontmatter absent"))
        continue
    parts = text.split("---", 2)
    head = parts[1] if len(parts) >= 3 else ""
    if "title:" not in head or "keywords:" not in head:
        bad.append((p, "title/keywords manquant"))
for p, why in bad[:20]:
    print(f"ATTENTION: {p} — {why}", file=sys.stderr)
if bad:
    print(f"{len(bad)} fichier(s) invalide(s) sur {len(files)}", file=sys.stderr)
    raise SystemExit(1)
print(f"validation OK: {len(files)} chunk(s)")
PY

copy_dir() {
  local target="$1"
  mkdir -p "$target"
  if command -v rsync >/dev/null 2>&1; then
    rsync -a "$SRC"/ "$target"/
  else
    cp -a "$SRC"/. "$target"/
  fi
}

if [ "$DRY" = "1" ]; then
  echo "[dry-run] copierait $SRC → $CORPUS/$NAME"
  echo "[dry-run] copierait $SRC → $REPO/$NAME"
  echo "[dry-run] committerait + taggerait $TAG"
  echo "[dry-run] réindexerait dans $CONTAINER"
  exit 0
fi

echo "→ copie vers $CORPUS/$NAME"
copy_dir "$CORPUS/$NAME"

echo "→ copie vers $REPO/$NAME"
copy_dir "$REPO/$NAME"

if [ -d "$REPO/.git" ]; then
  git -C "$REPO" add "$NAME"
  if git -C "$REPO" diff --cached --quiet; then
    echo "→ dépôt: aucun changement (déjà importé)"
  else
    git -C "$REPO" commit -m "collecte $NAME $(date +%Y-%m-%d)"
    if [ "$TAG_ENABLED" = "1" ]; then
      git -C "$REPO" tag "$TAG" 2>/dev/null && echo "→ tag $TAG" || echo "→ tag $TAG déjà présent"
    fi
  fi
else
  echo "ATTENTION: $REPO n'est pas un dépôt git" >&2
fi

echo "→ réindexation"
docker exec "$CONTAINER" python -c \
  "from sources import corpus; import json; print(json.dumps(corpus.build_index(trigger='import'), ensure_ascii=False))"

echo "→ statut"
docker exec "$CONTAINER" python -c \
  "from sources import corpus; import json; s=corpus.status(); print(json.dumps({k: s[k] for k in ('corpusVersion','chunks','corpora','layers')}, ensure_ascii=False))"
