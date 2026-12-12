"""
Agent IA ultra-rapide avec function-calling via OpenRouter.
Selection aleatoire des modeles par requete, execution parallele des outils.
L'utilisateur ne remarque rien — tout est transparent.

Refactore : les modules suivants ont ete extraits :
- settings.py : lecture de settings.json
- cache.py : cache LRU
- prompts.py : prompts et detection de refus
- models.py : pool de modeles et clients OpenAI
- parser.py : parsing DSML et JSON
- tools.py : registry des outils de recherche
"""

import asyncio
import contextvars
import json
import logging
import time

from dotenv import load_dotenv

from core.cache import _get_cached, _set_cached
from core.logging_setup import log_event
from core.opencode import reasoning_kwargs
from sources.clean import clean_tool_result
from core.models import (
    _get_async_client,
    _get_client,
    _get_max_tokens_synthesis,
    _get_max_tokens_tool,
    _get_search_speed_config,
    _pick_random_models,
    block_provider,
    completion_budget,
    provider_block_remaining,
    provider_name,
)
from core.parser import _parse_dsml_tool_calls, _parse_json_tool_calls
from core.prompts import (
    _get_synthesis_prompt,
    _get_system_prompt,
)

# Imports des modules extraits (core/)
from core.settings import _get_setting
from core.tools import (
    TOOL_FUNCTIONS,
    TOOLS_REGISTRY,
    _filter_tools,
)
from sources.router import route_multi, route_query
from threads import get_thread_context_tokens

load_dotenv()

logger = logging.getLogger("websearch-agent")


def _forced_client_for(meta: dict, session: str | None):
    """Client impose par un modele explicite (OpenCode, LiteLLM ou natif)."""
    provider = meta.get("provider")
    if provider in ("go", "zen"):
        from core.opencode import client_for

        return client_for(f"{provider}:{meta['id']}", 30.0, session)
    if provider == "litellm":
        from core.litellm_client import client_for

        return client_for(meta["id"], 30.0)
    return _get_async_client(meta["id"], timeout=30.0, provider=provider)


# Sources vues pendant l'execution des outils (par requete).
_LAST_SOURCES = contextvars.ContextVar("last_sources", default=None)

# Plafond absolu d'un nouvel essai quand une reponse revient vide.
_MAX_COMPLETION_BUDGET = 4000

# ============================================================================
# TOOL EXECUTION — parallele
# ============================================================================

def _build_tool_call_message(message) -> dict:
    msg_dict: dict = {"role": message.role}
    if message.content:
        msg_dict["content"] = message.content
    if message.tool_calls:
        msg_dict["tool_calls"] = [
            {
                "id": tc.id,
                "type": tc.type,
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            }
            for tc in message.tool_calls
        ]
    return msg_dict


def _deduplicate_tool_calls(tool_calls: list) -> list:
    """Supprime les tool calls en double (meme outil + meme query)."""
    seen = set()
    unique = []
    for tc in tool_calls:
        key = f"{tc.function.name}:{tc.function.arguments}"
        if key not in seen:
            seen.add(key)
            unique.append(tc)
    return unique


def _all_tools_failed(tool_results: list[dict]) -> bool:
    """Verifie si tous les resultats d'outils sont des erreurs."""
    if not tool_results:
        return True
    for r in tool_results:
        if r.get("role") == "tool":
            try:
                content = json.loads(r.get("content", "{}"))
            except (json.JSONDecodeError, TypeError):
                logger.debug("contenu d'outil illisible, considere non vide")
                return False
            # Les outils de recherche renvoient une liste de resultats ;
            # seuls les dicts portant `error` (ou les listes vides) comptent
            # comme echec.
            if isinstance(content, dict):
                if not content.get("error"):
                    return False
            elif isinstance(content, list):
                if content:
                    return False
            elif content:
                return False
    return True


def _is_auth_error(error: Exception) -> bool:
    """Erreur d'authentification du provider (cle invalide, compte ferme)."""
    if getattr(error, "status_code", None) == 401:
        return True
    if type(error).__name__ in ("AuthenticationError", "PermissionDeniedError"):
        return True
    text = str(error)[:200].lower()
    return "401" in text and (
        "user not found" in text or "unauthorized" in text or "invalid api key" in text
    )


def _clean_failed_tool_messages(messages: list[dict], tool_calls: list) -> None:
    """Retire les messages d'erreur des outils echoues du contexte pour la synthese."""
    failed_ids = set()
    for tc in tool_calls:
        failed_ids.add(tc.id)

    original_len = len(messages)
    cleaned = []
    for msg in messages:
        if msg.get("role") == "tool" and msg.get("tool_call_id") in failed_ids:
            continue
        cleaned.append(msg)
    messages.clear()
    messages.extend(cleaned)
    removed = original_len - len(messages)
    if removed:
        logger.info("Nettoyage: %d messages d'erreur retires du contexte", removed)


