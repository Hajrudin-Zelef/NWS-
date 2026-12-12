"""
Source Corpus — index local FTS5 sur les chunks Markdown du corpus RAG.

Contrat (voir docs/40-corpus) :
  - le corpus est une connaissance supplementaire, jamais une dependance ;
  - toute erreur est fail-open : on renvoie un resultat vide, jamais une 500 ;
  - l'index est construit depuis un dossier de chunks (frontmatter YAML + corps) ;
  - reindex incremental par sha256 : seuls les fichiers modifies sont retouches.

Variables d'environnement :
  CORPUS_DIR           dossier racine du corpus, lecture seule (defaut: <repo>/corpus)
  CORPUS_OVERLAY_DIR   couche modifiable (ajouts, surcharges, tombstones)
                       (defaut: <repo>/data/corpus-overlay)
  CORPUS_INDEX_PATH    fichier SQLite de l'index (defaut: <repo>/data/corpus.sqlite)
  RAG_BM25_MIN       seuil optionnel de couverture BM25 (defaut: 0.0, desactive)
  RAG_RERANK_URL     endpoint /rerank (optionnel)
  RAG_RERANK_KEY     cle Bearer du reranker (optionnel)
  RAG_RERANK_MIN     veto de couverture si rerank < seuil (defaut: 0.2)
  RAG_ALLOW_EMPTY_CORPUS  "1" pour autoriser une purge complete de l'index quand
                       le corpus est vide (defaut: purge refusee)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
import unicodedata
from datetime import date as _date
from pathlib import Path
from typing import Any

from core.logging_setup import log_event

logger = logging.getLogger("websearch-agent.corpus")

_REPO = Path(__file__).resolve().parent.parent

CORPUS_DIR = Path(os.getenv("CORPUS_DIR", str(_REPO / "corpus"))).expanduser()
CORPUS_OVERLAY_DIR = Path(
    os.getenv("CORPUS_OVERLAY_DIR", str(_REPO / "data" / "corpus-overlay"))
).expanduser()
INDEX_PATH = Path(os.getenv("CORPUS_INDEX_PATH", str(_REPO / "data" / "corpus.sqlite"))).expanduser()

SCHEMA_VERSION = 2

BM25_MIN = float(os.getenv("RAG_BM25_MIN", "0.0"))
RAG_MIN_RATIO = float(os.getenv("RAG_MIN_RATIO", "0.5"))
# Nombre minimal de termes distincts réellement retrouvés quand la requête en
# porte au moins deux : un seul terme générique (« va ») ne fait pas une
# couverture. Un chunk qui nomme une entité versionnée en est dispensé.
RAG_MIN_MATCHED = int(os.getenv("RAG_MIN_MATCHED", "2"))
# Elargissement conditionnel : sur une question de calendrier qui nomme une
# version, la fiche-reponse peut etre au-dela du top 20 BM25 (mesure 2026-11-22 :
# rangs 29 et 56). Reversible par variable d environnement.
RAG_TEMPORAL_CANDIDATES = int(os.getenv("RAG_TEMPORAL_CANDIDATES", "60"))
RERANK_URL = os.getenv("RAG_RERANK_URL", "").strip().rstrip("/")
RERANK_KEY = os.getenv("RAG_RERANK_KEY", "").strip()
RERANK_MIN = float(os.getenv("RAG_RERANK_MIN", "0.2"))
RERANK_TOP = int(os.getenv("RAG_RERANK_TOP", "20"))

# Seuil de qualite d'une correspondance. Calibre sur le corpus v2026-11-28 :
# requetes pertinentes >= 10.2, faux positif « quelle heure est-il » = 7.0.
# Utilise par /rag (`quality`) et par l'enrichissement de /search.
QUALITY_MIN_BM25 = float(os.getenv("RAG_QUALITY_MIN_BM25", "9.0"))

# Petits mots-outils FR/EN : ils polluent le MATCH sans rien apporter.
_STOPWORDS = {
    "le", "la", "les", "un", "une", "des", "du", "de", "d", "l", "et", "ou",
    "a", "au", "aux", "en", "dans", "sur", "pour", "par", "avec", "sans",
    "ce", "cet", "cette", "ces", "qui", "que", "quoi", "dont", "est", "sont",
    "il", "elle", "ils", "elles", "on", "nous", "vous", "je", "tu", "se",
    "quel", "quelle", "quels", "quelles", "comment", "combien", "pourquoi",
    "quand", "ou", "fait", "faire", "peux", "peut", "veux", "veut", "dire",
    "donner", "sais", "savoir", "connais", "connaitre", "parle", "parler",
    "explique", "expliquer", "merci", "bonjour", "salut", "stp", "svp",
    "aujourd", "hui", "hier", "demain",
    # fragments d'elision FR (qu'est-ce, c'est, n'est, s'il, j'ai, m'a, t-il)
    "qu", "c", "s", "n", "j", "m", "t",
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
    "is", "are", "was", "were", "be", "been", "it", "this", "that", "these",
    "those", "what", "which", "who", "how", "why", "when", "where",
    # Mots évaluatifs / génériques de question : pas une ancre fiable, ils
    # polluent le classement (constaté : « parmi les meilleurs » sort des
    # listicles TV au lieu de la fiche du modèle demandé).
    "parmi", "meilleur", "meilleurs", "meilleure", "meilleures", "mieux", "pire", "pires",
    "vaut", "valent", "valeur", "valeurs",
    "niveau", "niveaux",
    "puissant", "puissante", "puissants", "puissantes", "fort", "forte", "faible", "faibles",
    "bon", "bonne", "bons", "bonnes", "grand", "grande", "petit", "petite",
    "oui", "non", "mais", "donc", "alors", "aussi", "encore", "toujours", "jamais", "rien",
    "tout", "tous", "toutes", "plus", "moins", "tres", "trop", "assez", "beaucoup",
    "vrai", "vraiment", "fiable", "difference", "different", "differentes",
    "best", "top", "better",
    # Mots de suivi (questions de reprise) : sans sujet, ils polluent le classement.
    "sorti", "sortie", "sortir", "sorties", "date", "datee", "sort",
    "lui", "leur", "leurs", "eux", "moi", "toi", "bien",
    # Small talk residuel : « va » matchait « vault », « appelle » n'importe
    # quel « on appelle ». Mesure du 2026-11-21 : « Salur comment tu va? » et
    # « Je m'appelle comment? » etaient couverts (3 extraits hors sujet).
    "va", "vas", "vont", "appelle", "appellent", "appeler", "appele", "appeles",
    "nomme", "nommes", "nomment",
    # Imperatifs et bavardage observes dans les requetes brutes (CETAS, 29/11) :
    # sans filtrage, « cherche gpt astra » remontait Mistral/Claude/Qwen.
    "cherche", "chercher", "recherche", "recherches", "rechercher",
    "verifie", "verifier", "confirme", "confirmer",
    "regarde", "regarder", "bizarre", "bizzare", "pourtant", "sinon",
    "nest", "til", "franchement", "plutot",
    "ete", "annoncer", "annonce", "parait", "paraitre", "semble", "sembler",
    "selon", "demande", "demander", "raconte", "raconter",
    "compare", "comparer", "comparaison", "versus", "vs",
}

# Chunks artefacts produits par le scraper : titre de navigation, corps vide.
_JUNK_TITLE_MARKERS = ("recherche", "🧠")
_MIN_BODY_CHARS = 200


_lock = threading.Lock()
_ensure_lock = threading.Lock()
_ready = False
_last_build: float | None = None
_build_seconds: float | None = None
_chunks = 0
_version = "unknown"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_SCALAR_RE = re.compile(r"^%s:\s*(.+)$", re.MULTILINE)


def _clean_scalar(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value.replace("\\\"", '"').strip()


def _parse_list(front: str, key: str) -> str:
    pattern = re.compile(r"^%s:\s*\[(.*?)\]" % re.escape(key), re.MULTILINE)
    match = pattern.search(front)
    if not match:
        return ""
    raw = match.group(1)
    items = [_clean_scalar(part) for part in raw.split(",")]
    return ", ".join(item for item in items if item)


def _parse_scalar(front: str, key: str) -> str:
    pattern = re.compile(r"^%s:\s*(.+)$" % re.escape(key), re.MULTILINE)
    match = pattern.search(front)
    return _clean_scalar(match.group(1)) if match else ""


def _parse_int_list(front: str, key: str) -> list[int]:
    raw = _parse_list(front, key)
    out: list[int] = []
    for part in raw.split(","):
        try:
            out.append(int(part.strip()))
        except ValueError:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:123"}})
            continue
    return out


def parse_chunk(text: str) -> dict[str, Any]:
    """Extrait frontmatter + corps d'un chunk. Ne leve jamais.

    Tous les champs du frontmatter sont conserves : la provenance
    (source, ancrage, lignes) et les axes de filtrage (role, section,
    acteurs, dates) ne doivent pas etre perdus a l'indexation.
    """
    front = ""
    body = text
    match = _FM_RE.match(text)
    if match:
        front = match.group(1)
        body = text[match.end():]
    keywords = _parse_list(front, "keywords")
    aliases = _parse_list(front, "aliases")
    if aliases:
        merged = [item.strip() for item in keywords.split(",") if item.strip()]
        seen = {item.casefold() for item in merged}
        for alias in (item.strip() for item in aliases.split(",")):
            if alias and alias.casefold() not in seen:
                merged.append(alias)
                seen.add(alias.casefold())
        keywords = ", ".join(merged)
    return {
        "id": _parse_scalar(front, "id"),
        "title": _parse_scalar(front, "title"),
        "keywords": keywords,
        "domain": _parse_scalar(front, "domain"),
        "task": _parse_scalar(front, "task"),
        "role": _parse_scalar(front, "role"),
        "section": _parse_scalar(front, "section"),
        "actors": _parse_list(front, "actors"),
        "dates": _parse_list(front, "dates"),
        "source": _parse_scalar(front, "source"),
        "source_anchor": _parse_scalar(front, "source_anchor"),
        "source_lines": _parse_int_list(front, "source_lines"),
        "body": body.strip(),
    }


# ---------------------------------------------------------------------------
# Requete
# ---------------------------------------------------------------------------

def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _query_terms(query: str, max_terms: int = 6) -> list[str]:
    """Termes informatifs de la requete (minuscule, sans accents, sans stopwords).

    Ignore les chiffres purs et les tokens lettre+chiffre (« k3 ») : l'index FTS
    les decoupe en lettre + chiffre separes, donc ils ne matchent jamais tel quel.
    Le numero de version est porte par `_query_phrases` (phrase exacte).
    """
    terms: list[str] = []
    for raw in re.findall(r"[\w]+", _normalize(query)):
        if len(raw) < 2 or raw in _STOPWORDS:
            continue
        if raw.isdigit() or re.fullmatch(r"[a-z]\d+", raw):
            continue
        if raw not in terms:
            terms.append(raw)
        if len(terms) >= max_terms:
            break
    return terms


_VERSION_NAME_RE = re.compile(r"[a-z]{2,}(?:[\s\-.]*[a-z])?(?:[\s\-.]*\d+)+")


def _version_tokens(query: str) -> list[list[str]]:
    """Tokens des noms versionnés de la requete (« Fable 5.1 » → [fable, 5, 1])."""
    found: list[list[str]] = []
    for match in _VERSION_NAME_RE.finditer(_normalize(query)):
        tokens = re.findall(r"[a-z]+|\d+", match.group(0))
        if len(tokens) < 2 or tokens[0] in _STOPWORDS:
            continue
        found.append(tokens)
    return found


def _query_entities(query: str) -> list[list[str]]:
    """Entites versionnees de la requete, dans l'ordre d'apparition.

    Sert au classement : un document qui nomme *les deux* entites demandees
    (« Fable 5.1 » et « Kimi K3 ») repond mieux qu'un document qui n'en nomme
    qu'une, meme si ce dernier couvre plus de mots generiques.
    """
    return _version_tokens(query)


def _entity_pattern(tokens: list[str]) -> re.Pattern[str]:
    """Regex du nom versionne, tolerante au separateur (« Fable 5.1 », « Fable-5.1 »)."""
    body = r"[^a-z0-9]{0,2}".join(re.escape(token) for token in tokens)
    return re.compile(r"(?<![a-z0-9])" + body + r"(?!\d)")


_DATE_PATTERN = (
    r"(?:(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre"
    r"|january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4}\b"
    # Format US avec jour (« September 1, 2026 ») : invisible sinon, alors que
    # « 1 September 2026 » passait par « september 2026 » (mesure 2026-11-22 :
    # l'extrait Fable 5.1 preferait la ligne Fable 5 « June 2026 »).
    r"|(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+\d{1,2},?\s+\d{4}\b"
    r"|\b20\d{2}-\d{2}-\d{2}\b)"
)
_DATE_RE = re.compile(_DATE_PATTERN)

# Date de *sortie* seulement : « Released 2026-09-01 », « sorti le 2 septembre 2026 ».
# Une date de knowledge cutoff ou de tarif ne repond pas a « il est sorti quand ? ».
_RELEASE_DATE_RE = re.compile(
    r"(?:sorti|sortie|sortir|lance|lancement|disponible|released|release|launched|shipped|available)"
    r"[^.\n]{0,80}?" + _DATE_PATTERN
)

# Date au jour présentée (« 9 juin 2026 », « June 9, 2026 », « 2026-06-09 »).
_FULL_DATE_RE = re.compile(
    r"\b\d{1,2}\s+(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre"
    r"|octobre|novembre|decembre)\s+\d{4}\b"
    r"|\b(?:january|february|march|april|may|june|july|august|september|october"
    r"|november|december)\s+\d{1,2},?\s+\d{4}\b"
    r"|\b20\d{2}-\d{2}-\d{2}\b"
)

# Une date de connaissance (« knowledge cutoff », « date de connaissance »)
# n'est pas une date de sortie : elle ne doit pas repondre a « il est sorti quand ? ».
_CUTOFF_RE = re.compile(
    r"(knowledge cutoff|cutoff|date de connaissance|coupure documentaire|donnees jusqu)"
)


def _has_release_date(text: str) -> bool:
    """Une phrase du texte annonce-t-elle une date de sortie ?"""
    if not text:
        return False
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        norm = _normalize(sentence)
        if _CUTOFF_RE.search(norm):
            continue
        if _RELEASE_DATE_RE.search(norm):
            return True
    return False

# Intention « prix » : la reponse attendue est un montant, pas une date.
_PRICE_QUERY_RE = re.compile(
    r"\b(prix|tarif|tarifs|cout|combien|price|pricing|cost|million|token|tokens)\b"
)

# Intention "classement" : la reponse attendue est un rang, pas une date.
# Declencheurs stricts (jamais "score" ni "index" seuls, trop generiques).
_RANK_QUERY_RE = re.compile(
    r"\b(meilleur|meilleure|meilleurs|meilleures|classement|classe|rang|leaderboard|best|ranking)\b"
)
_RANK_LINE_RE = re.compile(
    r"#\d{1,2}\b|\brank\s*#?\s*\d{1,2}\b|\b\d{1,2}\s*[ee\u1d49]\b",
    re.IGNORECASE,
)
_MONEY_RE = re.compile(r"\$\s*\d|\d\s*\$|\d+(?:[.,]\d+)?\s*/\s*\d+|\beur\b|\busd\b")

# Question de calendrier (« quand est-il sorti ? ») : une date proche du nom
# vaut mieux qu'une fiche de benchmarks sans date.
_TEMPORAL_RE = re.compile(
    r"\b(quand|date|datee|sorti|sortie|sortir|lancement|lance|paru|parution|released|release|when)\b"
)

# Fraicheur : au-dela de ce delai, un extrait « exact » est un instantane
# ancien. Sur une question temporelle on complete alors avec la fiche la plus
# recente de la meme famille (meme nom sans numero de version).
STALE_DAYS = int(os.getenv("RAG_STALE_DAYS", "14"))


def _row_date(row) -> str:
    """Premiere date ISO de la colonne `dates` d'un chunk (vide si absente)."""
    try:
        raw = row["dates"]
    except (IndexError, KeyError):  # silent-ok: colonne absente
        return ""
    m = re.search(r"20\d{2}-\d{2}-\d{2}", raw or "")
    return m.group(0) if m else ""


