"""Catalogue des plug-ins NWS (connecteurs, MCP, skills, natifs).

Le catalogue est statique et livré avec l'application. Les installations sont
stockées dans ``settings.json`` (section ``plugins.installed``) ; les secrets
passent par ``core.secrets`` (section ``api_keys``, clés ``PLUGIN_*``).

Aucun code tiers n'est exécuté : les entrées ``connector`` et ``mcp`` sont
déclaratives, les ``skill`` sont des prompts, les ``native`` sont intégrées.
"""

from __future__ import annotations

from typing import Any

# Types : native, connector, mcp, skill, bundle
# Directions : inbound (app -> NWS), outbound (NWS -> service), both
# Statuts : included (déjà intégré), available (installable), coming_soon

_WEB = "/admin/img/providers/web-search"
_CONN = "/admin/img/providers/connecteurs"
_PLUG = "/admin/img/plugins"


def _p(
    pid: str,
    name: str,
    ptype: str,
    author: str,
    description: str,
    *,
    category: str,
    tier: str = "premium",
    direction: str = "inbound",
    status: str = "available",
    logo: str | None = None,
    logo_dark: str | None = None,
    verified: bool = True,
    scopes: list[str] | None = None,
    config: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": pid,
        "name": name,
        "type": ptype,
        "author": author,
        "description": description,
        "category": category,
        "tier": tier,
        "direction": direction,
        "status": status,
        "logo": logo,
        "logo_dark": logo_dark,
        "verified": verified,
        "scopes": scopes or [],
        "config": config or [],
    }


def _key(name: str = "Clé API", *, required: bool = True, hint: str = "") -> dict:
    return {
        "key": "api_key",
        "label": name,
        "type": "password",
        "required": required,
        "hint": hint or "Stockée chiffrée dans settings.json.",
    }


def _url(name: str = "URL", *, required: bool = True, hint: str = "") -> dict:
    return {
        "key": "base_url",
        "label": name,
        "type": "url",
        "required": required,
        "hint": hint or "https://…",
    }


def _text(key: str, label: str, *, required: bool = False, hint: str = "") -> dict:
    return {
        "key": key,
        "label": label,
        "type": "text",
        "required": required,
        "hint": hint,
    }


def _pw(key: str, label: str, *, required: bool = False, hint: str = "") -> dict:
    return {
        "key": key,
        "label": label,
        "type": "password",
        "required": required,
        "hint": hint or "Stocké chiffré dans settings.json.",
    }