def _extract_user_query(messages: list[dict]) -> str:
    """Extrait la derniere question utilisateur des messages."""
    for msg in reversed(messages):
        if msg.get("role") == "user" and not msg.get("tool_calls"):
            return msg.get("content", "")
    return ""


def _execute_fallback_tools(
    routed_tools: list[str],
    failed_tool_names: set[str],
    query: str,
    request_id: str = "",
    group: str = "",
) -> list[dict]:
    """Execute les outils restants (non essayes) quand tous les premiers ont echoue."""
    import concurrent.futures

    remaining = [t for t in routed_tools if t not in failed_tool_names and t in TOOL_FUNCTIONS]
    if not remaining and failed_tool_names and group == "payant":
        from sources import groups

        alt = groups.pick("gratuit")
        if alt and alt in TOOL_FUNCTIONS:
            logger.info("[%s] Fallback payant->gratuit (chat): %s", request_id, alt)
            remaining = [alt]
    if not remaining:
        return []

    logger.info("[%s] Fallback: essai de %d outils restants: %s", request_id, len(remaining), remaining)

    def _run_fallback(tool_name: str) -> dict:
        func = TOOL_FUNCTIONS[tool_name]
        tool_start = time.time()
        try:
            result = func(query=query, max_results=5)
            tool_duration = time.time() - tool_start
            logger.info("[%s] Fallback %s terminé en %.1fs (%d resultats)", request_id, tool_name, tool_duration, len(result))
            _tool_log("tool.call.end", tool_name, tool_start, request_id, results=len(result) if isinstance(result, (list, tuple, dict)) else None, fallback=True)
            from core.monitoring import source_stats
            source_stats.record(tool_name, True, tool_duration, origin="chat")
            return {
                "role": "tool",
                "tool_call_id": f"fallback_{tool_name}",
                "content": json.dumps(clean_tool_result(result), ensure_ascii=False, default=str),
            }
        except Exception as e:
            tool_duration = time.time() - tool_start
            logger.warning("[%s] Fallback %s échoué: %s", request_id, tool_name, e)
            _tool_log("tool.call.error", tool_name, tool_start, request_id, level=logging.WARNING, error_type=type(e).__name__, reason=str(e)[:200], fallback=True)
            from core.monitoring import source_stats
            source_stats.record(tool_name, False, tool_duration, origin="chat")
            return {
                "role": "tool",
                "tool_call_id": f"fallback_{tool_name}",
                "content": json.dumps({"error": str(e)}),
            }

    fallback_results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        from core import spans as _sp
        futures = {_sp.submit_with_ctx(executor, _run_fallback, t): t for t in remaining}
        for future in concurrent.futures.as_completed(futures):
            try:
                fallback_results.append(future.result())
            except Exception as e:
                logger.error("[%s] Erreur fallback: %s", request_id, e)

    return fallback_results


def _tool_log(event, name, started, request_id="", level=logging.INFO, **extra):
    """Evenement structure pour un appel d'outil (sans contenu des requetes)."""
    try:
        from core import spans as _sp
        _n = extra.get("results")
        _d = ("repli ; " if extra.get("fallback") else "") + (("%s resultats" % _n) if _n is not None else str(extra.get("error_type") or ""))
        _sp.add("source:" + name, "source", started, (time.time() - started) * 1000,
                ok=(event != "tool.call.error"), detail=_d.strip(" ;") or None)
    except Exception:
        logger.debug("span source indisponible", exc_info=True)
    from core.logging_setup import log_event, request_id_var
    token = None
    if request_id and request_id_var.get() is None:
        token = request_id_var.set(request_id)
    try:
        log_event(
            logger, event, level=level, msg="outil %s" % name,
            tool=name, duration_ms=round((time.time() - started) * 1000, 1), **extra,
        )
    finally:
        if token is not None:
            request_id_var.reset(token)