def _days_old(iso: str) -> float:
    try:
        return (_date.today() - _date.fromisoformat(iso)).days
    except ValueError:  # silent-ok: date illisible = tres ancienne
        return 1e9


_FAMILY_STOP = {
    "sorti", "sortie", "sortir", "quand", "date", "datee", "prix", "coup",
    "vaut", "valeur", "disponible", "nouveau", "nouvelle", "latest", "release",
    "released", "when", "price", "cost", "review", "avis", "test", "comparatif",
}


def _family_words(tokens: list[str], terms: list[str] | None = None) -> list[str]:
    """Nom de famille sans version : [gpt, 6, 1] + [astra] -> [gpt, astra]."""
    words: list[str] = []
    for token in list(tokens) + list(terms or []):
        if token.isdigit() or len(token) < 3 or token in _FAMILY_STOP:
            continue
        if token not in words:
            words.append(token)
    return words[:3]


def _fresh_family_rows(
    family: list[str], corpus_name: str | None, exclude: set[str], after_iso: str
) -> list[Any]:
    """Fiches de la meme famille publiees apres `after_iso` (les plus recentes)."""
    try:
        conn = _connect()
        expr = " AND ".join('"%s"' % word for word in family)
        sql = (
            "SELECT c.path, c.corpus, c.title, c.keywords, c.body, c.dates "
            "FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
            "WHERE chunks_fts MATCH ? AND c.dates != ''"
        )
        params: list[Any] = [expr]
        if after_iso:
            sql += " AND c.dates >= ?"
            params.append(after_iso)
        if corpus_name:
            sql += " AND c.corpus = ?"
            params.append(corpus_name)
        sql += " ORDER BY c.dates DESC LIMIT 60"
        rows = conn.execute(sql, params).fetchall()
        conn.close()
    except Exception as exc:
        logger.warning("recherche famille echouee: %s", exc)
        return []
    today = _date.today().isoformat()
    picked: list[tuple[int, str, Any]] = []
    for row in rows:
        if row["path"] in exclude:
            continue
        day = _row_date(row)
        if not day or day <= after_iso or day > today:
            continue
        title = (row["title"] or "").lower()
        named = int(all(word in title for word in family))
        # Version la plus recente nommee dans le titre (« GPT-6.2 Astra » > « 6.1 »).
        m = re.search(r"(\d+)\.(\d+)", title)
        version = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        picked.append((named, version, day, row))
    # Titre qui nomme la famille, puis version la plus recente, puis date.
    picked.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [row for _named, _ver, _day, row in picked[:2]]


def _date_near_entity(
    body: str, patterns: list[re.Pattern[str]], window: int = 250
) -> bool:
    """Une date de sortie figure-t-elle a proximite du nom demande ?"""
    if not body or not patterns:
        return False
    norm = _normalize(body)
    for pattern in patterns:
        for match in pattern.finditer(norm):
            window_text = norm[max(0, match.start() - window) : match.end() + window]
            if _has_release_date(window_text):
                return True
    return False


