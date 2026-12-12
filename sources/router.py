"""
Routeur intelligent ultra-performant — version optimisee.

Detection precise de l'intention, du domaine, de la complexite.
Outils minimum pour les requetes simples, maximum pour les complexes.
"""

import logging

from core.logging_setup import log_event
import os
import re


logger = logging.getLogger("websearch-agent.router")

# ============================================================================
# INDEX D'INTENT — patterns optimises, poids ajustes
# ============================================================================

INTENT_INDEX: dict[str, dict] = {
    "search_general": {
        "patterns": [
            r"\b(cherche|recherche|trouve|find|search|lookup|google)\b",
            r"\b(info|information|details?|detaille)\b",
        ],
        "weight": 0,
    },

    "explain": {
        "patterns": [
            r"\b(explique|expliquer|explain|comprendre|understand)\b",
            r"\b(comment (ça|cela|ca) (marche|fonctionne|works))\b",
        ],
        "weight": 15,
    },

    "compare": {
        "patterns": [
            r"\b(compar|compare|comparison|vs|versus)\b",
            r"\b(diff[ée]rence|differ)\b",
            r"\b(quel est (le|la) meilleur|which is better)\b",
            r"\b(avantages?|inconv[ée]nients?|pros?|cons?)\b",
            r"\b(prefer|choisir entre|choose between)\b",
        ],
        "weight": 25,
    },

    "news": {
        "patterns": [
            r"\b(actualit|actualité|news)\b",
            r"\b(dernier|dernière|recent|récent)\b",
            r"\b(aujourd'hui|hier|ce matin|cette semaine)\b",
            r"\b(breaking|actualit[ée]s?|sujet du jour|derni[èe]res?\s+nouvelles?)\b",
            r"\b(que se passe|what happening|what's new)\b",
        ],
        "weight": 20,
    },

    "code": {
        "patterns": [
            r"\b(github|repo|repository|code|coding|program)\b",
            r"\b(library|framework|package|sdk|npm|pip|cargo)\b",
            r"\b(installer|install|setup|configurer|configure)\b",
            r"\b(exemple|example|template|boilerplate)\b",
        ],
        "weight": 15,
    },

    "data": {
        "patterns": [
            r"\b(dataset|data|donnees|données|open data)\b",
            r"\b(csv|json|excel|database|base de données)\b",
            r"\b(api|endpoint|streaming|temps r[ée]el|real-time)\b",
        ],
        "weight": 15,
    },

    "recommend": {
        "patterns": [
            r"\b(recommand|recommend|conseille|advise)\b",
            r"\b(meilleur|best|optimal|ideal|top)\b",
            r"\b(quoi utiliser|what to use|which tool)\b",
        ],
        "weight": 20,
    },

    "howto": {
        "patterns": [
            r"\b(comment|how to|how do I|how can I)\b",
            r"\b(tutoriel|tutorial|guide|step by step|étape)\b",
        ],
        "weight": 15,
    },

    "definition": {
        "patterns": [
            r"\b(d[ée]finition|definition|signification|meaning)\b",
            r"\b(concept|principe|principle|notion)\b",
            r"\b(qu'est-ce que|what is|what are)\b",
        ],
        "weight": 10,
    },

    "history": {
        "patterns": [
            r"\b(histoire|history|origine|origin)\b",
            r"\b([ée]volution|evolution|developpement|development)\b",
            r"\b(depuis quand|since when|when was|quand)\b",
        ],
        "weight": 10,
    },

    "technical": {
        "patterns": [
            r"\b(architecture|infrastructure|deploy|deployment)\b",
            r"\b(s[ée]curit[ée]|security|vuln[ée]rabilit[ée])\b",
            r"\b(performance|optimisation|scale|scalability)\b",
            r"\b(microservice|api|rest|graphql|grpc)\b",
        ],
        "weight": 20,
    },

    "finance": {
        "patterns": [
            r"\b(finance|bourse|stock|crypto|bitcoin|ethereum)\b",
            r"\b(cours|price|market|march[ée]|trading)\b",
        ],
        "weight": 15,
    },

    "science": {
        "patterns": [
            r"\b(science|scientifique|scientific|research)\b",
            r"\b([ée]tude|study|paper|article|journal)\b",
            r"\b(exp[ée]riment|experiment|th[ée]orie|theory)\b",
        ],
        "weight": 15,
    },
}

