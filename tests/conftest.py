"""
Configuration des tests CI — variables d'env pour l'authentification.
setdefault ne ecrase pas les vraies valeurs si un .env local est charge.
"""

import os
import tempfile

# Les tests ne doivent jamais heriter de la configuration de production du
# poste (.env local) : sans ca, ENVIRONMENT=production fait echouer les tests
# qui exercent l'acces anonyme.
os.environ["ENVIRONMENT"] = "development"
os.environ.pop("PUBLIC_API_ANONYMOUS", None)
os.environ.pop("JWT_SECRET", None)

# L'index du corpus ne doit jamais etre celui de production : sur l'hote
# CORPUS_DIR vaut <repo>/corpus (inexistant) et CORPUS_INDEX_PATH le vrai
# data/corpus.sqlite, donc un test qui atteint ensure_index() purgeait l'index
# de prod (incident du 2026-11-21). Arborescence jetable imposee.
_CORPUS_PROBE = tempfile.mkdtemp(prefix="corpus-tests-")
os.environ["CORPUS_DIR"] = os.path.join(_CORPUS_PROBE, "corpus")
os.environ["CORPUS_INDEX_PATH"] = os.path.join(_CORPUS_PROBE, "corpus.sqlite")
os.environ["CORPUS_OVERLAY_DIR"] = os.path.join(_CORPUS_PROBE, "overlay")

# Le journal des appels API ne doit jamais ecrire dans data/api_calls.db pendant
# les tests : base jetable imposee (meme logique que le corpus ci-dessus).
os.environ["API_CALLS_DB"] = os.path.join(_CORPUS_PROBE, "api_calls.db")
os.environ["LLM_BUDGET_PATH"] = os.path.join(_CORPUS_PROBE, "llm_usage.json")
os.environ["THREADS_DB_PATH"] = os.path.join(_CORPUS_PROBE, "threads.db")
# Le journal de feedback ne doit jamais ecrire dans data/feedback.jsonl.
os.environ["FEEDBACK_PATH"] = os.path.join(_CORPUS_PROBE, "feedback.jsonl")

# Les journaux de test ne doivent jamais polluer data/logs (alertes, taux
# d'erreur et p95 de production fausses par des fixtures).
os.environ["LOG_DIR"] = os.path.join(_CORPUS_PROBE, "logs")

os.environ.setdefault("ADMIN_USER", "admin")
os.environ.setdefault("ADMIN_TOTP_SECRET", "JBSWY3DPEHPK3PXP")

if not os.environ.get("ADMIN_PASSWORD_HASH"):
    from argon2 import PasswordHasher

    ph = PasswordHasher()
    os.environ["ADMIN_PASSWORD_HASH"] = ph.hash("admin123")


import pytest


@pytest.fixture(autouse=True)
def _isolate_settings(tmp_path, monkeypatch):
    """Chaque test part d'un settings.json vide.

    Sans isolation, le fichier local du poste (sources desactivees, modele de
    chat, prompt custom) change le resultat des tests du routeur et du prompt.
    """
    from core import settings as core_settings

    path = tmp_path / "settings.json"
    path.write_text(
        '{"general": {}, "appearance": {}, "ai": {}, "plugins": {"enabled_modules": []}}',
        encoding="utf-8",
    )
    monkeypatch.setattr(core_settings, "_SETTINGS_FILE", str(path))
    monkeypatch.setattr(core_settings, "_settings_cache", {})
    monkeypatch.setattr(core_settings, "_settings_mtime", 0)
    monkeypatch.setattr(core_settings, "_settings_last_check", 0.0)


@pytest.fixture(autouse=True)
def _isolate_runtime_state(tmp_path, monkeypatch):
    """Chaque test demarre sans etat runtime herite (env, circuits, sante, budget).

    `server.py` charge `.env` dans os.environ ; sans isolation, un test qui importe
    le serveur fausse le routage des tests suivants (sources desactivees, circuits
    ouverts, quotas consommes).
    """
    from collections import defaultdict

    from core.circuit_breaker import circuit_breaker
    from core.source_health import health
    from sources import budget

    monkeypatch.delenv("DISABLED_SOURCES", raising=False)
    # Les tests ne doivent pas dependre des vraies cles du developpeur : sans cle,
    # le groupe payant est vide et le routage reste deterministe (gratuit).
    from core import secrets as core_secrets

    for name in core_secrets.KNOWN_KEYS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(core_secrets, "_SETTINGS_PATH", tmp_path / "secrets.json")
    monkeypatch.setattr(core_secrets, "_cache", {})
    monkeypatch.setattr(core_secrets, "_cache_mtime", 0.0)
    monkeypatch.setattr(budget, "_PATH", tmp_path / "budget.json")
    monkeypatch.setattr(budget, "_state", {})
    monkeypatch.setattr(budget, "_day", "")
    monkeypatch.setattr(circuit_breaker, "_failures", defaultdict(int))
    monkeypatch.setattr(circuit_breaker, "_empties", defaultdict(int))
    monkeypatch.setattr(circuit_breaker, "_circuit_open", {})
    monkeypatch.setattr(circuit_breaker, "_last_failure", {})
    monkeypatch.setattr(health, "_last_outcome", {})
    monkeypatch.setattr(health, "_failures", defaultdict(int))
    monkeypatch.setattr(health, "_empties", defaultdict(int))
    monkeypatch.setattr(health, "_down_since", {})
    from core import models as core_models

    pool_snapshot = list(core_models.MODEL_POOL)
    # Le disjoncteur 401 est un etat global : un test qui le declenche (fausse
    # cle, provider en erreur) ferait echouer _pick_random_models des tests
    # suivants (constat 2026-11-21 : test_pick_random_models_count en aléatoire).
    core_models._blocked_until.clear()
    yield
    core_models.MODEL_POOL[:] = pool_snapshot
    core_models._blocked_until.clear()
    core_models._async_clients.clear()


@pytest.fixture(autouse=True)
def _premium_license_for_tests(request, monkeypatch):
    """Simule une licence premium valide pour les tests fonctionnels.

    Les tests dédiés au cycle de licence (``test_premium_license_api``) portent
    le marqueur ``no_premium_license`` et ne sont pas pré-activés.
    """
    if request.node.get_closest_marker("no_premium_license"):
        return

    from routes import premium_license

    payload = {
        "exp": None,
        "f": [
            "rag",
            "deepsearch",
            "corpus_admin",
            "corpus_edit",
            "rerank",
            "multilingual",
            "usage_export",
        ],
        "fp": None,
        "id": "test-suite",
        "n": "",
        "p": "nws",
        "v": 3,
    }
    monkeypatch.setattr(premium_license, "license_payload", lambda: payload)


# Tests hermetiques : `example.com` resout vers une IP publique fixe, sans DNS
# reel (CI/conteneurs hors-ligne). Les autres noms passent au resolveur systeme.
_HERMETIC_HOSTS = {"example.com": "93.184.215.14"}


@pytest.fixture(autouse=True)
def _hermetic_dns(monkeypatch):
    import socket

    real = socket.getaddrinfo

    def fake(host, *args, **kwargs):
        ip = _HERMETIC_HOSTS.get(str(host).lower().rstrip("."))
        if ip is None:
            return real(host, *args, **kwargs)
        port = args[0] if args else kwargs.get("port") or 0
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