def _release_line(body: str, patterns: list[re.Pattern[str]]) -> int:
    """Une meme ligne porte-t-elle le nom demande et sa date de sortie ?

    Signal fort (« Claude Fable 5.1 — released 1 September 2026 ») : contrairement
    a une date voisine, il ne peut pas s'agir d'un knowledge cutoff ou d'un tarif.
    """
    if not body or not patterns:
        return 0
    best = 0
    for line in body.splitlines():
        norm = _normalize(line)
        if _has_release_date(norm) and any(
            pattern.search(norm) for pattern in patterns
        ):
            # 2 = la ligne donne le jour, 1 = le mois seulement : a question
            # egale, la date la plus precise repond mieux (« quand est sorti X »).
            best = 2 if _FULL_DATE_RE.search(norm) else max(best, 1)
            if best == 2:
                break
    return best


def _query_phrases(query: str) -> list[str]:
    """Phrases pour les noms versionnés (« GLM-5.3 » → `"glm 5 3"`, « Kimi K3 » → `"kimi k 3"`).

    L'index FTS tokenise « GLM-5.3 » en `glm 5 3` ; une phrase colle le nom exact,
    la ou le terme `glm` seul matcherait tous les GLM (5.2, 5.3, Quasar 438B…).
    """
    phrases: list[str] = []
    seen: set[str] = set()
    for tokens in _version_tokens(query):
        phrase = " ".join(tokens)
        if phrase not in seen:
            seen.add(phrase)
            phrases.append('"%s"' % phrase)
    return phrases


def entity_labels(query: str) -> list[str]:
    """Entites versionnees lisibles (« gpt 6 2 »), pour l'echo API et les logs."""
    return [" ".join(tokens) for tokens in _query_entities(query)]


def _entity_priority(query: str, hits: list[dict]) -> list[dict]:
    """Place devant les fiches dont le titre nomme l'entite versionnee exacte.

    Tri stable, deux niveaux visibles : entite versionnee, puis le reste dans
    l'ordre recu (qui a deja ete trie par `_title_priority`). Sans entite
    versionnee dans la requete, la liste est renvoyee inchangee — « gpt astra »
    ne doit pas etre reordonne au nom d'une version absente.
    """
    entities = _query_entities(query)
    if not entities or not hits:
        return hits
    patterns = [_entity_pattern(tokens) for tokens in entities]

    def exact(hit: dict) -> bool:
        title = _normalize(str(hit.get("title") or ""))
        return any(pattern.search(title) for pattern in patterns)

    first = [hit for hit in hits if exact(hit)]
    if not first:
        return hits
    rest = [hit for hit in hits if not exact(hit)]
    return first + rest


def _title_priority(query: str, hits: list[dict]) -> list[dict]:
    """Place devant les fiches dont le titre porte un terme de la requete.

    Tri stable : l'ordre relatif (bm25/ancrage) est conserve a l'interieur de
    chaque groupe. Sans titre correspondant, la liste est renvoyee inchangee.
    Corrige le bruit conversationnel : « gpt astra » remontait « §12. OpenAI
    (part 7) » avant les fiches nommees Astra.
    """
    terms = _query_terms(query)
    if not terms or not hits:
        return hits
    wanted = set(terms)

    def matches(hit: dict) -> bool:
        title = _normalize(str(hit.get("title") or ""))
        return any(term in title for term in wanted)

    flagged = [hit for hit in hits if matches(hit)]
    if not flagged:
        return hits
    rest = [hit for hit in hits if not matches(hit)]
    return flagged + rest


def build_match_query(query: str) -> str:
    """Expression FTS5 de recuperation (OR), ensuite filtree par ancrage + ratio.

    Les phrases de version viennent en premier : elles ancrent le modele exact,
    les termes generiques ne font que completer. Mesure sur le corpus reel :
      OR seul                         -> 0/8 hors sujet rejetes
      AND seul                        -> 7/10 reelles, 8/8 hors sujet rejetes
      OR + ancrage + ratio >= 0.5     -> 10/10 reelles, 8/8 hors sujet rejetes
    Un faux negatif est gratuit (le modele repond seul), un faux positif non.
    """
    terms = _query_terms(query)
    phrases = _query_phrases(query)
    if not terms and not phrases:
        return ""
    expanded: list[str] = []
    for term in terms:
        for variant in _expand_term(term):
            if variant not in expanded:
                expanded.append(variant)
    parts = phrases + ['"%s"' % term.replace('"', '""') for term in expanded]
    return " OR ".join(parts)


# Equivalents FR -> EN pour le retrieval. Le corpus est majoritairement
# anglophone : sans cette table, une question française comme « prépayé pour
# du calcul IA » ne retrouve pas une fiche « prepays ... AI computing »
# (mesure 2026-11-28). Les cles sont normalisees (minuscules, sans accents) ;
# chaque synonyme participe au MATCH et a la porte de couverture.
_SYNONYMS: dict[str, tuple[str, ...]] = {
    "prepaye": ("prepay", "prepays", "prepaid", "prepayment", "prepayments"),
    "prepayee": ("prepay", "prepays", "prepaid", "prepayment", "prepayments"),
    "prepayes": ("prepay", "prepays", "prepaid", "prepayment", "prepayments"),
    "prepayer": ("prepay", "prepays", "prepaid", "prepayment"),
    "prepaiement": ("prepayment", "prepay", "prepays", "prepaid"),
    "prepaiements": ("prepayment", "prepay", "prepays", "prepaid"),
    "calcul": ("computing", "compute", "computation", "calculation"),
    "calculs": ("computing", "compute", "computation", "calculation"),
    "informatique": ("computing", "computer", "software"),
    "ia": ("ai",),
    "milliard": ("billion",),
    "milliards": ("billion", "billions"),
    "million": ("million",),
    "millions": ("million", "millions"),
    "rachat": ("acquisition", "acquire", "acquired", "buyout"),
    "acquisition": ("acquisition", "acquire", "acquired"),
    "valorisation": ("valuation", "valued"),
    "levee": ("raise", "raised", "funding"),
    "fonds": ("fund", "funding"),
    "financement": ("funding", "financing", "raise"),
    "revenus": ("revenue", "revenues"),
    "benefice": ("profit", "profits"),
    "benefices": ("profit", "profits"),
    "perte": ("loss", "losses"),
    "pertes": ("loss", "losses"),
    "puce": ("chip", "chips", "semiconductor"),
    "puces": ("chip", "chips", "semiconductor"),
    "processeur": ("processor", "chip", "cpu"),
    "processeurs": ("processor", "chips", "cpu"),
    "memoire": ("memory",),
    "stockage": ("storage",),
    "reseau": ("network", "networking"),
    "reseaux": ("network", "networks", "networking"),
    "securite": ("security",),
    "vulnerabilite": ("vulnerability", "vulnerabilities"),
    "vulnerabilites": ("vulnerability", "vulnerabilities"),
    "modele": ("model", "models"),
    "modeles": ("model", "models"),
    "entreprise": ("company", "companies", "enterprise"),
    "entreprises": ("company", "companies", "enterprise"),
    "societe": ("company", "companies"),
    "societes": ("company", "companies"),
    "gouvernement": ("government",),
    "regulation": ("regulation", "regulatory"),
    "reglementation": ("regulation", "regulatory"),
    "depense": ("spending", "expense", "expenditure"),
    "depenses": ("spending", "expenses", "expenditure"),
    "investissement": ("investment", "investments", "capex"),
    "investissements": ("investment", "investments", "capex"),
    "contrat": ("contract", "contracts", "deal"),
    "accord": ("agreement", "deal"),
    "partenariat": ("partnership", "partner"),
    "prix": ("price", "pricing", "cost"),
    "cout": ("cost", "pricing"),
    "couts": ("cost", "costs", "pricing"),
    "gratuit": ("free",),
    "contexte": ("context",),
    "parametre": ("parameter", "parameters"),
    "parametres": ("parameter", "parameters"),
}


def _expand_term(term: str) -> tuple[str, ...]:
    """Terme de requete suivi de ses synonymes EN (toujours le terme original)."""
    extra = _SYNONYMS.get(term)
    return (term, *extra) if extra else (term,)


def _word_set(text: str) -> set[str]:
    """Mots entiers normalisés (jamais de correspondance de sous-chaîne).

    « va » ne doit pas matcher « vault », « ia » ne doit pas matcher « mia ».
    """
    return set(re.findall(r"[a-z0-9]+", _normalize(text)))


def _anchored(title: str, keywords: str, terms: list[str]) -> bool:
    """Au moins un terme (ou son synonyme EN) figure dans le titre ou les mots-cles."""
    words = _word_set(f"{title or ''} {keywords or ''}")
    return any(variant in words for term in terms for variant in _expand_term(term))


def _matched_terms(title: str, keywords: str, body: str, terms: list[str]) -> int:
    """Nombre de termes de la requete (ou d'un synonyme EN) presents en mots entiers."""
    if not terms:
        return 0
    words = _word_set(f"{title or ''} {keywords or ''} {body or ''}")
    return sum(1 for term in terms if any(v in words for v in _expand_term(term)))


def _ratio(title: str, keywords: str, body: str, terms: list[str]) -> float:
    """Part des termes de la requete presents dans le chunk (titre + corps)."""
    if not terms:
        return 0.0
    return _matched_terms(title, keywords, body, terms) / len(terms)