CATALOG: list[dict[str, Any]] = [
    # ── Inclus / natifs (gratuit) ────────────────────────────────────────
    _p("webhook", "Webhook générique", "native", "NWS",
       "Recevez des événements signés (chat, recherche, alertes).",
       category="Inclus", tier="free", status="included",
       logo=f"{_PLUG}/inclus/webhook-generique.svg",
       config=[_url("URL de réception", required=False)]),
    _p("rss", "RSS", "native", "NWS",
       "Suivez des flux RSS et injectez-les dans l'agent.",
       category="Inclus", tier="free", status="included",
       logo=f"{_PLUG}/inclus/rss.svg", logo_dark=f"{_PLUG}/inclus/rss-blanc.svg"),
    _p("fetch", "Fetch", "native", "NWS",
       "Récupérez une page web et extrayez son contenu.",
       category="Inclus", tier="free", status="included",
       logo=f"{_PLUG}/inclus/fetch.svg"),
    _p("time", "Time", "native", "NWS",
       "Donnez à l'agent l'heure et la date courantes.",
       category="Inclus", tier="free", status="included",
       logo=f"{_PLUG}/inclus/time.svg"),
    _p("memory", "Memory", "native", "NWS",
       "Mémorisez des faits et préférences entre les sessions.",
       category="Inclus", tier="free", status="included",
       logo=f"{_PLUG}/inclus/memory.svg"),
    _p("filesystem", "Filesystem", "native", "NWS",
       "Lisez des fichiers locaux dans un dossier autorisé.",
       category="Inclus", tier="free", status="included",
       logo=f"{_PLUG}/inclus/filesystem.svg"),
    _p("mcp-local", "MCP local générique", "mcp", "NWS",
       "Connectez un serveur MCP local (endpoint HTTP) à l'agent.",
       category="Inclus", tier="free", status="included",
       logo=f"{_PLUG}/inclus/mcp-local.svg",
       logo_dark=f"{_PLUG}/inclus/mcp-local-blanc.svg",
       config=[{"key": "command", "label": "Commande", "type": "text",
                "required": True, "hint": "ex. npx -y @modelcontextprotocol/server-filesystem"}],
       scopes=["mcp:tools"]),
    _p("mcp-server", "Serveur MCP NWS", "mcp", "NWS",
       "Exposez search, corpus_search et deepsearch à vos apps MCP.",
       category="Inclus", tier="free", direction="inbound", status="included",
       logo=f"{_PLUG}/mcp/mcp-distant.svg",
       logo_dark=f"{_PLUG}/mcp/mcp-distant-blanc.svg",
       scopes=["mcp:tools"]),
    _p("wikipedia", "Wikipedia", "native", "Wikimedia",
       "Recherche encyclopédique multilingue.",
       category="Inclus", tier="free", status="included",
       logo=f"{_WEB}/wikipedia.svg", logo_dark=f"{_WEB}/wikipedia-blanc.svg"),
    _p("searxng", "SearXNG", "native", "SearXNG",
       "Méta-moteur auto-hébergé, sans tracking.",
       category="Inclus", tier="free", status="included",
       logo=f"{_PLUG}/inclus/fetch.svg"),

    # ── Recherche web (Premium, déjà intégrée) ───────────────────────────
    _p("tavily", "Tavily", "connector", "Tavily",
       "Recherche web optimisée pour les agents.",
       category="Recherche web", tier="premium", direction="outbound",
       status="included", logo=f"{_WEB}/tavily.png", scopes=["search:read"],
       config=[_key("Clé API Tavily")]),
    _p("exa", "Exa", "connector", "Exa",
       "Recherche sémantique et neuronale.",
       category="Recherche web", tier="premium", direction="outbound",
       status="included", logo=f"{_WEB}/exa.png", scopes=["search:read"],
       config=[_key("Clé API Exa")]),
    _p("brave", "Brave Search", "connector", "Brave",
       "Index web indépendant, respectueux de la vie privée.",
       category="Recherche web", tier="premium", direction="outbound",
       status="included", logo=f"{_WEB}/brave.svg", scopes=["search:read"],
       config=[_key("Clé API Brave")]),
    _p("youcom", "You.com", "connector", "You.com",
       "Recherche web et réponses citées.",
       category="Recherche web", tier="premium", direction="outbound",
       status="included", logo=f"{_WEB}/you-com.png", scopes=["search:read"],
       config=[_key("Clé API You.com")]),
    _p("parallel", "Parallel Search", "connector", "Parallel Web Systems",
       "Recherche web à grande échelle.",
       category="Recherche web", tier="premium", direction="outbound",
       status="included", logo=f"{_WEB}/parallel.png", scopes=["search:read"],
       config=[_key("Clé API Parallel")]),
    _p("oxylabs", "Oxylabs", "connector", "Oxylabs",
       "Collecte web et SERP à grande échelle.",
       category="Recherche web", tier="premium", direction="outbound",
       status="included", logo=f"{_WEB}/oxylabs.png", scopes=["search:read"],
       config=[_key("Clé API Oxylabs")]),
    _p("firecrawl", "Firecrawl", "connector", "Firecrawl",
       "Crawl et extraction de pages web.",
       category="Recherche web", tier="premium", direction="outbound",
       status="included", logo=f"{_WEB}/firecrawl.png", scopes=["search:read"],
       config=[_key("Clé API Firecrawl")]),
    _p("jina", "Jina Reader", "connector", "Jina AI",
       "Lecture et extraction de contenu web.",
       category="Recherche web", tier="premium", direction="outbound",
       status="included", logo=f"{_CONN}/jina.png", scopes=["search:read"],
       config=[_key("Clé API Jina", required=False)]),
    _p("context7", "Context7", "connector", "Context7",
       "Documentation à jour pour les bibliothèques et frameworks.",
       category="Recherche web", tier="premium", direction="outbound",
       status="available", logo=f"{_PLUG}/recherche-web/context7.png",
       scopes=["search:read"], config=[_key("Clé API Context7")]),

    # ── Productivité (Premium, v2 sortant) ───────────────────────────────
    _p("notion", "Notion", "connector", "Notion",
       "Pages, bases de données et recherche dans Notion.",
       category="Productivité", direction="outbound", status="available",
       logo=f"{_PLUG}/productivite/notion.svg",
       logo_dark=f"{_PLUG}/productivite/notion-blanc.svg",
       scopes=["connector:read"], config=[_key("Token d'intégration")]),
    _p("google-drive", "Google Drive", "connector", "Google",
       "Documents et fichiers Google Drive.",
       category="Productivité", direction="outbound", status="available",
       logo=f"{_PLUG}/productivite/google-drive.svg",
       logo_dark=f"{_PLUG}/productivite/google-drive-blanc.svg",
       scopes=["connector:read"],
       config=[
           _key("Jeton OAuth Google Drive", required=False,
                hint="Access token, ou laisser vide si un refresh token est fourni."),
           _text("client_id", "Client ID OAuth"),
           _pw("client_secret", "Client secret OAuth"),
           _pw("refresh_token", "Refresh token OAuth"),
       ]),
    _p("gmail", "Gmail", "connector", "Google",
       "Lecture et envoi d'e-mails.",
       category="Productivité", direction="outbound", status="available",
       logo=f"{_PLUG}/productivite/gmail.svg",
       logo_dark=f"{_PLUG}/productivite/gmail-blanc.svg",
       scopes=["connector:read", "connector:write"],
       config=[
           _key("Jeton OAuth Gmail", required=False,
                hint="Access token, ou laisser vide si un refresh token est fourni."),
           _text("client_id", "Client ID OAuth"),
           _pw("client_secret", "Client secret OAuth"),
           _pw("refresh_token", "Refresh token OAuth"),
       ]),
    _p("slack", "Slack", "connector", "Slack",
       "Messages, canaux et notifications Slack.",
       category="Productivité", direction="outbound", status="available",
       logo=f"{_PLUG}/productivite/slack.png",
       scopes=["connector:read", "connector:write"], config=[_key("Token bot")]),
    _p("github", "GitHub", "connector", "GitHub",
       "Dépôts, issues, pull requests et code.",
       category="Productivité", direction="outbound", status="available",
       logo=f"{_PLUG}/productivite/github.svg",
       logo_dark=f"{_PLUG}/productivite/github-blanc.svg",
       scopes=["connector:read"], config=[_key("Token GitHub")]),
    _p("gitlab", "GitLab", "connector", "GitLab",
       "Projets, merge requests et pipelines.",
       category="Productivité", direction="outbound", status="available",
       logo=f"{_PLUG}/productivite/gitlab.svg",
       logo_dark=f"{_PLUG}/productivite/gitlab-blanc.svg",
       scopes=["connector:read"], config=[_key("Token GitLab")]),
    _p("n8n", "n8n", "connector", "n8n",
       "Déclenchez et pilotez des workflows n8n.",
       category="Productivité", direction="both", status="available",
       logo=f"{_PLUG}/productivite/n8n.svg",
       logo_dark=f"{_PLUG}/productivite/n8n-blanc.svg",
       scopes=["connector:read", "connector:write"],
       config=[_url("URL n8n"), _key("Clé API n8n")]),
    _p("zapier", "Zapier", "connector", "Zapier",
       "Connectez NWS à des milliers d'apps via Zapier.",
       category="Productivité", direction="both", status="available",
       logo=f"{_PLUG}/productivite/zapier.svg",
       logo_dark=f"{_PLUG}/productivite/zapier-blanc.svg",
       scopes=["connector:write"], config=[_url("Webhook Zapier")]),
    _p("make", "Make", "connector", "Make",
       "Automatisez des scénarios Make.",
       category="Productivité", direction="both", status="available",
       logo=f"{_PLUG}/productivite/make.svg",
       logo_dark=f"{_PLUG}/productivite/make-blanc.svg",
       scopes=["connector:write"], config=[_url("Webhook Make")]),

    # ── Données (Premium, v2 sortant) ────────────────────────────────────
    _p("postgresql", "PostgreSQL", "connector", "PostgreSQL",
       "Interrogez une base PostgreSQL en lecture.",
       category="Données", direction="outbound", status="available",
       logo=f"{_PLUG}/donnees/postgresql.svg",
       logo_dark=f"{_PLUG}/donnees/postgresql-blanc.svg",
       scopes=["connector:read"],
       config=[_key("DSN PostgreSQL")]),
    _p("mysql", "MySQL", "connector", "MySQL",
       "Interrogez une base MySQL.",
       category="Données", direction="outbound", status="available",
       logo=f"{_PLUG}/donnees/mysql.svg",
       logo_dark=f"{_PLUG}/donnees/mysql-blanc.svg",
       scopes=["connector:read"], config=[_key("DSN MySQL")]),
    _p("sqlite", "SQLite", "connector", "SQLite",
       "Lisez un fichier SQLite local.",
       category="Données", direction="outbound", status="available",
       logo=f"{_PLUG}/donnees/sqlite.svg",
       logo_dark=f"{_PLUG}/donnees/sqlite-blanc.svg",
       scopes=["connector:read"], config=[_url("Chemin du fichier SQLite")]),
    _p("redis", "Redis", "connector", "Redis",
       "Lisez un cache ou un magasin Redis.",
       category="Données", direction="outbound", status="available",
       logo=f"{_PLUG}/donnees/redis.svg",
       logo_dark=f"{_PLUG}/donnees/redis-blanc.svg",
       scopes=["connector:read"], config=[_key("URL Redis")]),
    _p("s3", "Amazon S3", "connector", "Amazon Web Services",
       "Accédez à un bucket S3.",
       category="Données", direction="outbound", status="available",
       logo=f"{_PLUG}/donnees/s3.png",
       scopes=["connector:read"], config=[_url("Endpoint S3"), _text("bucket", "Bucket (optionnel)"), {"key": "access_key", "label": "Access key", "type": "text", "required": True, "hint": "Identifiant d'accès."}, _key("Secret key")]),
    _p("minio", "MinIO", "connector", "MinIO",
       "Stockage objet compatible S3.",
       category="Données", direction="outbound", status="available",
       logo=f"{_PLUG}/donnees/minio.svg",
       logo_dark=f"{_PLUG}/donnees/minio-blanc.svg",
       scopes=["connector:read"], config=[_url("Endpoint MinIO"), _text("bucket", "Bucket (optionnel)"), {"key": "access_key", "label": "Access key", "type": "text", "required": True, "hint": "Identifiant d'accès."}, _key("Secret key")]),
    _p("elasticsearch", "Elasticsearch", "connector", "Elastic",
       "Recherche dans un index Elasticsearch.",
       category="Données", direction="outbound", status="available",
       logo=f"{_PLUG}/donnees/elasticsearch.svg",
       logo_dark=f"{_PLUG}/donnees/elasticsearch-blanc.svg",
       scopes=["connector:read"], config=[_url("URL Elasticsearch"), _key("Clé API")]),
    _p("qdrant", "Qdrant", "connector", "Qdrant",
       "Recherche vectorielle dans Qdrant.",
       category="Données", direction="outbound", status="available",
       logo=f"{_PLUG}/donnees/qdrant.svg",
       logo_dark=f"{_PLUG}/donnees/qdrant-blanc.svg",
       scopes=["connector:read"],
       config=[
           _url("URL Qdrant"),
           _key("Clé API", required=False),
           _text("collection", "Collection"),
           _url("Endpoint embeddings (optionnel)", required=False,
                hint="API OpenAI-compatible /embeddings pour la recherche vectorielle."),
           _text("embedding_model", "Modèle d'embeddings"),
           _pw("embedding_key", "Clé embeddings"),
           _text("text_field", "Champ texte (fallback)"),
       ]),

    # ── MCP (Premium) ────────────────────────────────────────────────────
    _p("mcp-remote", "MCP distant (HTTP/SSE)", "mcp", "NWS",
       "Connectez un serveur MCP distant à l'agent.",
       category="MCP", direction="outbound", status="available",
       logo=f"{_PLUG}/mcp/mcp-distant.svg",
       logo_dark=f"{_PLUG}/mcp/mcp-distant-blanc.svg",
       scopes=["mcp:tools"],
       config=[_url("Endpoint MCP"), _key("Token", required=False)]),
    _p("docker", "Docker", "mcp", "Docker",
       "Pilotez des conteneurs et images Docker.",
       category="MCP", direction="outbound", status="available",
       logo=f"{_PLUG}/mcp/docker.svg",
       logo_dark=f"{_PLUG}/mcp/docker-blanc.svg",
       scopes=["mcp:tools"], config=[_url("Endpoint MCP Docker"), _key("Token", required=False)]),
    _p("kubernetes", "Kubernetes", "mcp", "Kubernetes",
       "Interrogez et pilotez un cluster Kubernetes.",
       category="MCP", direction="outbound", status="available",
       logo=f"{_PLUG}/mcp/kubernetes.svg",
       logo_dark=f"{_PLUG}/mcp/kubernetes-blanc.svg",
       scopes=["mcp:tools"], config=[_url("Endpoint MCP Kubernetes"), _key("Token", required=False)]),
    _p("playwright", "Browser (Playwright)", "mcp", "Playwright",
       "Naviguez et extrayez des pages dynamiques.",
       category="MCP", direction="outbound", status="available",
       logo=f"{_PLUG}/mcp/playwright.svg",
       scopes=["mcp:tools"], config=[_url("Endpoint MCP Playwright"), _key("Token", required=False)]),
    _p("sequential-thinking", "Sequential Thinking", "mcp", "NWS",
       "Raisonnement structuré en étapes.",
       category="MCP", direction="outbound", status="available",
       logo=f"{_PLUG}/mcp/sequential-thinking.svg",
       scopes=["mcp:tools"], config=[_url("Endpoint MCP Sequential Thinking"), _key("Token", required=False)]),

    # ── Skills (Premium) ─────────────────────────────────────────────────
    _p("skill-resume", "Résumé", "skill", "NWS",
       "Résume un document ou un fil de discussion.",
       category="Skills", status="available",
       logo=f"{_PLUG}/skills/resume.svg"),
    _p("skill-extraction", "Extraction de documents", "skill", "NWS",
       "Extrait les entités, dates et chiffres clés.",
       category="Skills", status="available",
       logo=f"{_PLUG}/skills/extraction-documents.svg"),
    _p("skill-veille", "Veille", "skill", "NWS",
       "Surveille un sujet et produit une synthèse datée.",
       category="Skills", status="available",
       logo=f"{_PLUG}/skills/veille.svg"),
    _p("skill-rag", "RAG documentaire", "skill", "NWS",
       "Répond en s'appuyant sur le corpus documentaire.",
       category="Skills", status="available",
       logo=f"{_PLUG}/skills/rag-documentaire.svg"),
    _p("skill-reports", "Génération de rapports", "skill", "NWS",
       "Produit un rapport structuré avec sources.",
       category="Skills", status="available",
       logo=f"{_PLUG}/skills/generation-rapports.svg"),
    _p("skill-translation", "Traduction", "skill", "NWS",
       "Traduit en conservant le sens et les termes techniques.",
       category="Skills", status="available",
       logo=f"{_PLUG}/skills/traduction.svg"),
]