# ============================================================================
# SIGNAUX DE COMPLEXITE — calibres pour un scoring precis
# ============================================================================

COMPLEXITY_SIGNALS: dict[str, list[tuple[str, int]]] = {
    "structure": [
        (r"^(pourquoi|comment) ", 15),
        (r"^(quel|quelle|quels|quelles) ", 5),
        (r"^(est-ce que|is it) ", 5),
        (r"\?$", 2),
    ],
    "length": [
        (r"^.{1,15}$", -15),
        (r"^.{16,30}$", -5),
        (r"^.{31,60}$", 5),
        (r"^.{61,}$", 15),
    ],
    "connectors": [
        (r"\b(et|and)\b", 2),
        (r"\b(mais|but|however)\b", 5),
        (r"\b(donc|so|therefore)\b", 5),
        (r"\b(bien que|although)\b", 8),
    ],
    "cognitive": [
        (r"\b(analyser|analyse|analyze)\b", 15),
        (r"\b(evaluer|evaluate)\b", 15),
        (r"\b(comparer|compare|comparison)\b", 20),
        (r"\b(synthetiser|synthetize)\b", 15),
        (r"\b(debattre|debate)\b", 15),
    ],
    "temporal": [
        (r"\b(aujourd'hui|today|maintenant)\b", 5),
        (r"\b(en 20\d{2}|in 20\d{2})\b", 8),
        (r"\b(depuis|since|pendant|during)\b", 5),
    ],
    "quantification": [
        (r"\b(combien|how much|how many)\b", 10),
        (r"\b(statistique|statistics|stats)\b", 10),
        (r"\b(pourcentage|percent|%)\b", 5),
    ],
}

# Pre-compiled patterns for performance
_COMPILED_COMPLEXITY: dict[str, list[tuple[re.Pattern, int]]] = {
    cat: [(re.compile(p), w) for p, w in signals]
    for cat, signals in COMPLEXITY_SIGNALS.items()
}

SIMPLIFICATION_SIGNALS: list[tuple[str, int]] = [
    (r"^[a-z]{1,15}$", -20),
    (r"^[a-z]+ [a-z]{1,10}$", -10),
    (r"^(qui a|who is|qui est)\b", -10),
    (r"^(combien|quel age)\b", -5),
    (r"^(ou se trouve|where is)\b", -10),
]

_COMPILED_SIMPLIFICATION: list[tuple[re.Pattern, int]] = [
    (re.compile(p), w) for p, w in SIMPLIFICATION_SIGNALS
]

def _compute_complexity(query: str) -> int:
    """Score de complexite optimise (0-100)."""
    score = 25
    q = query.lower().strip()

    for category, signals in _COMPILED_COMPLEXITY.items():
        for pattern, weight in signals:
            if pattern.search(q):
                score += weight

    for pattern, weight in _COMPILED_SIMPLIFICATION:
        if pattern.search(q):
            score += weight

    for intent_data in INTENT_INDEX.values():
        for pattern in intent_data["patterns"]:
            if re.search(pattern, q):
                score += intent_data["weight"]
                break


    return max(0, min(100, score))


def _detect_intent(query: str) -> list[str]:
    q = query.lower()
    intents = []
    for name, data in INTENT_INDEX.items():
        for pattern in data["patterns"]:
            if re.search(pattern, q):
                intents.append(name)
                break
    return intents


# Intentions a source canonique : si elle est utilisable, on la prend
# (pas de tirage). Sinon, tirage dans le groupe.
_CANONICAL = {"news": "news_search", "definition": "wikipedia_search"}


def route_query(query: str, pick_tool: bool = True) -> dict:
    """Choisit UNE source : groupe actif + tirage aleatoire.

    pick_tool=False : resout le groupe sans tirer (pas de consommation
    de la rotation, pour un usage pre-cache).
    """
    from sources import groups

    score = _compute_complexity(query)
    level = 1 if score < 40 else 2 if score < 65 else 3
    intents = _detect_intent(query)

    if "data" in intents and groups.members("data"):
        group = "data"
    elif {"definition", "news"} & set(intents) and groups.members("autre"):
        group = "autre"
    else:
        group = groups.active_group()

    tool = None
    if pick_tool:
        for intent in intents:
            cand = _CANONICAL.get(intent)
            if cand and cand in groups.members(group):
                tool = cand
                break
        if tool is None:
            tool = groups.pick(group)
    if pick_tool:
        logger.info(
            "Route: score=%d, level=%d, intents=%s, group=%s, tool=%s",
            score, level, intents, group, tool,
        )
        log_event(
            logger, "router.decision", level=logging.DEBUG, msg="decision de routage",
            level_num=level, intents=intents, group=group, tool=tool,
        )
    return {
        "tools": [tool] if tool else [],
        "level": level,
        "group": group,
        "complexity_score": score,
    }