# ---------------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS collections (
  corpus TEXT PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  version TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  relationship TEXT NOT NULL DEFAULT '',
  delta_of TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '',
  manifest_path TEXT NOT NULL DEFAULT '',
  chunk_count INTEGER NOT NULL DEFAULT 0,
  layer TEXT NOT NULL DEFAULT 'base',
  updated_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS index_runs (
  id INTEGER PRIMARY KEY,
  trigger TEXT NOT NULL DEFAULT 'manual',
  started_at REAL NOT NULL,
  seconds REAL NOT NULL DEFAULT 0,
  added INTEGER NOT NULL DEFAULT 0,
  updated INTEGER NOT NULL DEFAULT 0,
  removed INTEGER NOT NULL DEFAULT 0,
  chunks INTEGER NOT NULL DEFAULT 0,
  error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS chunk_issues (
  path TEXT NOT NULL,
  severity TEXT NOT NULL,
  kind TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '',
  fixable INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (path, kind)
);
CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY,
  path TEXT UNIQUE NOT NULL,
  corpus TEXT NOT NULL,
  doc_id TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  keywords TEXT NOT NULL DEFAULT '',
  domain TEXT NOT NULL DEFAULT '',
  task TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT '',
  section TEXT NOT NULL DEFAULT '',
  actors TEXT NOT NULL DEFAULT '',
  dates TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  source_anchor TEXT NOT NULL DEFAULT '',
  source_lines TEXT NOT NULL DEFAULT '[]',
  sha256 TEXT NOT NULL,
  base_sha TEXT NOT NULL DEFAULT '',
  layer TEXT NOT NULL DEFAULT 'base',
  body TEXT NOT NULL,
  body_len INTEGER NOT NULL DEFAULT 0,
  tokens_est INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  title, keywords, body, domain, actors, section,
  content='chunks', content_rowid='id',
  tokenize="unicode61 remove_diacritics 2"
);
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
  INSERT INTO chunks_fts(rowid, title, keywords, body, domain, actors, section)
  VALUES (new.id, new.title, new.keywords, new.body, new.domain, new.actors, new.section);
END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, title, keywords, body, domain, actors, section)
  VALUES ('delete', old.id, old.title, old.keywords, old.body, old.domain, old.actors, old.section);
END;
CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, title, keywords, body, domain, actors, section)
  VALUES ('delete', old.id, old.title, old.keywords, old.body, old.domain, old.actors, old.section);
  INSERT INTO chunks_fts(rowid, title, keywords, body, domain, actors, section)
  VALUES (new.id, new.title, new.keywords, new.body, new.domain, new.actors, new.section);
END;
"""

_V1_TABLES = ("chunks_fts", "chunks", "collections", "index_runs", "chunk_issues")
_DROP_TRIGGERS = """
DROP TRIGGER IF EXISTS chunks_ai;
DROP TRIGGER IF EXISTS chunks_ad;
DROP TRIGGER IF EXISTS chunks_au;
"""


def _connect() -> sqlite3.Connection:
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(INDEX_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Amene l'index au schema courant. Reconstruction complete si v1."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= SCHEMA_VERSION:
        return
    conn.executescript(_DROP_TRIGGERS)
    for table in _V1_TABLES:
        conn.execute("DROP TABLE IF EXISTS %s" % table)
    conn.executescript(_SCHEMA)
    conn.execute("PRAGMA user_version=%d" % SCHEMA_VERSION)
    conn.commit()
    logger.info("index corpus migre vers le schema v%d", SCHEMA_VERSION)


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_version() -> str:
    for name in ("VERSION", ".version"):
        candidate = CORPUS_DIR / name
        try:
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8").strip()[:64] or "local"
        except OSError:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:336"}})
            pass
    manifest = CORPUS_DIR / "manifest.json"
    try:
        if manifest.is_file():
            stamp = int(manifest.stat().st_mtime)
            return time.strftime("%Y-%m-%d", time.gmtime(stamp))
    except OSError:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:343"}})
        pass
    return "local"


def _iter_base_chunks() -> list[Path]:
    if not CORPUS_DIR.is_dir():
        return []
    out: list[Path] = []
    for path in CORPUS_DIR.rglob("*.md"):
        name = path.name
        if name in ("INDEX.md", "NOTES.md"):
            continue
        if ".vectors" in path.parts or ".git" in path.parts:
            continue
        if path.parent == CORPUS_DIR:
            # Fichiers racine (README...) : pas un corpus.
            continue
        out.append(path)
    return out


def _iter_overlay_chunks() -> list[Path]:
    if not CORPUS_OVERLAY_DIR.is_dir():
        return []
    out: list[Path] = []
    for path in CORPUS_OVERLAY_DIR.rglob("*.md"):
        try:
            parts = path.relative_to(CORPUS_OVERLAY_DIR).parts
        except ValueError:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:372"}})
            continue
        if not parts or parts[0] in ("_overlay", ".git"):
            continue
        if path.name in ("INDEX.md", "NOTES.md"):
            continue
        if len(parts) < 2:
            # Fichiers racine de l'overlay : pas un chunk.
            continue
        out.append(path)
    return out


def _rel(path: Path, root: Path) -> str:
    return str(path.relative_to(root)).replace(os.sep, "/")


def read_deletions() -> dict[str, dict[str, Any]]:
    """Tombstones de l'overlay indexes par chemin relatif. Ne leve jamais."""
    marker = CORPUS_OVERLAY_DIR / "_overlay" / "deletions.json"
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:394"}})
        return {}
    entries = data.get("deleted", []) if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            out[entry["path"]] = entry
    return out


def _read_overlay_collections() -> dict[str, dict[str, Any]]:
    marker = CORPUS_OVERLAY_DIR / "_overlay" / "collections.json"
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:410"}})
        return {}
    collections = data.get("collections", {}) if isinstance(data, dict) else {}
    return collections if isinstance(collections, dict) else {}