CATALOG_BY_ID: dict[str, dict[str, Any]] = {item["id"]: item for item in CATALOG}

SKILL_PROMPTS: dict[str, str] = {
    "skill-resume": (
        "Quand on te demande un résumé, produis une synthèse courte et "
        "structurée : idées clés, décisions, prochaines étapes."
    ),
    "skill-extraction": (
        "Pour l'extraction, liste les entités (personnes, organisations, "
        "lieux), les dates et les chiffres avec leur contexte."
    ),
    "skill-veille": (
        "Pour la veille, présente les faits datés, les sources et les "
        "tendances ; distingue clairement ce qui est confirmé de ce qui est "
        "spéculatif."
    ),
    "skill-rag": (
        "Pour le RAG, appuie chaque affirmation sur une source du corpus et "
        "signale explicitement les lacunes."
    ),
    "skill-reports": (
        "Pour un rapport, structure en contexte, analyse, risques, "
        "recommandations et sources."
    ),
    "skill-translation": (
        "Pour la traduction, conserve le sens, le ton et les termes "
        "techniques ; ne traduis pas les noms propres."
    ),
}


def catalog() -> list[dict[str, Any]]:
    return [dict(item) for item in CATALOG]


def get(plugin_id: str) -> dict[str, Any] | None:
    item = CATALOG_BY_ID.get(plugin_id)
    return dict(item) if item else None


def secret_key(plugin_id: str, field: str) -> str:
    return f"PLUGIN_{plugin_id.upper().replace('-', '_')}_{field.upper()}"


def enabled_skills(installed: dict[str, Any]) -> list[str]:
    return [
        pid for pid, state in installed.items()
        if state.get("enabled") and pid in SKILL_PROMPTS
    ]
