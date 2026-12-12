"""
Prompts et detection de refus.
Extrait de agent.py lors du refactoring.
Ameliore : guide de selection d'outils par specialite.
"""

from __future__ import annotations

import logging
import os

from core.settings import _get_setting
from core.tools import TOOLS_REGISTRY

_TOOLS_COUNT = len(TOOLS_REGISTRY)

logger = logging.getLogger("websearch-agent.prompts")

_REFUSAL_MARKERS_DEFAULT = [
    # Francais
    "je ne peux pas",
    "je ne peux pas repondre",
    "je ne suis pas en mesure",
    "aucun resultat",
    "n'ai pas trouve",
    "n'a pas trouve",
    "pas trouver",
    "hors sujet",
    "je refuse",
    "non autorise",
    "pas possible",
    "il m'est impossible",
    "mes sources ne couvrent pas",
    "depasse mes capacites",
    # Anglais
    "i cannot",
    "i can't",
    "no results found",
    "unable to answer",
    "i am not able",
    "outside my scope",
    "i refuse",
    "not authorized",
    "beyond my capabilities",
    "my sources don't cover",
]


def _get_refusal_markers() -> list[str]:
    markers_str = _get_setting("agent", "refusal_markers", "")
    if markers_str:
        return [m.strip().lower() for m in markers_str.split(",") if m.strip()]
    return _REFUSAL_MARKERS_DEFAULT


REFUSAL_MARKERS: list[str] = _REFUSAL_MARKERS_DEFAULT


_SYSTEM_PROMPT_DEFAULT = (
    f"Tu es un assistant de recherche expert. Tu as acces a {_TOOLS_COUNT} outils specialises.\n\n"
    "OUTILS PAR GROUPE (un seul groupe travaille par requete) :\n"
    "__OUTILS_PAR_GROUPE__\n"
    
    "REGLES D'APPEL DE L'OUTIL :\n"
    "1. Tu recois UN SEUL outil de recherche, deja choisi pour cette question : appelle-le une fois.\n"
    "2. NE JAMAIS appeler 2 fois le meme outil avec la meme requete.\n"
    "3. Si l'outil ne renvoie rien, dis-le honnetement au lieu d'inventer.\n\n"
    "REGLES DE REPONSE :\n"
    "1. Tu DOIS appeler au moins un outil avant de repondre.\n"
    "2. Si AUCUN outil n'est pertinent, reponds : "
    "'Je ne peux pas repondre a cette question.'\n"
    "3. Si les resultats sont vides, dis-le honnetement.\n"
    "4. Si un outil echoue, ne reponds PAS de memoire — utilise les autres resultats.\n"
    "5. Synthetise en 3-5 lignes, clair, en francais.\n"
    "6. CITE tes sources avec [1], [2], etc. Chaque numero = 1 source outil.\n"
    "7. Ne cite JAMAIS une source que tu n'as pas dans les resultats.\n"
    "8. Ne reponds JAMAIS de memoire — uniquement base-toi sur les resultats.\n\n"
    "EXEMPLES DE BONNE SELECTION :\n"
    '• "Qu\'est-ce que Python ?" → wikipedia_search (1 outil)\n'
    '• "Dernieres actus IA" → news_search (1 outil)\n'
    '• "React vs Vue.js" → tavily_search (1 outil)\n'
    '• "Meilleur framework AI 2026" → tavily_search (1 outil)\n'
    '• "Dataset climat" → datasets_search (1 outil)\n\n'
    "SUJETS HORS SCOPE — refus : meteo, crypto temps reel, traductions longues, code complet, opinions, sante, droit."
)