def _load_manifests() -> dict[str, dict[str, Any]]:
    """Metadonnees de collections : manifeste racine puis par collection."""
    meta: dict[str, dict[str, Any]] = {}
    root_manifest = CORPUS_DIR / "manifest.json"
    if root_manifest.is_file():
        try:
            data = json.loads(root_manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:423"}})
            data = {}
        for item in data.get("corpora", []) if isinstance(data, dict) else []:
            if isinstance(item, dict) and item.get("corpus"):
                meta[str(item["corpus"])] = item
    if CORPUS_DIR.is_dir():
        for child in CORPUS_DIR.iterdir():
            manifest = child / "manifest.json"
            if not child.is_dir() or not manifest.is_file():
                continue
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:435"}})
                continue
            if not isinstance(data, dict):
                continue
            name = str(data.get("corpus") or child.name)
            meta[name] = data
    return meta


def effective_files() -> list[dict[str, Any]]:
    """Fusion base + overlay : un enregistrement par chunk effectif.

    Ordre de resolution : tombstone > overlay (override/add) > base.
    `base_sha` est le sha du fichier de base surcharge, pour detecter
    une derive si l'amont change.
    """
    base_files = {_rel(path, CORPUS_DIR): path for path in _iter_base_chunks()}
    overlay_files = {_rel(path, CORPUS_OVERLAY_DIR): path for path in _iter_overlay_chunks()}
    deletions = read_deletions()

    out: list[dict[str, Any]] = []
    for rel, base_path in base_files.items():
        if rel in deletions:
            continue
        if rel in overlay_files:
            try:
                base_sha = _sha_text(base_path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:462"}})
                base_sha = ""
            out.append({
                "rel": rel,
                "path": overlay_files[rel],
                "layer": "override",
                "base_sha": base_sha,
                "base_path": str(base_path),
            })
        else:
            out.append({
                "rel": rel,
                "path": base_path,
                "layer": "base",
                "base_sha": "",
                "base_path": str(base_path),
            })
    for rel, overlay_path in overlay_files.items():
        if rel in base_files or rel in deletions:
            continue
        out.append({
            "rel": rel,
            "path": overlay_path,
            "layer": "add",
            "base_sha": "",
            "base_path": "",
        })
    return out


def _entry_for(rel: str) -> dict[str, Any] | None:
    """Entree effective d'un seul chemin (sans scanner tout le corpus)."""
    rel = str(rel or "").replace("\\", "/").lstrip("/")
    parts = [part for part in rel.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    rel = "/".join(parts)
    if rel in read_deletions():
        return None
    base_root = CORPUS_DIR.resolve()
    for root, target in ((CORPUS_OVERLAY_DIR, CORPUS_OVERLAY_DIR / rel), (base_root, base_root / rel)):
        try:
            resolved = target.resolve()
        except OSError:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:505"}})
            continue
        if resolved != root.resolve() and root.resolve() not in resolved.parents:
            return None
    overlay_file = CORPUS_OVERLAY_DIR / rel
    base_file = CORPUS_DIR / rel
    try:
        if overlay_file.is_file():
            base_exists = base_file.is_file()
            return {
                "rel": rel,
                "path": overlay_file,
                "layer": "override" if base_exists else "add",
                "base_sha": _sha_text(base_file.read_text(encoding="utf-8", errors="replace")) if base_exists else "",
                "base_path": str(base_file),
            }
        if base_file.is_file():
            return {"rel": rel, "path": base_file, "layer": "base", "base_sha": "", "base_path": str(base_file)}
    except OSError:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:523"}})
        return None
    return None


def _build_values(rel: str, entry: dict[str, Any]) -> tuple[tuple[Any, ...], str] | None:
    """Valeurs de ligne pour un chunk, ou None s'il doit etre ignore."""
    try:
        raw = entry["path"].read_text(encoding="utf-8", errors="replace")
    except (OSError, AttributeError):
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:532"}})
        return None
    parsed = parse_chunk(raw)
    title_lc = parsed["title"].lower()
    if len(parsed["body"]) < _MIN_BODY_CHARS or any(
        marker in title_lc for marker in _JUNK_TITLE_MARKERS
    ):
        return None
    digest = _sha_text(raw)
    values = (
        rel,
        rel.split("/", 1)[0],
        parsed["id"],
        parsed["title"],
        parsed["keywords"],
        parsed["domain"],
        parsed["task"],
        parsed["role"],
        parsed["section"],
        parsed["actors"],
        parsed["dates"],
        parsed["source"],
        parsed["source_anchor"],
        json.dumps(parsed["source_lines"]),
        digest,
        entry["base_sha"],
        entry["layer"],
        parsed["body"],
        len(parsed["body"]),
        len(parsed["body"]) // 4,
    )
    return values, digest


def _upsert_values(
    conn: sqlite3.Connection,
    rel: str,
    values: tuple[Any, ...],
    digest: str,
    now: float,
    force: bool = False,
) -> str:
    row = conn.execute(
        "SELECT sha256, layer, base_sha FROM chunks WHERE path=?", (rel,)
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO chunks(path, corpus, doc_id, title, keywords, domain, task, "
            "role, section, actors, dates, source, source_anchor, source_lines, sha256, "
            "base_sha, layer, body, body_len, tokens_est, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            values + (now, now),
        )
        return "added"
    if not force and (row["sha256"], row["layer"], row["base_sha"]) == (digest, values[16], values[15]):
        return "skipped"
    conn.execute(
        "UPDATE chunks SET corpus=?, doc_id=?, title=?, keywords=?, domain=?, "
        "task=?, role=?, section=?, actors=?, dates=?, source=?, source_anchor=?, "
        "source_lines=?, sha256=?, base_sha=?, layer=?, body=?, body_len=?, "
        "tokens_est=?, updated_at=? WHERE path=?",
        values[1:] + (now, rel),
    )
    return "updated"


def index_path(rel: str, trigger: str = "mutation") -> dict[str, Any]:
    """Met a jour l'index pour un seul chunk (ajout, edition, suppression).

    Evite une relecture complete du corpus (~12 s sur 425 Mo) apres chaque
    mutation. Les compteurs de collection sont rafraichis dans la foulee.
    """
    global _chunks, _ready, _last_build, _build_seconds, _version

    with _lock:
        try:
            conn = _connect()
        except Exception as exc:
            logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:609"}})
            return {"ok": False, "error": str(exc), "chunks": _chunks}
        try:
            _migrate(conn)
            conn.executescript(_SCHEMA)
            entry = _entry_for(rel)
            built = _build_values(entry["rel"], entry) if entry else None
            now = time.time()
            if built is None:
                cursor = conn.execute("DELETE FROM chunks WHERE path=?", (entry["rel"] if entry else rel,))
                action = "removed" if cursor.rowcount else "none"
                if entry is None:
                    action = "removed"
            else:
                action = _upsert_values(conn, entry["rel"], built[0], built[1], now, force=True)
            _upsert_collections(conn)
            _chunks = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
            _ready = _chunks > 0
            _last_build = now
            _build_seconds = 0.0
            _version = _read_version()
            conn.commit()
            log_event(
                logger, "corpus.mutation.index", level=logging.DEBUG, msg="index par chunk",
                path=rel, action=action, chunks=_chunks, trigger=trigger,
            )
            return {"ok": True, "action": action, "chunks": _chunks, "trigger": trigger}
        except Exception as exc:
            logger.warning("index_path %s echoue: %s", rel, exc)
            return {"ok": False, "error": str(exc), "chunks": _chunks}
        finally:
            conn.close()


def _upsert_collections(conn: sqlite3.Connection) -> None:
    manifests = _load_manifests()
    overlay_collections = _read_overlay_collections()
    now = time.time()
    rows = conn.execute(
        "SELECT corpus, COUNT(*) AS n, "
        "SUM(CASE WHEN layer='base' THEN 1 ELSE 0 END) AS base_n "
        "FROM chunks GROUP BY corpus"
    ).fetchall()
    for row in rows:
        name = row["corpus"]
        meta = manifests.get(name, {})
        patch = overlay_collections.get(name, {}) if isinstance(overlay_collections.get(name), dict) else {}
        merged = {**meta, **patch}
        tags = merged.get("tags", [])
        if isinstance(tags, list):
            tags = ", ".join(str(tag) for tag in tags)
        conn.execute(
            "INSERT INTO collections(corpus, title, description, version, source, "
            "relationship, delta_of, tags, manifest_path, chunk_count, layer, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(corpus) DO UPDATE SET "
            "title=excluded.title, description=excluded.description, version=excluded.version, "
            "source=excluded.source, relationship=excluded.relationship, delta_of=excluded.delta_of, "
            "tags=excluded.tags, manifest_path=excluded.manifest_path, chunk_count=excluded.chunk_count, "
            "layer=excluded.layer, updated_at=excluded.updated_at",
            (
                name,
                str(merged.get("title") or ""),
                str(merged.get("description") or ""),
                str(merged.get("version") or ""),
                str(merged.get("source") or ""),
                str(merged.get("relationship") or ""),
                str(merged.get("delta_of") or ""),
                tags,
                str(merged.get("manifest_path") or ""),
                row["n"],
                "base" if (row["base_n"] or 0) == row["n"] else "mixed",
                now,
            ),
        )
    known = {row["corpus"] for row in rows}
    for name in list(manifests) + list(overlay_collections):
        if name in known:
            continue
        meta = manifests.get(name, {})
        patch = overlay_collections.get(name, {}) if isinstance(overlay_collections.get(name), dict) else {}
        merged = {**meta, **patch}
        tags = merged.get("tags", [])
        if isinstance(tags, list):
            tags = ", ".join(str(tag) for tag in tags)
        conn.execute(
            "INSERT OR IGNORE INTO collections(corpus, title, description, version, source, "
            "relationship, delta_of, tags, manifest_path, chunk_count, layer, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                name,
                str(merged.get("title") or ""),
                str(merged.get("description") or ""),
                str(merged.get("version") or ""),
                str(merged.get("source") or ""),
                str(merged.get("relationship") or ""),
                str(merged.get("delta_of") or ""),
                tags,
                str(merged.get("manifest_path") or ""),
                0,
                "empty",
                now,
            ),
        )


def _layer_counts(conn: sqlite3.Connection, deletions: dict[str, Any]) -> dict[str, int]:
    counts = {"base": 0, "add": 0, "override": 0, "tombstones": len(deletions)}
    for row in conn.execute("SELECT layer, COUNT(*) AS n FROM chunks GROUP BY layer"):
        if row["layer"] in counts:
            counts[row["layer"]] = row["n"]
    return counts


def build_index(force: bool = False, trigger: str = "manual") -> dict[str, Any]:
    """Construit/actualise l'index. Fail-open : retourne l'etat, jamais d'exception."""
    global _ready, _last_build, _chunks, _version, _build_seconds

    started = time.time()
    with _lock:
        try:
            conn = _connect()
        except Exception as exc:  # pragma: no cover - disque indisponible
            logger.warning("index corpus indisponible: %s", exc)
            return {"ok": False, "error": str(exc), "chunks": _chunks}

        try:
            _migrate(conn)
            conn.executescript(_SCHEMA)
            existing = {
                row["path"]: (row["sha256"], row["layer"], row["base_sha"])
                for row in conn.execute("SELECT path, sha256, layer, base_sha FROM chunks")
            }

            # Garde-fou anti-effacement : un index rempli ne doit jamais etre vide
            # parce que CORPUS_DIR est absent ou mal monte (process lance hors du
            # conteneur, test, generation de doc). Sans ce test, la purge des
            # chunks de base se fait sur un dossier vide et le corpus disparait.
            base_existing = sum(
                1 for _sha, layer, _base in existing.values() if layer == "base"
            )
            allow_empty = os.getenv("RAG_ALLOW_EMPTY_CORPUS", "").strip().lower() in (
                "1", "true", "yes",
            )
            if base_existing and not allow_empty and not _iter_base_chunks():
                msg = (
                    "index preserve: %d chunks de base en index mais aucun fichier "
                    "trouve dans %s (CORPUS_DIR absent ou vide)"
                ) % (base_existing, CORPUS_DIR)
                logger.error(msg)
                log_event(
                    logger, "corpus.index.blocked", level=logging.ERROR,
                    msg="purge de l'index refusee", trigger=trigger,
                    chunks=len(existing), corpus_dir=str(CORPUS_DIR),
                )
                conn.execute(
                    "INSERT INTO index_runs(trigger, started_at, seconds, added, updated, "
                    "removed, chunks, error) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        trigger, started, round(time.time() - started, 2),
                        0, 0, 0, len(existing), msg,
                    ),
                )
                conn.commit()
                return {"ok": False, "blocked": True, "error": msg, "chunks": len(existing)}

            seen: set[str] = set()
            added = updated = 0
            now = time.time()

            for entry in effective_files():
                rel = entry["rel"]
                built = _build_values(rel, entry)
                if built is None:
                    # Artefact de collecte : ignore et retire de l'index s'il y etait.
                    continue
                seen.add(rel)
                values, digest = built
                if rel in existing:
                    if not force and existing[rel] == (digest, entry["layer"], entry["base_sha"]):
                        continue
                    conn.execute(
                        "UPDATE chunks SET corpus=?, doc_id=?, title=?, keywords=?, domain=?, "
                        "task=?, role=?, section=?, actors=?, dates=?, source=?, source_anchor=?, "
                        "source_lines=?, sha256=?, base_sha=?, layer=?, body=?, body_len=?, "
                        "tokens_est=?, updated_at=? WHERE path=?",
                        values[1:] + (now, rel),
                    )
                    updated += 1
                else:
                    conn.execute(
                        "INSERT INTO chunks(path, corpus, doc_id, title, keywords, domain, task, "
                        "role, section, actors, dates, source, source_anchor, source_lines, sha256, "
                        "base_sha, layer, body, body_len, tokens_est, created_at, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        values + (now, now),
                    )
                    added += 1

            removed = 0
            for rel in existing:
                if rel not in seen:
                    conn.execute("DELETE FROM chunks WHERE path=?", (rel,))
                    removed += 1

            _upsert_collections(conn)
            _chunks = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
            _last_build = time.time()
            _build_seconds = round(_last_build - started, 2)
            _version = _read_version()
            _ready = _chunks > 0
            layers = _layer_counts(conn, read_deletions())
            conn.execute(
                "INSERT INTO index_runs(trigger, started_at, seconds, added, updated, removed, chunks) "
                "VALUES (?,?,?,?,?,?,?)",
                (trigger, started, _build_seconds, added, updated, removed, _chunks),
            )
            conn.commit()
            logger.info(
                "index corpus: %d chunks (+%d, ~%d, -%d) en %.1fs (base=%d add=%d override=%d tomb=%d)",
                _chunks, added, updated, removed, _build_seconds,
                layers["base"], layers["add"], layers["override"], layers["tombstones"],
            )
            log_event(
                logger, "corpus.index.end", msg="index reconstruit",
                chunks=_chunks, added=added, updated=updated, removed=removed,
                seconds=_build_seconds, layers=layers, trigger=trigger,
            )
            return {
                "ok": True,
                "chunks": _chunks,
                "added": added,
                "updated": updated,
                "removed": removed,
                "seconds": _build_seconds,
                "version": _version,
                "layers": layers,
            }
        except Exception as exc:
            logger.warning("construction de l'index corpus echouee: %s", exc)
            log_event(logger, "corpus.index.error", level=logging.ERROR, msg="index echoue", trigger=trigger, exc_info=True)
            try:
                conn.execute(
                    "INSERT INTO index_runs(trigger, started_at, seconds, error) VALUES (?,?,?,?)",
                    (trigger, started, round(time.time() - started, 2), str(exc)),
                )
                conn.commit()
            except Exception:
                logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:813"}})
                pass
            return {"ok": False, "error": str(exc), "chunks": _chunks}
        finally:
            conn.close()


def ensure_index() -> None:
    """Construit l'index au premier usage (idempotent, un seul build)."""
    if _ready:
        return
    with _ensure_lock:
        if _ready:
            return
        build_index()


# ---------------------------------------------------------------------------
# Recherche
# ---------------------------------------------------------------------------

def _rerank(query: str, texts: list[str]) -> tuple[list[int] | None, float | None]:
    """Reordonne via /rerank. Retourne (ordre, meilleur score) ou (None, None)."""
    if not RERANK_URL or not RERANK_KEY or not texts:
        return None, None
    try:
        import requests

        response = requests.post(
            RERANK_URL + "/rerank",
            json={"query": query, "texts": texts[:RERANK_TOP]},
            headers={"Authorization": f"Bearer {RERANK_KEY}"},
            timeout=4.0,
        )
        if response.status_code != 200:
            logger.warning("rerank: statut %s", response.status_code)
            return None, None
        data = response.json()
        if not isinstance(data, list) or not data:
            return None, None
        ranked = sorted(
            (item for item in data if isinstance(item.get("index"), int)),
            key=lambda item: item.get("score", 0.0),
            reverse=True,
        )
        if not ranked:
            return None, None
        return [item["index"] for item in ranked], float(ranked[0].get("score", 0.0))
    except Exception as exc:
        logger.warning("rerank indisponible: %s", exc)
        return None, None


def _clean_snippet(text: str, limit: int = 400) -> str:
    """Nettoie un extrait Markdown pour l'affichage et l'injection prompt."""
    value = re.sub(r"^\s{0,3}#{1,6}\s*", "", text or "", flags=re.MULTILINE)
    value = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"(\*\*|__|`)", "", value)
    value = re.sub(r"^\s*[-*+]\s+", "• ", value, flags=re.MULTILINE)
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) > limit:
        value = value[: limit - 1].rstrip() + "…"
    return value