def _execute_single_tool(tc, request_id: str = "") -> dict:
    from core.monitoring import source_stats
    func_name = tc.function.name
    func = TOOL_FUNCTIONS.get(func_name)
    if func is None:
        tool_result = json.dumps({"error": f"Fonction inconnue: {func_name}"})
    else:
        tool_start = time.time()
        try:
            args = json.loads(tc.function.arguments)
            logger.info("[%s] Outil %s lancé", request_id, func_name)
            result = func(**args)
            tool_duration = time.time() - tool_start
            logger.info("[%s] Outil %s terminé en %.1fs", request_id, func_name, tool_duration)
            _tool_log("tool.call.end", func_name, tool_start, request_id, results=len(result) if isinstance(result, (list, tuple, dict)) else None)
            tool_result = json.dumps(clean_tool_result(result), ensure_ascii=False, default=str)
            source_stats.record(func_name, True, tool_duration, origin="chat")
        except Exception as e:
            tool_duration = time.time() - tool_start
            logger.warning("[%s] Outil %s échoué: %s", request_id, func_name, e)
            _tool_log("tool.call.error", func_name, tool_start, request_id, level=logging.WARNING, error_type=type(e).__name__, reason=str(e)[:200])
            tool_result = json.dumps({"error": str(e)})
            source_stats.record(func_name, False, tool_duration, origin="chat")

    return {
        "role": "tool",
        "tool_call_id": tc.id,
        "content": tool_result,
    }


def _extract_sources(tool_results: list[dict]) -> list[dict]:
    sources: list[dict] = []
    seen: set[str] = set()
    for message in tool_results:
        try:
            payload = json.loads(message.get("content") or "[]")
        except (json.JSONDecodeError, TypeError):
            logger.debug("resultat d'outil non JSON, ignore pour les sources")
            continue
        if not isinstance(payload, list):
            continue
        for row in payload:
            if not isinstance(row, dict):
                continue
            url = str(row.get("url") or "")
            title = str(row.get("title") or "")
            key = url or title
            if not key or key in seen:
                continue
            seen.add(key)
            sources.append({"url": url, "title": title})
            if len(sources) >= 10:
                return sources
    return sources


def _execute_tools_parallel(tool_calls: list, request_id: str = "") -> list[dict]:
    """Execute les tool calls en parallele."""
    import concurrent.futures

    tool_names = [tc.function.name for tc in tool_calls]
    logger.info("[%s] Exécution %d outils: %s", request_id, len(tool_calls), tool_names)

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        from core import spans as _sp
        futures = {_sp.submit_with_ctx(executor, _execute_single_tool, tc, request_id): tc for tc in tool_calls}
        for future in concurrent.futures.as_completed(futures):
            try:
                results.append(future.result())
            except Exception as e:
                logger.error("[%s] Erreur execution outil: %s", request_id, e)
    _LAST_SOURCES.set(_extract_sources(results))
    return results


# ============================================================================
# MODEL CALL — un seul appel LLM
# ============================================================================

def _try_model_sync(model_info: dict, messages: list[dict], routed_tools: list[str], request_id: str = "", group: str = "") -> str | None:
    """Essaie un modele synchrone avec tool-calling. Retourne la reponse ou None."""
    model = model_info["model"]
    timeout = model_info["timeout"]
    provider = model_info.get("provider")  # None = provider global
    blocked = provider_block_remaining(provider)
    if blocked > 0:
        logger.debug(
            "[%s] provider %s saute: auth en echec (%.0fs restants)",
            request_id, provider_name(provider), blocked,
        )
        return None
    tools = _filter_tools(routed_tools)

    llm_started = time.perf_counter()
    try:
        client = _get_client(model, timeout=timeout, provider=provider)

        budget = completion_budget(_get_max_tokens_tool(), model)
        for attempt in range(2):
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=tools if tools else None,
                max_tokens=budget,
                **reasoning_kwargs(model),
            )
            _llm_log("llm.call.end", "tools", model, provider, llm_started, response)

            message = response.choices[0].message
            if message.tool_calls or (message.content or "").strip():
                break
            # Contenu vide : le budget est parti en raisonnement (finish=length)
            # ou le modele a rendu une reponse vide. Un essai avec plus de marge.
            if attempt == 0 and budget < _MAX_COMPLETION_BUDGET:
                budget = min(budget * 2, _MAX_COMPLETION_BUDGET)
                logger.warning("[%s] Reponse vide de %s: nouvel essai (max_tokens=%d)", request_id, model, budget)
                continue
            logger.warning("[%s] Reponse vide de %s: modele ecarte", request_id, model)
            return None

        # Si pas de tool calls, retourner directement
        if not message.tool_calls:
            content = message.content or ""
            # Verifier si c'est un DSML
            if "DSML" in content:
                dsml_calls = _parse_dsml_tool_calls(content)
                if dsml_calls:
                    # Executer les tool calls DSML (dedoublonnes)
                    messages.append({"role": "assistant", "content": content})
                    dsml_tc = [type("TC", (), {"id": tc["id"], "type": "function",
                     "function": type("F", (), {"name": tc["function"]["name"],
                     "arguments": tc["function"]["arguments"]})()})() for tc in dsml_calls]
                    dsml_tc = _deduplicate_tool_calls(dsml_tc)
                    tool_results = _execute_tools_parallel(dsml_tc, request_id)
                    messages.extend(tool_results)
                    return _synthesize(client, model, messages, timeout)
            # Verifier JSON brut
            json_calls = _parse_json_tool_calls(content, set(TOOLS_REGISTRY.keys()))
            if json_calls:
                messages.append({"role": "assistant", "content": content})
                json_tc = [type("TC", (), {"id": tc["id"], "type": "function",
                 "function": type("F", (), {"name": tc["function"]["name"],
                 "arguments": tc["function"]["arguments"]})()})() for tc in json_calls]
                json_tc = _deduplicate_tool_calls(json_tc)
                tool_results = _execute_tools_parallel(json_tc, request_id)
                messages.extend(tool_results)
                return _synthesize(client, model, messages, timeout)
            return content

        # Executer les tool calls (dedoublonne)
        messages.append(_build_tool_call_message(message))
        tool_calls = _deduplicate_tool_calls(message.tool_calls)
        logger.info("[%s] Tool calls: %d → %d après dédoublonnage", request_id, len(message.tool_calls), len(tool_calls))
        tool_results = _execute_tools_parallel(tool_calls, request_id)
        messages.extend(tool_results)

        # Fallback : si TOUS les outils ont echoue, essayer les outils restants
        if _all_tools_failed(tool_results):
            failed_names = {tc.function.name for tc in tool_calls}
            user_msg = _extract_user_query(messages)
            fallback_results = _execute_fallback_tools(routed_tools, failed_names, user_msg, request_id, group)
            if fallback_results:
                _clean_failed_tool_messages(messages, tool_calls)
                messages.extend(fallback_results)
                logger.info("[%s] Fallback: %d resultats recuperes", request_id, len(fallback_results))

        # Synthese finale
        return _synthesize(client, model, messages, timeout)

    except Exception as e:
        if _is_auth_error(e):
            block_provider(provider, str(e))
        logger.warning("[%s] Modèle %s échoué (%.1fs): %s", request_id, model, timeout, e)
        _llm_log("llm.call.error", "tools", model, provider, llm_started, error=True)
        return None