# Mapping source -> variable d'env requise (None = pas de cle requise)
_SOURCE_API_KEYS: dict[str, str | None] = {
    "brave_search": "BRAVE_API_KEY",
    "tavily_search": "TAVILY_API_KEY",
    "firecrawl_search": "FIRECRAWL_API_KEY",
    "querit_search": "QUERIT_API_KEY",
    "langsearch_search": "LANGSEARCH_API_KEY",
    "exa_search": "EXA_API_KEY",
    "youcom_search": "YOUCOM_API_KEY",
    "parallel_search": "PARALLEL_API_KEY",
    "oxylabs_search": "OXYLABS_API_KEY",
}


# ============================================================================
# SOURCES DESACTIVEES — variable d'env DISABLED_SOURCES (separee par virgules)
# Exclut des sources du pipeline sans supprimer leur connecteur.
# (Mecanisme deja expose par l'admin /admin/sources, ici rendu effectif.)
# ============================================================================

def _disabled_source_names() -> set[str]:
    """Noms des sources desactivees.

    Deux sources de verite, unies : `DISABLED_SOURCES` (env de deploiement) et
    `plugins.disabled_sources` (reglage admin, modifiable a chaud).
    """
    raw = os.getenv("DISABLED_SOURCES", "") or ""
    names = {s.strip() for s in raw.split(",") if s.strip()}
    try:
        from core.settings import _get_setting

        names.update(str(s).strip() for s in _get_setting("plugins", "disabled_sources", []) if str(s).strip())
    except Exception as exc:  # settings illisibles : on garde l'env
        logger.debug("sources desactivees: settings illisibles (%s)", exc)
    return names


def _is_tool_disabled(tool: str) -> bool:
    """Verifie si un outil (ex: wikipedia_search) est desactive."""
    name = tool[:-7] if tool.endswith("_search") else tool
    return name in _disabled_source_names()


def _has_valid_key(source: str) -> bool:
    """Verifie si une source a une cle API valide (env puis settings.json)."""
    from core.secrets import has_secret

    env_var = _SOURCE_API_KEYS.get(source)
    if env_var is None:
        return True  # Pas de cle requise
    return has_secret(env_var)



if __name__ == "__main__":
    queries = [
        "python",
        "qu'est-ce que le W3C",
        "comparaison entre React et Vue.js pour un projet SPA",
        "quel est le meilleur framework AI en 2026 et pourquoi",
        "github langchain",
        "actualites IA",
        "dataset climat",
        "difference entre SQL et NoSQL",
        "comment installer Docker sur Ubuntu",
        "histoire de la philosophie grecque",
        "recherche sur la securite des APIs REST",
        "bonjour",
    ]

    for q in queries:
        r = route_query(q)
        print(f"\n{'='*60}")
        print(f"Query: {q}")
        print(f"  Score: {r['complexity_score']}, Niveau: {r['level']}")
        print(f"  Intentions: {r['intents']}")
        print(f"  Domaines: {r['domains']}")
        print(f"  Tools ({len(r['tools'])}): {r['tools']}")


def route_multi(query: str, max_tools: int = 3) -> dict:
    """Comme route_query, mais renvoie jusqu'a `max_tools` sources distinctes du groupe actif.

    Usage : deepsearch (consolidation multi-sources). route_query reste inchange.
    Les tirages supplementaires evitent wikipedia_* (extrait de recherche trop pauvre).
    """
    from sources import groups

    routing = route_query(query)
    tools = list(routing.get("tools", []))
    group = routing.get("group") or groups.active_group()
    for _ in range(max_tools * 4):
        if len(tools) >= max_tools:
            break
        tool = groups.pick(group)
        if not tool or tool in tools or tool.startswith("wikipedia"):
            continue
        tools.append(tool)
    routing["tools"] = tools[:max_tools]
    return routing