def _release_sentence(
    line: str, patterns: list[re.Pattern[str]] | None = None
) -> str | None:
    """Phrase de la ligne qui annonce la date de sortie (hors knowledge cutoff).

    A plusieurs phrases datees, celle qui nomme le modele demande gagne : dans un
    paragraphe qui cite Opus 5 puis Fable 5.1, « Opus 5 est sorti le 24 juillet »
    ne repond pas a la question sur Fable 5.1.
    """
    best: str | None = None
    best_score = -1.0
    for sentence in re.split(r"(?<=[.!?])\s+", line):
        norm = _normalize(sentence)
        if _CUTOFF_RE.search(norm):
            continue
        if not _RELEASE_DATE_RE.search(norm):
            continue
        score = 2.0 * sum(1 for p in patterns or [] if p.search(norm))
        if score > best_score:
            best, best_score = sentence.strip(), score
    return best


def _is_table_separator(line: str) -> bool:
    """Ligne de separation d'un tableau Markdown (« | --- | :--: | »)."""
    cells = line.replace("|", "").strip()
    return bool(cells) and not (set(cells) - set("-: "))


def _line_block(lines: list[str], idx: int) -> str:
    """Ligne seule, ou ligne de tableau precedee de son en-tete.

    Un snippet FTS5 par fenetre de tokens peut couper une ligne de tableau et
    melanger deux lignes (ex. attribuer les specs du modele precedent au suivant).
    """
    if not lines[idx].strip().startswith("|"):
        return lines[idx]
    sep = -1
    for j in range(idx - 1, max(-1, idx - 200), -1):
        cand = lines[j].strip()
        if not cand.startswith("|"):
            break
        cells = cand.replace("|", "").strip()
        if cells and not (set(cells) - set("-: ")):
            sep = j
            break
    block: list[str] = []
    if sep > 0 and lines[sep - 1].strip().startswith("|"):
        block.append(lines[sep - 1])
    block.append(lines[idx])
    # Si la ligne retenue est l'en-tete, les donnees sont juste apres : sans
    # elles l'extrait annonce « | Quantification | Memoire | » et jamais
    # « 239 GB » (constate sur la fiche GLM-5.3, 2026-11-22).
    if idx + 1 < len(lines) and _is_table_separator(lines[idx + 1]):
        for j in range(idx + 2, min(len(lines), idx + 6)):
            if not lines[j].strip().startswith("|"):
                break
            block.append(lines[j])
    return "\n".join(block)


def _best_excerpt(
    body: str,
    terms: list[str],
    limit: int = 600,
    entities: list[list[str]] | None = None,
    prefer_dates: bool = False,
    prefer_prices: bool = False,
    prefer_ranks: bool = False,
) -> str:
    """Extrait les lignes les plus pertinentes (tableau + en-tete + prose).

    Un snippet FTS5 par fenetre de tokens peut couper une ligne de tableau et
    melanger deux lignes (ex. attribuer les specs du modele precedent au suivant).
    On prefere la ligne entiere qui contient le plus de termes, avec l'en-tete du
    tableau, puis la meilleure ligne de prose pour le contexte. Les entites
    versionnees (« Fable 5.1 ») pesent plus lourd que les termes generiques :
    l'extrait doit contenir la version demandee, pas seulement le nom de famille.
    """
    if not body:
        return ""
    lines = body.splitlines()
    for line in lines:
        if line.strip().lower().startswith("**reponse courte**") or line.strip().lower().startswith("**réponse courte**"):
            if not terms or any(term in _normalize(line) for term in terms):
                return _clean_snippet(line[:limit])
    norm_terms = [t for t in terms if t]
    patterns = [_entity_pattern(tokens) for tokens in (entities or [])]
    table_idx = -1
    table_score = -1.0
    prose_idx = -1
    prose_score = -1.0
    date_idx = -1
    date_score = -1.0
    price_idx = -1
    price_score = -1.0
    rank_idx = -1
    rank_score = -1.0
    for i, line in enumerate(lines):
        norm = _normalize(line)
        entity_hits = sum(1 for pattern in patterns if pattern.search(norm))
        hits = sum(1 for t in norm_terms if t in norm) + 2.0 * entity_hits
        if prefer_dates and _has_release_date(norm):
            score = (
                2.0 * entity_hits
                + 1.0
                + (0.6 if _FULL_DATE_RE.search(norm) else 0.0)
                - min(len(line) / 4000.0, 0.4)
            )
            if score > date_score:
                date_score, date_idx = score, i
        if prefer_prices and _MONEY_RE.search(norm):
            score = (
                2.0 * entity_hits
                + 1.5
                + (0.5 if any(t in norm for t in norm_terms) else 0.0)
                - min(len(line) / 4000.0, 0.4)
            )
            if score > price_score:
                price_score, price_idx = score, i
        if prefer_ranks and _RANK_LINE_RE.search(line):
            score = (
                2.0 * entity_hits
                + 1.0
                + (0.5 if any(t in norm for t in norm_terms) else 0.0)
                - min(len(line) / 4000.0, 0.4)
            )
            if score > rank_score:
                rank_score, rank_idx = score, i
        if hits == 0:
            continue
        if line.strip().startswith("|"):
            score = hits + 1.0 - min(len(line) / 4000.0, 0.4)
            if score > table_score:
                table_score, table_idx = score, i
        else:
            score = hits - min(len(line) / 4000.0, 0.4)
            if score > prose_score:
                prose_score, prose_idx = score, i
    parts: list[str] = []
    covered: set[int] = set()
    # Question de prix : le montant passe avant tout le reste.
    if price_idx >= 0:
        price_line = lines[price_idx]
        if price_line.strip().startswith("|"):
            parts.append(_line_block(lines, price_idx))
        else:
            parts.append(price_line)
        covered.add(price_idx)
    # Question de classement : la ligne de rang passe avant le tableau.
    if rank_idx >= 0 and rank_idx not in covered:
        rank_line = lines[rank_idx]
        if rank_line.strip().startswith("|"):
            parts.append(_line_block(lines, rank_idx))
        else:
            parts.append(rank_line)
        covered.add(rank_idx)
    # Pour une question de calendrier, la date de sortie passe en tete : c'est
    # la reponse demandee, et le budget de 600 caracteres couperait la fin.
    if date_idx >= 0 and date_idx not in covered:
        date_line = lines[date_idx]
        if date_line.strip().startswith("|"):
            parts.append(_line_block(lines, date_idx))
        else:
            # Phrase datee seulement : un paragraphe entier noierait la date sous
            # des phrases sans rapport (« au 2 septembre 2026 » d'une intro).
            parts.append(_release_sentence(date_line, patterns) or date_line)
        covered.add(date_idx)
    if table_idx >= 0 and table_idx not in covered:
        parts.append(_line_block(lines, table_idx))
        covered.add(table_idx)
    if prose_idx >= 0 and prose_idx not in covered:
        prose_line = lines[prose_idx]
        parts.append(prose_line)
        # Un titre retenu seul ne dit rien : on ajoute la premiere phrase de
        # prose qui suit (cas « GLM-5.3 — presentation » -> aucun fait).
        if prose_line.lstrip().startswith("#"):
            for j in range(prose_idx + 1, min(len(lines), prose_idx + 12)):
                cand = lines[j].strip()
                if not cand or cand.startswith(("#", "|")):
                    continue
                parts.append(cand)
                break
    if not parts:
        return _clean_snippet(body, limit)
    return _clean_snippet("\n".join(parts), limit)