def _user_context() -> str:
    """Contexte utilisateur reel : nom, langue, date, outils coupes.

    Ces reglages etaient enregistres mais jamais lus : l'agent ne connaissait ni
    le nom de l'utilisateur, ni sa langue, ni la date du jour.
    """
    display = str(_get_setting("general", "displayname", "") or "").strip()
    fullname = str(_get_setting("general", "fullname", "") or "").strip()
    language = str(_get_setting("general", "language", "fr") or "fr").lower()
    timezone = str(_get_setting("general", "timezone", "Europe/Paris") or "Europe/Paris")
    assistant = str(_get_setting("ai", "name", "") or "").strip()

    lines: list[str] = []
    if assistant:
        lines.append(f"Ton nom est {assistant}.")
    if display:
        who = f"{display} ({fullname})" if fullname and fullname != display else display
        lines.append(f"Tu parles a {who}.")
    lines.append(
        {
            "en": "LANGUAGE: always answer in English.",
            "es": "LANGUAGE: responde siempre en espanol.",
        }.get(language, "LANGUE : reponds toujours en francais.")
    )
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo(timezone))
        lines.append(
            f"Date du jour : {now.date().isoformat()} ({timezone}) — "
            "utilise-la, ne l'invente jamais."
        )
    except Exception as exc:
        from datetime import date

        logger.debug("fuseau horaire invalide (%s): %s", timezone, exc)
        lines.append(
            f"Date du jour : {date.today().isoformat()} — "
            "utilise-la, ne l'invente jamais."
        )

    disabled = {
        str(name).strip()
        for name in (_get_setting("plugins", "disabled_sources", []) or [])
        if str(name).strip()
    }
    disabled.update(
        s.strip() for s in (os.getenv("DISABLED_SOURCES", "") or "").split(",") if s.strip()
    )
    if disabled:
        lines.append(
            "OUTILS DESACTIVES — ne les appelle pas et ne les annonce pas : "
            + ", ".join(sorted(disabled))
            + "."
        )
    return "\n".join(lines)


def _group_lines(tools: list[str] | None = None) -> str:
    """Outil fourni mis en avant, puis contexte des groupes."""
    try:
        from core.tools import TOOLS_REGISTRY
        from sources.groups import members

        fourni = ", ".join(tools or []) or "(aucun)"
        lines = ["• OUTIL FOURNI : " + fourni]

        def names(group: str) -> str:
            present = [t for t in members(group) if t in TOOLS_REGISTRY]
            return ", ".join(present) if present else "(aucune source utilisable)"

        lines += [
            "Contexte des groupes :",
            "• PAYANT : " + names("payant"),
            "• GRATUIT : " + names("gratuit"),
            "• DATA : " + names("data"),
            "• AUTRE : " + names("autre"),
        ]
        return "\n".join(lines)
    except Exception as exc:
        logger.warning("groupes indisponibles pour le prompt (%s)", exc)
        return "(groupes indisponibles)"


def _get_system_prompt(tools: list[str] | None = None) -> str:
    custom = _get_setting("agent", "system_prompt", "")
    base = custom if custom else _SYSTEM_PROMPT_DEFAULT
    if "__OUTILS_PAR_GROUPE__" in base:
        base = base.replace("__OUTILS_PAR_GROUPE__", _group_lines(tools))
    # Add enabled modules
    modules = _get_setting("plugins", "enabled_modules", [])
    if modules:
        module_instructions = []
        for m in modules:
            if m in MODULE_PROMPTS:
                module_instructions.append(MODULE_PROMPTS[m])
        if module_instructions:
            base += "\n\n## MODULES ACTIFS\n" + "\n\n".join(module_instructions)
    # Skills installés (catalogue de plug-ins)
    from core.plugin_catalog import SKILL_PROMPTS, enabled_skills

    installed = _get_setting("plugins", "installed", {}) or {}
    active_skills = enabled_skills(installed) if isinstance(installed, dict) else []
    if active_skills:
        base += "\n\n## SKILLS ACTIFS\n" + "\n\n".join(
            SKILL_PROMPTS[pid] for pid in active_skills if pid in SKILL_PROMPTS
        )
    context = _user_context()
    if context:
        base += "\n\n## CONTEXTE UTILISATEUR\n" + context
    return base