def _synthesize(client, model: str, messages: list[dict], timeout: float) -> str | None:
    """Synthetise les resultats d'outils en une reponse finale."""
    llm_started = time.perf_counter()
    try:
        messages.append({"role": "user", "content": _get_synthesis_prompt()})
        final_response = client.chat.completions.create(
            model=model,
            messages=messages,
            max_tokens=completion_budget(_get_max_tokens_synthesis(), model),
            **reasoning_kwargs(model),
        )
        _llm_log("llm.call.end", "synthesis", model, None, llm_started, final_response)
        final_content = (final_response.choices[0].message.content or "").strip()
        if not final_content:
            logger.warning("Synthese vide pour %s: modele ecarte", model)
            return None
        if "DSML" in final_content and "invoke" in final_content:
            return None
        return final_content
    except Exception as e:
        logger.warning("Synthese echoue: %s", e)
        _llm_log("llm.call.error", "synthesis", model, None, llm_started, error=True)
        return None


def _llm_log(event: str, kind: str, model: str, provider, started: float,
             response=None, error: bool = False) -> None:
    """Trace un appel LLM sans jamais journaliser le contenu des messages."""
    fields = {
        "kind": kind,
        "model": model,
        "provider": provider or "default",
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    if response is not None:
        usage = getattr(response, "usage", None)
        if usage is not None:
            fields["prompt_tokens"] = getattr(usage, "prompt_tokens", None)
            fields["completion_tokens"] = getattr(usage, "completion_tokens", None)
            from core import model_catalog as _mc
            _cost = _mc.estimate_cost(model, fields.get("prompt_tokens"), fields.get("completion_tokens"))
            if _cost:
                fields["cost_usd"] = _cost
    if not event.endswith(".start"):
        try:
            import sys as _sys
            from core import api_calls as _ac
            _e = dict(fields)
            if error:
                _x = _sys.exc_info()[1]
                _e["error"] = type(_x).__name__ if _x else "error"
            _ac.add_llm(_e)
            from core import spans as _sp
            _k = "synthese" if kind == "synthesis" else "llm"
            _sp.add(_k + ":" + str(model), _k, time.time() - fields["duration_ms"] / 1000.0,
                    fields["duration_ms"], ok=not error, detail=str(provider or "") or None)
        except Exception:
            logger.debug("metriques LLM indisponibles", exc_info=True)
    log_event(
        logger, event,
        level=logging.ERROR if error else logging.INFO,
        msg="appel LLM",
        exc_info=True if error else None,
        **fields,
    )


# ============================================================================
# AGENT SYNCHRONE — fast path
# ============================================================================

_ALL_MODELS_FAILED = (
    "Tous les modeles ont echoue. Reessayez plus tard."
)

_EMPTY_RESPONSE = ""



def _thread_message_limit(client_id: str) -> int | None:
    """Nombre maximal de messages d'historique selon le plan du client."""
    if not client_id:
        return None
    try:
        import clients as _clients
        from core import plans as _plans

        return _plans.for_client(_clients.get_client(client_id)).thread_messages
    except Exception:
        logger.debug("limite de messages thread indisponible", exc_info=True)
        return None


def run_agent(user_message: str, request_id: str = "", client_id: str = "", max_tools: int = 1) -> str:
    """Version synchrone — selection aleatoire + fallback rapide."""
    route = route_multi(user_message, max_tools=max_tools) if max_tools > 1 else route_query(user_message)
    routed_tools = route["tools"]

    # Cache check
    cached = _get_cached(user_message, routed_tools, client_id)
    if cached:
        logger.info("[%s] Réponse depuis le cache", request_id)
        return cached

    logger.info(
        "[%s] Route: score=%d, niveau=%d, outils=%s",
        request_id, route["complexity_score"], route["level"], routed_tools,
    )

    messages: list[dict] = [
        {"role": "system", "content": _get_system_prompt(routed_tools)},
        {"role": "user", "content": user_message},
    ]

    # Selection des modeles selon le tier de complexite
    tier = route["level"]  # 1=simple, 2=moyen, 3=complexe
    speed_config = _get_search_speed_config()
    models = _pick_random_models(count=speed_config["model_count"], tier=tier)
    logger.info("[%s] Tier %d sélectionné, %d modèles à essayer (vitesse: %s)", request_id, tier, len(models), _get_setting("ai", "search_speed", "normal"))

    for model_info in models:
        adjusted_timeout = model_info["timeout"] * speed_config["timeout_multiplier"]
        adjusted_info = {**model_info, "timeout": adjusted_timeout}
        logger.info("[%s] Essai: %s (timeout: %.0fs, tier: %s)", request_id, adjusted_info["model"], adjusted_timeout, adjusted_info["tier"])
        result = _try_model_sync(adjusted_info, list(messages), routed_tools, request_id, route["group"])
        if result is not None:
            logger.info("[%s] Modèle gagnant: %s (tier %s)", request_id, model_info["model"], model_info["tier"])
            _set_cached(user_message, routed_tools, result, client_id)
            return result

    logger.warning("[%s] Tous les modèles ont échoué", request_id)
    return _ALL_MODELS_FAILED


# ============================================================================
# AGENT ASYNC — version async pour FastAPI
# ============================================================================

async def _try_model_async(model_info: dict, messages: list[dict], routed_tools: list[str], request_id: str = "", client=None, group: str = "") -> str | None:
    """Essaie un modele asynchrone avec tool-calling."""
    model = model_info["model"]
    timeout = model_info["timeout"]
    provider = model_info.get("provider")  # None = provider global
    blocked = provider_block_remaining(provider)
    if blocked > 0:
        logger.debug(
            "[%s] provider %s saute: auth en echec (%.0fs restants)",
            request_id, provider_name(provider), blocked,
        )
        return None
    tools = _filter_tools(routed_tools)

    llm_started = time.perf_counter()
    try:
        if client is None:
            client = _get_async_client(model, timeout=timeout, provider=provider)

        budget = completion_budget(_get_max_tokens_tool(), model)
        for attempt in range(2):
            response = await client.chat.completions.create(
                model=model,
                messages=messages,
                tools=tools if tools else None,
                max_tokens=budget,
                **reasoning_kwargs(model),
            )
            _llm_log("llm.call.end", "tools", model, provider, llm_started, response)

            message = response.choices[0].message
            if message.tool_calls or (message.content or "").strip():
                break
            # Contenu vide : budget consomme par le raisonnement. Un essai de plus.
            if attempt == 0 and budget < _MAX_COMPLETION_BUDGET:
                budget = min(budget * 2, _MAX_COMPLETION_BUDGET)
                logger.warning("[%s] Reponse vide de %s: nouvel essai (max_tokens=%d)", request_id, model, budget)
                continue
            logger.warning("[%s] Reponse vide de %s: modele ecarte", request_id, model)
            return None

        if not message.tool_calls:
            content = message.content or ""
            # Verifier DSML
            if "DSML" in content:
                dsml_calls = _parse_dsml_tool_calls(content)
                if dsml_calls:
                    messages.append({"role": "assistant", "content": content})
                    tool_results = _execute_tools_parallel(
                        [type("TC", (), {"id": tc["id"], "type": "function",
                         "function": type("F", (), {"name": tc["function"]["name"],
                         "arguments": tc["function"]["arguments"]})()})() for tc in dsml_calls],
                        request_id,
                    )
                    messages.extend(tool_results)
                    return await _synthesize_async(client, model, messages, timeout)
            # Verifier JSON brut
            json_calls = _parse_json_tool_calls(content, set(TOOLS_REGISTRY.keys()))
            if json_calls:
                messages.append({"role": "assistant", "content": content})
                tool_results = _execute_tools_parallel(
                    [type("TC", (), {"id": tc["id"], "type": "function",
                     "function": type("F", (), {"name": tc["function"]["name"],
                     "arguments": tc["function"]["arguments"]})()})() for tc in json_calls],
                    request_id,
                )
                messages.extend(tool_results)
                return await _synthesize_async(client, model, messages, timeout)
            return content

        # Executer les tool calls (dedoublonne)
        messages.append(_build_tool_call_message(message))
        tool_calls = _deduplicate_tool_calls(message.tool_calls)
        logger.info("[%s] Tool calls: %d → %d après dédoublonnage", request_id, len(message.tool_calls), len(tool_calls))
        tool_results = _execute_tools_parallel(tool_calls, request_id)
        messages.extend(tool_results)

        # Fallback : si TOUS les outils ont echoue, essayer les outils restants
        if _all_tools_failed(tool_results):
            failed_names = {tc.function.name for tc in tool_calls}
            user_msg = _extract_user_query(messages)
            fallback_results = _execute_fallback_tools(routed_tools, failed_names, user_msg, request_id, group)
            if fallback_results:
                # Retirer les messages d'erreur des outils echoues avant d'ajouter les fallback
                _clean_failed_tool_messages(messages, tool_calls)
                messages.extend(fallback_results)
                logger.info("[%s] Fallback: %d resultats recuperes", request_id, len(fallback_results))

        return await _synthesize_async(client, model, messages, timeout)

    except Exception as e:
        if _is_auth_error(e):
            block_provider(provider, str(e))
        logger.warning("[%s] Modèle %s échoué async (%.1fs): %s", request_id, model, timeout, e, exc_info=True)
        _llm_log("llm.call.error", "tools", model, provider, llm_started, error=True)
        return None


async def _synthesize_async(client, model: str, messages: list[dict], timeout: float) -> str | None:
    """Synthese asynchrone."""
    llm_started = time.perf_counter()
    try:
        messages.append({"role": "user", "content": _get_synthesis_prompt()})
        final_response = await client.chat.completions.create(
            model=model,
            messages=messages,
            max_tokens=completion_budget(_get_max_tokens_synthesis(), model),
            **reasoning_kwargs(model),
        )
        _llm_log("llm.call.end", "synthesis", model, None, llm_started, final_response)
        final_content = (final_response.choices[0].message.content or "").strip()
        if not final_content:
            logger.warning("Synthese async vide pour %s: modele ecarte", model)
            return None
        if "DSML" in final_content and "invoke" in final_content:
            return None
        return final_content
    except Exception as e:
        logger.warning("Synthese async echoue: %s", e, exc_info=True)
        _llm_log("llm.call.error", "synthesis", model, None, llm_started, error=True)
        return None


async def run_agent_async(user_message: str, thread_id: str = None, request_id: str = "", model_override: str | None = None, session: str | None = None, client_id: str = "", max_tools: int = 1, skill_prompt: str | None = None) -> dict:
    """Version async — fast path (1 appel LLM) + fallback agent complet (2 appels)."""
    _rt0 = time.time()
    route = route_multi(user_message, max_tools=max_tools) if max_tools > 1 else route_query(user_message)
    from core import spans as _sp
    _sp.add("routage", "route", _rt0, (time.time() - _rt0) * 1000,
            detail="niveau %s ; %s" % (route.get("level"), ",".join(route.get("tools") or [])[:120]))
    routed_tools = route["tools"]

    # Cache check
    cached = _get_cached(user_message, routed_tools, client_id)
    if cached:
        logger.info("[%s] Réponse depuis le cache", request_id)
        return {"response": cached, "metadata": {"cached": True}}

    logger.info(
        "[%s] Route async: score=%d, niveau=%d, outils=%s",
        request_id, route["complexity_score"], route["level"], routed_tools,
    )

    # Construire le contexte avec thread
    thread_context = ""
    if thread_id:
        try:
            _summary, _history = get_thread_context_tokens(
                thread_id, max_tokens=16000,
                max_messages=_thread_message_limit(client_id),
            )
            thread_context = "\n".join(f"{m['role']}: {m['content']}" for m in _history)
        except Exception as exc:
            logger.warning("contexte thread indisponible: %s", exc)

    messages: list[dict] = [
        {"role": "system", "content": _get_system_prompt(routed_tools)},
    ]
    if thread_context:
        messages.append({"role": "user", "content": f"Contexte de la conversation precedente:\n{thread_context}"})
    messages.append({"role": "user", "content": user_message})
    if skill_prompt:
        messages[0]["content"] += "\n\n## SKILL DEMANDE\n" + skill_prompt

    # Selection des modeles selon le tier de complexite
    tier = route["level"]  # 1=simple, 2=moyen, 3=complexe
    speed_config = _get_search_speed_config()
    forced_client = None
    if model_override:
        from core import model_catalog

        meta = model_catalog.resolve(model_override)
        try:
            forced_client = _forced_client_for(meta, session)
            models = [{"model": meta["id"], "timeout": 30.0, "tier": tier,
                       "provider": meta.get("provider")}]
        except Exception as exc:
            logger.warning(
                "[%s] modele %s indisponible (%s), repli sur le pool",
                request_id, meta.get("id"), exc,
            )
            forced_client = None
            models = _pick_random_models(count=speed_config["model_count"], tier=tier)
    else:
        models = _pick_random_models(count=speed_config["model_count"], tier=tier)
    logger.info("[%s] Tier %d sélectionné, %d modèles à essayer (vitesse: %s)", request_id, tier, len(models), _get_setting("ai", "search_speed", "normal"))

    for model_info in models:
        adjusted_timeout = model_info["timeout"] * speed_config["timeout_multiplier"]
        adjusted_info = {**model_info, "timeout": adjusted_timeout}
        logger.info("[%s] Essai async: %s (timeout: %.0fs, tier: %s)", request_id, adjusted_info["model"], adjusted_timeout, adjusted_info["tier"])
        result = await _try_model_async(adjusted_info, list(messages), routed_tools, request_id, client=forced_client, group=route["group"])
        if result is not None:
            logger.info("[%s] Modèle gagnant: %s (tier %s)", request_id, model_info["model"], model_info["tier"])
            _set_cached(user_message, routed_tools, result, client_id)
            return {
                "response": result,
                "metadata": {
                    "model": model_info["model"],
                    "cached": False,
                    "sources": _LAST_SOURCES.get() or [],
                    "route": {
                        "level": route["level"],
                        "intents": route.get("intents", []),
                        "domains": route.get("domains", []),
                    },
                },
            }

    logger.warning("[%s] Tous les modèles ont échoué (async)", request_id)
    return {"response": _ALL_MODELS_FAILED, "metadata": {"error": "all_models_failed"}}


# ============================================================================
# STREAMING — reponse token par token (SSE)
# ============================================================================

def _delta_tool_calls(acc: dict[int, dict], deltas) -> None:
    """Accumule les tool calls diffuses en flux (index -> nom/arguments)."""
    for tc in deltas or []:
        idx = getattr(tc, "index", 0) or 0
        slot = acc.setdefault(idx, {"id": "", "type": "function", "name": "", "arguments": ""})
        if getattr(tc, "id", None):
            slot["id"] = tc.id
        fn = getattr(tc, "function", None)
        if fn is not None:
            if getattr(fn, "name", None):
                slot["name"] = fn.name
            if getattr(fn, "arguments", None):
                slot["arguments"] += fn.arguments


def _materialize_tool_calls(acc: dict[int, dict]) -> list:
    calls = []
    for idx in sorted(acc):
        slot = acc[idx]
        if not slot.get("name"):
            continue
        calls.append(type("TC", (), {
            "id": slot.get("id") or f"call_{idx}",
            "type": "function",
            "function": type("F", (), {
                "name": slot["name"],
                "arguments": slot.get("arguments") or "{}",
            })(),
        })())
    return calls


async def _stream_synthesis(client, model: str, messages: list[dict], timeout: float):
    """Diffuse la synthese finale en flux et retourne le texte complet."""
    messages.append({"role": "user", "content": _get_synthesis_prompt()})
    stream = await client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=completion_budget(_get_max_tokens_synthesis(), model),
        stream=True,
        **reasoning_kwargs(model),
    )
    async for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        text = getattr(delta, "content", None)
        if text:
            yield text