# Familles de modeles reconnues pour la couverture multi-entites. Volontairement
# ferme : on ne veut pas transformer n'importe quel mot en entite.
_MODEL_FAMILIES: dict[str, str] = {
    "chatgpt": "gpt", "gpt": "gpt", "claude": "claude", "gemini": "gemini",
    "qwen": "qwen", "kimi": "kimi", "deepseek": "deepseek", "mistral": "mistral",
    "grok": "grok", "llama": "llama", "fable": "fable", "mythos": "mythos",
    "nemotron": "nemotron", "sora": "sora", "veo": "veo",
}


def _family_tokens(query: str) -> dict[str, str]:
    """Token brut -> famille, dans l'ordre d'apparition (« qwen4 » -> qwen)."""
    found: dict[str, str] = {}
    for raw in re.findall(r"[\w]+", _normalize(query)):
        family = _MODEL_FAMILIES.get(raw) or _MODEL_FAMILIES.get(re.sub(r"[^a-z]", "", raw))
        if family and family not in found.values():
            found[raw] = family
    return found


def model_families(query: str, max_families: int = 3) -> list[str]:
    """Familles de modeles citees dans la requete, dans l'ordre, dedoublonnees."""
    found: list[str] = []
    for raw in re.findall(r"[\w]+", _normalize(query)):
        # « qwen4 », « gpt6.2 » : la famille est la partie alphabetique
        family = _MODEL_FAMILIES.get(raw) or _MODEL_FAMILIES.get(re.sub(r"[^a-z]", "", raw))
        if family and family not in found:
            found.append(family)
            if len(found) >= max_families:
                break
    return found


def _interleave(primary: list[dict], secondary: list[list[dict]], limit: int) -> list[dict]:
    """Entrelace le resultat principal et un apport par famille secondaire.

    Ordre deterministe : une fiche principale, puis une de chaque famille
    secondaire, et on recommence. Dedoublonnage par `path`, plafond `limit`.
    """
    queues = [list(group) for group in secondary if group]
    out: list[dict] = []
    seen: set[str] = set()

    def take(hit: dict) -> None:
        key = str(hit.get("path") or hit.get("title") or "")
        if key in seen or len(out) >= limit:
            return
        seen.add(key)
        out.append(hit)

    index = 0
    while len(out) < limit and (index < len(primary) or any(queues)):
        if index < len(primary):
            take(primary[index])
            index += 1
        for queue in queues:
            if queue and len(out) < limit:
                take(queue.pop(0))
    return out


def search_multi(query: str, limit: int = 3, corpus_name: str | None = None) -> dict[str, Any]:
    """`search` + apport par famille quand la requete en cite plusieurs.

    « compare gpt astra et qwen4 » ne doit pas rendre uniquement Qwen : une
    recherche ciblee par famille secondaire (max 2) complete le resultat.
    Cout mesure : +50 a 150 ms par famille, sans appel externe.
    """
    base = search(query, limit, corpus_name)
    families = model_families(query)
    if len(families) < 2:
        return base

    # Sujet hors familles (« astra » dans « gpt astra ») : une famille nue
    # (« gpt ») ramenerait Terra/Codex au lieu d'Astra.
    family_raws = set(_family_tokens(query))
    terms = _query_terms(query)
    subject = [term for term in terms if term not in family_raws and not _MODEL_FAMILIES.get(term)]

    groups: list[list[dict]] = []
    best_bm25 = float(base.get("bm25Top") or 0.0)
    covered = bool(base.get("covered"))
    for family in families[:2]:
        raw = next((r for r, f in _family_tokens(query).items() if f == family), family)
        # Modele versionne (« qwen4 ») : le numero suffit a cibler. Famille nue
        # (« gpt ») : on la combine au sujet pour rester sur Astra.
        target = raw if re.search(r"\d", raw) else " ".join([raw] + subject)
        try:
            extra = search(target, 3, corpus_name)
        except Exception as exc:  # fail-open
            logger.debug("recherche famille %s indisponible: %s", family, exc)
            continue
        if not extra.get("hits"):
            continue
        groups.append(list(extra["hits"])[:2])
        best_bm25 = max(best_bm25, float(extra.get("bm25Top") or 0.0))
        covered = covered or bool(extra.get("covered"))

    if not groups:
        return base
    merged = dict(base)
    merged["hits"] = _interleave(list(base.get("hits") or []), groups, max(limit, 5))
    merged["bm25Top"] = round(best_bm25, 3)
    merged["covered"] = covered
    return merged


