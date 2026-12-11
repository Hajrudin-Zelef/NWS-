#!/usr/bin/env bash
# ============================================================================
# release.sh — Construit et étiquette une version distribuable.
#
# Usage : ./scripts/release.sh <x.y.z> [--dry-run]
# Prérequis : dépôt propre, VERSION identique à l'argument.
# ============================================================================

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

VERSION="${1:?Usage: ./scripts/release.sh <x.y.z> [--dry-run]}"
MODE="${2:-}"

fail() { printf '[release] ERREUR: %s\n' "$*" >&2; exit 1; }

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "version invalide: $VERSION"
[ "$(tr -d '[:space:]' < VERSION)" = "$VERSION" ] || fail "VERSION ne correspond pas à $VERSION"

GIT_COMMIT="$(git rev-parse --short=12 HEAD)"

if [ "$MODE" = "--dry-run" ]; then
    echo "[release] dry-run version=$VERSION commit=$GIT_COMMIT"
    echo "[release] image : websearch-agent:$VERSION (et :latest)"
    echo "[release] archive : dist/websearch-agent-$VERSION.tar.gz + SHA256SUMS"
    exit 0
fi

[ -z "$(git status --porcelain)" ] || fail "dépôt sale : commiter avant de publier"

echo "[release] build websearch-agent:$VERSION"
docker build --build-arg GIT_COMMIT="$GIT_COMMIT" \
    -t "websearch-agent:$VERSION" -t websearch-agent:latest .

mkdir -p dist
echo "[release] archive source"
git archive --format=tar.gz \
    --prefix="websearch-agent-$VERSION/" \
    -o "dist/websearch-agent-$VERSION.tar.gz" HEAD
(cd dist && sha256sum "websearch-agent-$VERSION.tar.gz" > SHA256SUMS)

echo ""
echo "[release] prêt :"
echo "  dist/websearch-agent-$VERSION.tar.gz"
echo "  dist/SHA256SUMS"
echo "  image websearch-agent:$VERSION"
echo ""
echo "Étiqueter et pousser :"
echo "  git tag -a v$VERSION -m \"Release $VERSION\""
echo "  git push origin v$VERSION"
echo ""
echo "Pour distribuer l'image, poussez-la vers votre registre :"
echo "  docker tag websearch-agent:$VERSION <registre>/websearch-agent:$VERSION"
echo "  docker push <registre>/websearch-agent:$VERSION"