async def run_agent_stream(user_message: str, thread_id: str | None = None, request_id: str = "", model_override: str | None = None, session: str | None = None, client_id: str = "", max_tools: int = 1, skill_prompt: str | None = None):
    """Genere la reponse en flux : events `meta`, `delta`, `done`, `error`."""
    _rt0 = time.time()
    route = route_multi(user_message, max_tools=max_tools) if max_tools > 1 else route_query(user_message)
    from core import spans as _sp
    _sp.add("routage", "route", _rt0, (time.time() - _rt0) * 1000,
            detail="niveau %s ; %s" % (route.get("level"), ",".join(route.get("tools") or [])[:120]))
    routed_tools = route["tools"]

    thread_context = ""
    if thread_id:
        try:
            _summary, _history = await asyncio.to_thread(
                get_thread_context_tokens, thread_id, 16000, "",
                _thread_message_limit(client_id),
            )
            thread_context = "\n".join(f"{m['role']}: {m['content']}" for m in _history)
        except Exception as exc:
            logger.warning("[%s] contexte thread indisponible: %s", request_id, exc)

    messages: list[dict] = [{"role": "system", "content": _get_system_prompt(routed_tools)}]
    if thread_context:
        messages.append({"role": "user", "content": f"Contexte de la conversation precedente:\n{thread_context}"})
    messages.append({"role": "user", "content": user_message})
    if skill_prompt:
        messages[0]["content"] += "\n\n## SKILL DEMANDE\n" + skill_prompt

    tier = route["level"]
    speed_config = _get_search_speed_config()
    forced_client = None
    if model_override:
        from core import model_catalog

        meta = model_catalog.resolve(model_override)
        try:
            forced_client = _forced_client_for(meta, session)
            models = [{"model": meta["id"], "timeout": 30.0,
                       "provider": meta.get("provider")}]
        except Exception as exc:
            logger.warning(
                "[%s] modele %s indisponible (%s), repli sur le pool",
                request_id, meta.get("id"), exc,
            )
            forced_client = None
            models = _pick_random_models(count=speed_config["model_count"], tier=tier)
    else:
        models = _pick_random_models(count=speed_config["model_count"], tier=tier)

    for model_info in models:
        model = model_info["model"]
        timeout = model_info["timeout"] * speed_config["timeout_multiplier"]
        provider = model_info.get("provider")
        try:
            client = forced_client or _get_async_client(model, timeout=timeout, provider=provider)
            tools = _filter_tools(routed_tools)
            yield {"type": "meta", "model": model, "level": tier, "tools": routed_tools}

            budget = completion_budget(_get_max_tokens_tool(), model)
            for attempt in range(2):
                stream = await client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=tools if tools else None,
                    max_tokens=budget,
                    stream=True,
                    **reasoning_kwargs(model),
                )
                content_parts: list[str] = []
                tool_acc: dict[int, dict] = {}
                async for chunk in stream:
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta
                    text = getattr(delta, "content", None)
                    if text:
                        content_parts.append(text)
                        yield {"type": "delta", "text": text}
                    if getattr(delta, "tool_calls", None):
                        _delta_tool_calls(tool_acc, delta.tool_calls)

                calls = _materialize_tool_calls(tool_acc)
                if calls or content_parts:
                    break
                # Rien n'a ete emis : budget consomme par le raisonnement.
                if attempt == 0 and budget < _MAX_COMPLETION_BUDGET:
                    budget = min(budget * 2, _MAX_COMPLETION_BUDGET)
                    logger.warning("[%s] flux vide pour %s: nouvel essai (max_tokens=%d)", request_id, model, budget)
                    continue
                break

            if calls:
                messages.append(_build_tool_call_message(type("M", (), {
                    "role": "assistant",
                    "content": "".join(content_parts) or None,
                    "tool_calls": calls,
                })()))
                tool_results = await asyncio.to_thread(
                    _execute_tools_parallel, _deduplicate_tool_calls(calls), request_id
                )
                messages.extend(tool_results)
                full = ""
                async for piece in _stream_synthesis(client, model, messages, timeout):
                    full += piece
                    yield {"type": "delta", "text": piece}
                if full.strip():
                    _set_cached(user_message, routed_tools, full, client_id)
                    yield {"type": "done", "response": full, "metadata": {"model": model, "cached": False}}
                    return
                logger.warning("[%s] synthese vide pour %s", request_id, model)

            content = "".join(content_parts)
            if content:
                _set_cached(user_message, routed_tools, content, client_id)
                yield {"type": "done", "response": content, "metadata": {"model": model, "cached": False}}
                return
            logger.warning("[%s] flux vide pour %s", request_id, model)
        except Exception as exc:
            logger.warning("[%s] streaming %s echoue: %s", request_id, model, exc)
            _llm_log("llm.call.error", "stream", model, provider, time.perf_counter(), error=True)

    yield {"type": "done", "response": _ALL_MODELS_FAILED, "metadata": {"error": "all_models_failed"}}