def search(query: str, limit: int = 3, corpus: str | None = None) -> dict[str, Any]:
    """Recherche dans le corpus. Fail-open : resultat vide si tout echoue."""
    ensure_index()
    match = build_match_query(query)
    if not match or not _ready:
        return {
            "corpusVersion": _version,
            "covered": False,
            "bm25Top": 0.0,
            "rerankTop": None,
            "hits": [],
        }

    try:
        conn = _connect()
        conn.row_factory = sqlite3.Row
        sql = (
            "SELECT c.path, c.corpus, c.title, c.keywords, c.body, c.dates, "
            "c.role, c.domain, "
            "snippet(chunks_fts, 2, '', '', '…', 80) AS snippet, "
            "bm25(chunks_fts, 3.0, 2.0, 1.0, 1.0, 1.0, 1.0) AS score "
            "FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
            "WHERE chunks_fts MATCH ?"
        )
        params: list[Any] = [match]
        if corpus:
            sql += " AND c.corpus = ?"
            params.append(corpus)
        _pre_terms = _query_terms(query)
        _pre_entities = _query_entities(query)
        _pre_temporal = bool(_TEMPORAL_RE.search(_normalize(query)))
        retrieval_limit = RAG_TEMPORAL_CANDIDATES if (_pre_temporal and _pre_entities) else 20
        sql += " ORDER BY score LIMIT ?"
        params.append(retrieval_limit)
        rows = list(conn.execute(sql, params).fetchall())
        canonical_sql = (
            "SELECT c.path, c.corpus, c.title, c.keywords, c.body, c.dates, "
            "c.role, c.domain, "
            "snippet(chunks_fts, 2, '', '', '…', 80) AS snippet, "
            "bm25(chunks_fts, 3.0, 2.0, 1.0, 1.0, 1.0, 1.0) AS score "
            "FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
            "WHERE chunks_fts MATCH ? "
            "AND (c.role = 'canonical' OR c.domain = 'subject')"
        )
        canonical_params: list[Any] = [match]
        if corpus:
            canonical_sql += " AND c.corpus = ?"
            canonical_params.append(corpus)
        canonical_sql += " ORDER BY score LIMIT 10"
        seen_paths = {row["path"] for row in rows}
        rows.extend(
            row for row in conn.execute(canonical_sql, canonical_params).fetchall()
            if row["path"] not in seen_paths
        )
        conn.close()
    except Exception as exc:
        logger.warning("recherche corpus echouee: %s", exc)
        return {
            "corpusVersion": _version,
            "covered": False,
            "bm25Top": 0.0,
            "rerankTop": None,
            "hits": [],
        }

    # Porte de couverture : ancrage titre/mots-cles + ratio de termes, plus
    # exigeance sur les entites versionnees (cf. classement ci-dessous).
    # Mesure : 10/10 requetes reelles, 8/8 hors sujet rejetees.
    terms = _query_terms(query)
    entities = _query_entities(query)
    patterns = [_entity_pattern(tokens) for tokens in entities]
    temporal = bool(_TEMPORAL_RE.search(_normalize(query)))
    scored: list[tuple[int, int, int, int, int, float, sqlite3.Row]] = []
    for row in rows:
        haystack = _normalize(
            f'{row["title"] or ""} {row["keywords"] or ""} {row["body"] or ""}'
        )
        canonical = int(
            (row["role"] or "") == "canonical"
            or (row["domain"] or "") == "subject"
        )
        title_words = _word_set(row["title"] or "")
        canonical_title = (
            sum(1 for term in terms if any(variant in title_words for variant in _expand_term(term)))
            if canonical else 0
        )
        entity_hits = sum(1 for pattern in patterns if pattern.search(haystack))
        # Une entite versionnee exacte vaut ancrage : un titre de tableau
        # (« Figures and metrics ») ne repete pas le nom du modele.
        if not entity_hits and not _anchored(row["title"], row["keywords"], terms):
            continue
        matched = _matched_terms(
            row["title"], row["keywords"], row["body"], terms
        )
        ratio = (matched / len(terms)) if terms else 0.0
        if not entity_hits:
            if ratio < RAG_MIN_RATIO:
                continue
            # Un seul terme générique retrouvé ne fait pas une couverture
            # (« mikrotik crêpes » atteignait 0,5 avec « crêpes » absent).
            if len(terms) >= 2 and matched < RAG_MIN_MATCHED:
                continue
        dated = int(
            temporal
            and entity_hits > 0
            and _date_near_entity(row["body"] or "", patterns)
        )
        released = (
            _release_line(row["body"] or "", patterns)
            if temporal and entity_hits
            else 0
        )
        scored.append((entity_hits, canonical, canonical_title, released, dated, ratio, row))

    # Aucune entite versionnee trouvee : le corpus ne couvre pas la version
    # demandee (« Fable 5.1 » absent, seul « Fable 5 » existe). Mieux vaut ne
    # rien injecter que servir la fiche de la version precedente.
    if not scored or (patterns and not any(item[0] for item in scored)):
        return {
            "corpusVersion": _version,
            "covered": False,
            "bm25Top": 0.0,
            "rerankTop": None,
            "hits": [],
        }

    # Classement : entites couvertes d'abord (un document qui nomme les deux
    # modeles demandes repond mieux qu'un document qui n'en nomme qu'un), puis
    # date de sortie sur la meme ligne que le nom, puis date voisine, puis
    # ratio, puis bm25.
    scored.sort(
        key=lambda item: (
            -item[0],
            -item[1],
            -item[2],
            -item[3],
            -item[4],
            -item[5],
            item[6]["score"],
        )
    )
    rows = [item[6] for item in scored]

    # FTS5 bm25() est negatif : on expose une valeur positive (plus grand = mieux).
    bm25_top = max(0.0, -float(rows[0]["score"]))

    # Fraicheur : sur une question temporelle dont le meilleur extrait est un
    # instantane ancien, on complete avec la fiche la plus recente de la meme
    # famille. Cas reel (2026-11-21) : « GPT-6.1 Astra est-il sorti ? » servait
    # un article du 26/10 annoncant le report, sans la sortie du 6.2 le 17/11.
    fresh: list[Any] = []
    if temporal and entities:
        family = _family_words(entities[0], terms)
        best_date = _row_date(rows[0])
        if len(family) >= 2 and _days_old(best_date) > STALE_DAYS:
            fresh = _fresh_family_rows(
                family, corpus, {row["path"] for row in rows}, best_date
            )

    candidates = [
        {
            "title": row["title"] or row["path"],
            "path": row["path"],
            "corpus": row["corpus"],
            "snippet": _clean_snippet(row["snippet"] or ""),
            "_body": row["body"] or "",
            "dates": _row_date(row),
            "keywords": row["keywords"] or "",
            "role": row["role"] or "",
            "domain": row["domain"] or "",
            "is_canonical": bool(
                (row["role"] or "") == "canonical"
                or (row["domain"] or "") == "subject"
            ),
            "subject": (row["title"] or "") if (
                (row["role"] or "") == "canonical"
                or (row["domain"] or "") == "subject"
            ) else "",
        }
        for row in rows
    ]
    for row in fresh:
        candidates.append(
            {
                "title": row["title"] or row["path"],
                "path": row["path"],
                "corpus": row["corpus"],
                "snippet": "",
                "_body": row["body"] or "",
                "dates": _row_date(row),
                "fresh": True,
            }
        )

    rerank_top: float | None = None
    order, best = _rerank(query, [f"{c['title']}\n{c['snippet']}" for c in candidates])
    if order is not None:
        rerank_top = best
        candidates = [candidates[i] for i in order if 0 <= i < len(candidates)]

    # Porte : requete OR en recuperation, puis ancrage titre/mots-cles
    # et ratio de termes (cf. plus haut). bm25 ne sert qu'au classement.
    covered = bool(rows) and bm25_top >= BM25_MIN
    if rerank_top is not None and rerank_top < RERANK_MIN:
        covered = False

    candidates = _entity_priority(query, _title_priority(query, candidates))
    hits = candidates[: max(1, min(limit, 10))]
    if fresh and not any(hit.get("fresh") for hit in hits):
        newest = next(hit for hit in candidates if hit.get("fresh"))
        size = max(1, min(limit, 10))
        hits = (hits[: max(0, size - 1)] + [newest]) if hits else [newest]
    for hit in hits:
        hit["snippet"] = _best_excerpt(
            hit.pop("_body", ""),
            terms,
            entities=entities,
            prefer_dates=temporal,
            prefer_prices=bool(_PRICE_QUERY_RE.search(_normalize(query))),
            prefer_ranks=bool(_RANK_QUERY_RE.search(_normalize(query))),
        )
    return {
        "corpusVersion": _version,
        "covered": covered,
        "bm25Top": round(bm25_top, 3),
        "rerankTop": None if rerank_top is None else round(rerank_top, 4),
        "hits": hits,
    }


def sources_for_paths(paths: list[str]) -> dict[str, str]:
    """URL d'origine (champ `source`) des chunks demandes, par chemin."""
    wanted = [str(p) for p in (paths or []) if p]
    if not wanted:
        return {}
    try:
        conn = _connect()
        marks = ",".join("?" for _ in wanted)
        rows = conn.execute(
            f"SELECT path, source FROM chunks WHERE path IN ({marks})", wanted
        ).fetchall()
        conn.close()
    except Exception as exc:  # fail-open
        logger.debug("sources_for_paths indisponible: %s", exc)
        return {}
    return {row["path"]: (row["source"] or "") for row in rows}


def corpora() -> list[dict[str, Any]]:
    """Liste des corpus indexes avec leur nombre de chunks."""
    ensure_index()
    try:
        conn = _connect()
        rows = conn.execute(
            "SELECT corpus, COUNT(*) AS chunks FROM chunks GROUP BY corpus ORDER BY corpus"
        ).fetchall()
        conn.close()
    except Exception as exc:
        logger.warning("liste des corpus echouee: %s", exc)
        return []
    return [{"corpus": row["corpus"], "chunks": row["chunks"]} for row in rows]


def status() -> dict[str, Any]:
    """Etat de l'index pour la supervision.

    Les compteurs sont lus dans la base, pas dans les variables du process :
    un rebuild lance depuis un autre process (CLI, import, script) ne met pas
    a jour `_chunks` / `_version` du serveur, qui affichait alors un compte
    perime (19448 au lieu de 24345 le 2026-11-21).
    """
    ensure_index()
    size_bytes = 0
    try:
        if INDEX_PATH.is_file():
            size_bytes = INDEX_PATH.stat().st_size
    except OSError:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:1059"}})
        pass
    chunks_count = _chunks
    last_build = _last_build
    build_seconds = _build_seconds
    try:
        conn = _connect()
        chunks_count = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
        corpora_count = conn.execute(
            "SELECT COUNT(DISTINCT corpus) AS n FROM chunks"
        ).fetchone()["n"]
        layers = _layer_counts(conn, read_deletions())
        run = conn.execute(
            "SELECT started_at, seconds FROM index_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if run is not None:
            last_build = run["started_at"]
            build_seconds = run["seconds"]
        conn.close()
    except Exception:
        logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus.py:1068"}})
        corpora_count = 0
        layers = {"base": 0, "add": 0, "override": 0, "tombstones": 0}
    age_days = None
    if last_build is not None:
        age_days = round((time.time() - float(last_build)) / 86400, 2)
    return {
        "corpusVersion": _read_version(),
        "chunks": chunks_count,
        "corpora": corpora_count,
        "corpusDir": str(CORPUS_DIR),
        "overlayDir": str(CORPUS_OVERLAY_DIR),
        "indexPath": str(INDEX_PATH),
        "indexSizeBytes": size_bytes,
        "lastBuild": last_build,
        "buildSeconds": build_seconds,
        "ageDays": age_days,
        "minRatio": RAG_MIN_RATIO,
        "minMatched": RAG_MIN_MATCHED,
        "rerank": bool(RERANK_URL and RERANK_KEY),
        "rerankMin": RERANK_MIN,
        "schemaVersion": SCHEMA_VERSION,
        "layers": layers,
    }


if __name__ == "__main__":  # pragma: no cover - outil manuel
    print(json.dumps(build_index(force=True), ensure_ascii=False, indent=2))
    print(json.dumps(status(), ensure_ascii=False, indent=2))
