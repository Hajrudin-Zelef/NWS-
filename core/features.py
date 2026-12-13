"""Feature flags runtime (section ``developer.feature_flags``).

Les flags sont des **kill switches** : ils ne donnent jamais de droits
supplementaires, ils peuvent seulement desactiver une fonctionnalite deja
autorisee par le plan ou la licence. Les valeurs absentes retombent sur des
defauts surs et compatibles avec le comportement historique.
"""

from __future__ import annotations

import os

from core.settings import _get_setting

#: Defauts utilises quand la cle n'est pas encore persistee.
DEFAULTS: dict[str, bool] = {
    "streaming": True,
    "rag": True,
    "deepsearch": True,
    "debug": False,
}


def _raw_flags() -> dict[str, bool]:
    raw = _get_setting("developer", "feature_flags", None)
    return raw if isinstance(raw, dict) else {}


def flag(name: str, default: bool = False) -> bool:
    """Valeur d'un flag : settings si present, sinon ``default``."""
    flags = _raw_flags()
    if name in flags:
        return bool(flags[name])
    return bool(default)


def streaming() -> bool:
    return flag("streaming", DEFAULTS["streaming"])


def rag() -> bool:
    return flag("rag", DEFAULTS["rag"])


def deepsearch() -> bool:
    return flag("deepsearch", DEFAULTS["deepsearch"])


def debug() -> bool:
    return flag("debug", DEFAULTS["debug"])


def _env_anonymous() -> bool:
    environment = os.getenv("ENVIRONMENT", "development")
    default = "false" if environment == "production" else "true"
    return os.getenv("PUBLIC_API_ANONYMOUS", default).lower() == "true"


def anonymous(fallback: bool | None = None) -> bool:
    """Acces anonyme.

    Priorite : flag persiste, puis ``fallback`` (constante historique du module
    appelant), puis variable d'environnement ``PUBLIC_API_ANONYMOUS``.
    """
    flags = _raw_flags()
    if "anonymous" in flags:
        return bool(flags["anonymous"])
    if fallback is not None:
        return bool(fallback)
    return _env_anonymous()


def snapshot(fallback: bool | None = None) -> dict[str, bool]:
    """Vue fusionnee pour l'API admin (defauts inclus)."""
    return {
        "streaming": streaming(),
        "rag": rag(),
        "deepsearch": deepsearch(),
        "anonymous": anonymous(fallback),
        "debug": debug(),
    }
