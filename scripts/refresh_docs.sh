#!/usr/bin/env bash
# Régénère les docs privés (docs/, gitignoré) + config + API avant chaque
# commit/push. À lancer depuis la racine du dépôt :
#   ./scripts/refresh_docs.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-./venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
    PYTHON="python3"
fi

echo "[refresh_docs] génération docs/ (privé)"
"$PYTHON" scripts/gen_docs.py --write
echo "[refresh_docs] configuration"
"$PYTHON" scripts/gen_config_docs.py
echo "[refresh_docs] API"
"$PYTHON" scripts/gen_api_docs.py
echo "[refresh_docs] vérification"
"$PYTHON" scripts/gen_docs.py --check
echo "[refresh_docs] OK — docs privés à jour"
