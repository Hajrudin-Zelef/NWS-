#!/usr/bin/env bash
# ============================================================================
# publish.sh — Prépare une copie propre du dépôt pour un dépôt public.
#
# Usage :
#   ./scripts/publish.sh <url-du-depot-public> --prepare
#   ./scripts/publish.sh <url-du-depot-public>          # prépare puis pousse
#
# La copie va dans PUBLISH_DIR (défaut /tmp/websearch-public). Le dépôt privé,
# l'application et les données ne sont jamais modifiés.
# ============================================================================

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REMOTE="${1:?Usage: ./scripts/publish.sh <url-du-depot-public> [--prepare]}"
MODE="${2:-}"
WORK="${PUBLISH_DIR:-/tmp/websearch-public}"
BRANCH="${PUBLISH_BRANCH:-main}"
REMOTE_BASE="${REMOTE%.git}"

log() { printf '[publish] %s\n' "$*"; }
fail() { printf '[publish] ERREUR: %s\n' "$*" >&2; exit 1; }

command -v tar >/dev/null 2>&1 || fail "tar introuvable"
[ -f "$ROOT/VERSION" ] || fail "VERSION introuvable"

log "copie propre vers $WORK"
rm -rf "$WORK"
if git ls-remote --exit-code "$REMOTE" HEAD >/dev/null 2>&1; then
    log "dépôt public existant : clone pour conserver l'historique"
    git clone -q "$REMOTE" "$WORK"
    find "$WORK" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
else
    mkdir -p "$WORK"
fi

tar -C "$ROOT" \
    --exclude='./.git' \
    --exclude='./.github/workflows/deploy.yml' \
    --exclude='./.operator' \
    --exclude='./.agents' \
    --exclude='./.opencode' \
    --exclude='./.superpowers' \
    --exclude='./Plan Offline' \
    --exclude='./nginx.conf' \
    --exclude='./data' \
    --exclude='./corpus' \
    --exclude='./backups' \
    --exclude='./dist' \
    --exclude='./venv' \
    --exclude='./.venv' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='*.bak-*' \
    --exclude='*.log' \
    --exclude='*.pid' \
    --exclude='*.tar.gz' \
    --exclude='*.tgz' \
    --exclude='*.zip' \
    --exclude='*.db' \
    --exclude='*.sqlite' \
    --exclude='./.env' \
    --exclude='./.env.bak.*' \
    --exclude='*.bak.*' \
    --exclude='./memoire.md' \
    --exclude='.pytest_cache' \
    --exclude='.ruff_cache' \
    --exclude='.mypy_cache' \
    --exclude='.coverage' \
    --exclude='htmlcov' \
    --exclude='./backup-20261118' \
    -cf - . | tar -C "$WORK" -xf -

# URL publique dans install.sh et dans les documents
sed -i "s#^REPO_URL=.*#REPO_URL=\"$REMOTE\"#" "$WORK/install.sh"
grep -rl --include='*.md' --include='*.sh' --include='*.py' --include='*.yml' \
    'Hajrudin-Zelef/websearch_agent' "$WORK" 2>/dev/null \
    | xargs -r sed -i "s#https://github.com/Hajrudin-Zelef/NWS-#$REMOTE_BASE#g"

# Le manifeste docs doit refleter la copie publique (sans nginx.conf ni deploy.yml).
(cd "$WORK" && python3 scripts/gen_docs.py --write >/dev/null 2>&1) || true

for path in .env data "Plan Offline" nginx.conf .operator .agents .opencode backups venv memoire.md; do
    if [ -e "$WORK/$path" ]; then
        fail "élément interdit dans la copie : $path"
    fi
done

leaks="$(grep -rIlE 'sk-[A-Za-z0-9_-]{24,}|ghp_[A-Za-z0-9]{24,}|BEGIN [A-Z ]*PRIVATE KEY' "$WORK" --exclude-dir=.git 2>/dev/null \
    | grep -vE '/(tests/|sources/datasets_index\.json$|docs/00-architecture/configuration\.md$|\.env\.(example|docker)$)' || true)"
[ -z "$leaks" ] || fail "secret potentiel dans : $leaks"

DENY_FILE="${PUBLISH_DENY_FILE:-$ROOT/.publish-deny}"
if [ -f "$DENY_FILE" ]; then
    INFRA_PATTERN="$(grep -vE '^[[:space:]]*(#|$)' "$DENY_FILE" | paste -sd'|' -)"
    if [ -n "$INFRA_PATTERN" ]; then
        infra="$(grep -rIlE "$INFRA_PATTERN" "$WORK" --exclude-dir=.git 2>/dev/null \
            | grep -vE '/(tests/|scripts/publish\.sh$)' || true)"
        [ -z "$infra" ] || fail "infra/client dans : $infra"
    fi
else
    log "pas de liste .publish-deny : contrôle infra ignoré"
fi

cd "$WORK"
if [ ! -d .git ]; then
    git init -q
    git remote add origin "$REMOTE"
fi
git remote set-url origin "$REMOTE"
git add -A
if ! git diff --cached --quiet; then
    git -c user.name="WebSearch Agent" -c user.email="release@websearch.invalid" \
        commit -q -m "WebSearch Agent $(tr -d '[:space:]' < VERSION)"
fi
git branch -M "$BRANCH"

log "commit $(git rev-parse --short HEAD) — $(git ls-files | wc -l) fichiers"
if [ "$MODE" = "--prepare" ]; then
    log "copie prête : $WORK"
    log "publication : git -C '$WORK' push -u origin $BRANCH"
    exit 0
fi

log "push vers $REMOTE"
git push -u origin "$BRANCH"