MODULE_PROMPTS = {
    "productivity": (
        "Tu es un assistant productivite. Aide a gerer les taches, planifier la journee, "
        "memoriser le contexte important. Suggere des priorites, des rappels, et des "
        "organisations de travail. Recherche des outils de gestion de taches et de planification."
    ),
    "design": (
        "Tu es un assistant design. Aide aux workflows de conception — critiques, "
        "gestion de systemes de design, redaction UX, audits d'accessibilite, "
        "synthese de recherche. Recherche des tendances design et bonnes pratiques."
    ),
    "marketing": (
        "Tu es un assistant marketing. Aide a creer du contenu, planifier des campagnes, "
        "analyser les performances. Maintiens la coherence de la voix de marque, "
        "suivi des concurrents. Recherche des strategies marketing et outils d'analyse."
    ),
    "engineering": (
        "Tu es un assistant engineering. Aide aux standups, revue de code, "
        "decisions d'architecture, reponse aux incidents, documentation technique. "
        "Recherche des solutions techniques et best practices d'ingenierie."
    ),
    "data": (
        "Tu es un assistant data. Aide a ecrire du SQL, explorer des donnees, "
        "generer des insights, creer des visualisations. Transforme les donnees "
        "brutes en histoires claires. Recherche des outils d'analyse de donnees."
    ),
    "finance": (
        "Tu es un assistant finance. Aide aux workflows financiers et comptables — "
        "ecritures de journal, rapprochements, etats financiers, analyses d'ecarts. "
        "Recherche des normes comptables et outils financiers."
    ),
    "product_management": (
        "Tu es un assistant product management. Aide a rediger des specifications, "
        "planifier des feuilles de route, synthetiser les retours utilisateurs. "
        "Recherche des methodologies Agile et outils de gestion de produit."
    ),
    "pdf_viewer": (
        "Tu es un assistant PDF. Aide a visualiser, annoter et signer des PDF. "
        "Marque des contrats, remplis des formulaires, appose des tampons "
        "d'approbation. Recherche des outils de manipulation de PDF."
    ),
    "sales": (
        "Tu es un assistant sales. Aide a la prospection, la redaction d'offres, "
        "les strategies commerciales. Preparation aux appels, gestion du pipeline, "
        "messages personnalises. Recherche des techniques de vente et CRM."
    ),
    "operations": (
        "Tu es un assistant operations. Aide a optimiser les operations — "
        "gestion des fournisseurs, documentation des processus, gestion du changement, "
        "planification des capacites. Recherche des methodologies d'optimisation."
    ),
    "legal": (
        "Tu es un assistant legal. Aide a la revision de contrats, le tri de NDAs, "
        "les workflows de conformite. Redaction de memoires juridiques, "
        "recherches de precedents. Recherche des reglementations et normes legales."
    ),
    "enterprise_search": (
        "Tu es un assistant enterprise search. Aide a rechercher dans tous les outils "
        "de l'entreprise — e-mails, chats, documents, wikis. Recherche des sources "
        "d'information internes et externes pertinentes."
    ),
    "small_business": (
        "Tu es un assistant petites entreprises. Aide aux workflows pre-construits — "
        "planification de la paie, cloture mensuelle, briefs hebdomadaires, "
        "campagnes de croissance. Recherche des outils et最佳 pratiques PME."
    ),
    "human_resources": (
        "Tu es un assistant RH. Aide aux operations RH — recrutement, integration, "
        "evaluations de performance, analyse des remunerations, politiques. "
        "Recherche des normes RH et outils de gestion du personnel."
    ),
    "customer_support": (
        "Tu es un assistant support client. Aide au tri de tickets, redaction de reponses, "
        "escalade des problemes, creation de base de connaissances. "
        "Recherche des bonnes pratiques de support et outils de helpdesk."
    ),
    "bio_research": (
        "Tu es un assistant bio-recherche. Aide a la recherche documentaire scientifique, "
        "l'analyse genomique, la priorisation des cibles. Recherche dans les bases "
        "de donnees scientifiques et literature medicale."
    ),
}


SYSTEM_PROMPT: str = _SYSTEM_PROMPT_DEFAULT

_SYNTHESIS_PROMPTS = {
    "concise": (
        "Synthetise les resultats ci-dessus en 1-2 lignes max en francais, "
        "avec des citations entre crochets [1], [2]. Ne cite QUE les sources presentes."
    ),
    "balanced": (
        "Synthetise les resultats ci-dessus en une reponse courte (3-5 lignes) en francais, "
        "avec des citations entre crochets [1], [2], etc. Chaque numero correspond a une source "
        "dans les resultats d'outils. Ne cite QUE les sources presentes dans les resultats."
    ),
    "detailed": (
        "Synthetise les resultats ci-dessus en une reponse detaillee (8-12 lignes) en francais, "
        "avec des citations entre crochets [1], [2], etc. Explique le contexte, les details "
        "importants, et cite toutes les sources pertinentes. Sois complet et precis."
    ),
}

_SYNTHESIS_PROMPT = _SYNTHESIS_PROMPTS["balanced"]


def _get_synthesis_prompt() -> str:
    style = _get_setting("ai", "response_style", "balanced")
    return _SYNTHESIS_PROMPTS.get(style, _SYNTHESIS_PROMPTS["balanced"])

_FALLBACK_RESPONSE = (
    "Je ne peux pas repondre a cette question. "
    "Mes sources couvrent : Wikipedia, GitHub, actualites, datasets, "
    "et recherche web (Perplexity, Tavily, Brave, DuckDuckGo, SearXNG)."
)
