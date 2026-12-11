"""
Pipeline de recuperation web reutilisable (search + deepsearch).

Meme logique que /search : routage, selection par plan/sante/budget, appels
paralleles avec delai borne, validation, filtre domaines et fusion RRF.
"""

from __future__ import annotations

import concurrent.futures
import logging
import time

from core.circuit_breaker import circuit_breaker
from core.source_telemetry import record_call
from sources import budget, get_source
from sources._base import classify_error, validate_results
from sources.merge import rrf_merge
from sources.clean import clean_results
from sources.router import route_multi, route_query

logger = logging.getLogger("websearch-agent.pipeline")

MAX_WORKERS = 6
PER_SOURCE_TIMEOUT = 10
GLOBAL_TIMEOUT = 12


def retrieve_web(
    query: str,
    max_results: int = 8,
    time_range: str | None = None,
    include_domains: list[str] | None = None,
    exclude_domains: list[str] | None = None,
    max_sources: int | None = None,
    origin: str = "deepsearch",
    multi: bool = False,
) -> dict:
    routing = route_multi(query) if multi else route_query(query)
    tools = routing["tools"]
    if max_sources:
        tools = tools[:max_sources]

    by_source: dict[str, list[dict]] = {}

    def _run(tool_name: str) -> list[dict]:
        if not circuit_breaker.allow_request(tool_name):
            logger.info("circuit ouvert, %s ignoree", tool_name)
            return []
        if not budget.try_consume(tool_name):
            logger.warning("budget epuise, %s ignoree", tool_name)
            return []
        started = time.time()
        try:
            func = get_source(tool_name[:-7] if tool_name.endswith("_search") else tool_name)
            kwargs: dict = {"query": query, "max_results": min(max_results, 5)}
            if time_range:
                kwargs["time_range"] = time_range
            if tool_name == "tavily_search":
                if include_domains:
                    kwargs["include_domains"] = include_domains
                if exclude_domains:
                    kwargs["exclude_domains"] = exclude_domains
            rows = validate_results(func(**kwargs))
            record_call(tool_name, rows, time.time() - started, origin=origin)
            return rows
        except Exception as exc:
            record_call(tool_name, [], time.time() - started, origin=origin, error=True, exc=exc)
            logger.warning("%s: %s", tool_name, classify_error(exc))
            return []

    def _execute(tool_list: list[str]) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS)
        futures = {executor.submit(_run, tool): tool for tool in tool_list}
        try:
            for future in concurrent.futures.as_completed(futures, timeout=GLOBAL_TIMEOUT):
                try:
                    rows = future.result(timeout=PER_SOURCE_TIMEOUT)
                except concurrent.futures.TimeoutError:
                    logger.warning("source en timeout, ignoree")
                    continue
                except Exception as exc:
                    logger.warning("source en erreur: %s", exc)
                    continue
                if rows:
                    out[futures[future]] = rows
        except TimeoutError:
            logger.warning("delai global de recuperation atteint, resultats partiels")
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        return out

    by_source = _execute(tools)
    if not by_source and routing.get("group") == "payant":
        from sources import groups

        fallback = groups.pick("gratuit")
        if fallback and fallback not in tools:
            logger.info("Pipeline fallback payant->gratuit: %s", fallback)
            tools = [fallback]
            by_source = _execute(tools)

    from core.tools import _filter_by_domains

    filtered = {
        name: _filter_by_domains(rows, include_domains, exclude_domains)
        for name, rows in by_source.items()
    }
    merged = rrf_merge(filtered, limit=max(max_results * 3, 10))
    merged = clean_results(merged)
    return {
        "level": routing["level"],
        "intents": routing.get("intents", []),
        "tools": tools,
        "by_source": filtered,
        "results": merged,
    }
