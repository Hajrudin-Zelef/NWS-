"""
Mode d'enrichissement corpus de `/search`, reglable par client.

- `off`    : comportement historique (web seul) ;
- `corpus` : ajoute 2-3 fiches du corpus quand la couverture est bonne ;
- `deep`   : consolidate corpus + web multi-sources sur les requetes complexes.

Stockage : `settings.json` -> section `search_enrich` -> {client_id: mode}.
Aucun client n'est enrichi par defaut (pas de regression pour les autres).
"""

from __future__ import annotations

import logging

from core.settings import _get_setting, _load_settings, _save_settings

logger = logging.getLogger("websearch-agent.search_enrich")

VALID: tuple[str, ...] = ("off", "corpus", "deep")
SECTION = "search_enrich"


def mode_for(client: dict | None) -> str:
    """Mode effectif d'un client (off si inconnu ou valeur invalide)."""
    if not client:
        return "off"
    client_id = client.get("id")
    if not client_id:
        return "off"
    mode = _get_setting(SECTION, client_id, "off")
    return mode if mode in VALID else "off"


def effective_mode(client: dict | None, premium: bool) -> str:
    """Mode effectif : ``corpus``/``deep`` sont désactivés sans premium."""
    mode = mode_for(client)
    if mode in ("corpus", "deep") and not premium:
        return "off"
    return mode


def set_mode(client_id: str, mode: str) -> str:
    """Enregistre le mode d'un client. Leve ValueError si le mode est inconnu."""
    if mode not in VALID:
        raise ValueError(f"mode invalide: {mode!r} (attendu: {', '.join(VALID)})")
    settings = _load_settings()
    section = settings.setdefault(SECTION, {})
    if mode == "off":
        section.pop(client_id, None)
    else:
        section[client_id] = mode
    _save_settings(settings)
    logger.info("enrichissement /search: %s -> %s", client_id, mode)
    return mode
