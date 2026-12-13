"""
Events system — dispatch webhook asynchrone.
Envoie des POST JSON a l'URL configuree dans settings.json (section developer).
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import aiohttp

from core.settings import _get_setting
from core.ssrf import PinnedResolver, validate_url_for_fetch

logger = logging.getLogger("websearch-agent")

_WEBHOOK_TIMEOUT = 5.0
_MAX_REDIRECTS = 3


def _is_webhook_enabled() -> bool:
    return bool(_get_setting("developer", "webhooks_enabled", False))


def _get_webhook_url() -> str:
    return _get_setting("developer", "webhook_url", "")


DEFAULT_EVENTS = ("chat.completed", "search.completed", "alert.*")


def _webhook_events() -> list[str]:
    raw = _get_setting("developer", "webhook_events", None)
    if raw is None or not isinstance(raw, list):
        return list(DEFAULT_EVENTS)
    return [str(item).strip() for item in raw if str(item).strip()]


def _event_allowed(event_type: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if pattern in ("*", event_type):
            return True
        if pattern.endswith(".*") and event_type.startswith(pattern[:-1]):
            return True
    return False


def _webhook_retries() -> int:
    raw = _get_setting("developer", "webhook_retries", None)
    try:
        value = int(raw) if raw is not None else 2
    except (TypeError, ValueError):  # silent-ok: valeur invalide -> defaut
        value = 2
    return max(0, min(value, 5))


def _max_attempts() -> int:
    return 1 + _webhook_retries()


def _log_delivery(event_type: str, url: str, attempt: int, status: int, ok: bool, error: str = "") -> None:
    path = Path(__file__).resolve().parent.parent / "data" / "webhook_deliveries.jsonl"
    entry = {
        "ts": time.time(),
        "event": event_type,
        "url": url,
        "attempt": attempt,
        "status": status,
        "ok": ok,
        "error": (error or "")[:200],
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        logger.debug("journal webhook indisponible", exc_info=True)


async def _post_webhook(url: str, body: str, headers: dict[str, str], resolved_ips: list[str]) -> tuple[int, str]:
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    resolver = PinnedResolver({hostname: resolved_ips})
    timeout = aiohttp.ClientTimeout(total=_WEBHOOK_TIMEOUT)
    connector = aiohttp.TCPConnector(
        limit=1,
        resolver=resolver,
        enable_cleanup_closed=True,
    )
    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
        async with session.post(
            url,
            data=body,
            headers=headers,
            allow_redirects=False,
            ssl=(parsed.scheme == "https"),
        ) as resp:
            return resp.status, resp.headers.get("Location", "")


async def fire_webhook(event_type: str, data: dict[str, Any]) -> None:
    """Envoie un evenement webhook signe, avec retries bornes."""
    if not _is_webhook_enabled():
        return

    url = _get_webhook_url()
    if not url:
        return

    if event_type != "webhook.test" and not _event_allowed(event_type, _webhook_events()):
        logger.debug("Webhook %s ignore par le filtre d'evenements", event_type)
        return

    max_attempts = _max_attempts()
    validation = await asyncio.to_thread(validate_url_for_fetch, url)
    if not validation["safe"]:
        logger.warning(
            "Webhook %s blocked (SSRF): %s — %s",
            event_type, url, validation.get("reason", "unsafe URL"),
        )
        return

    payload = {
        "event": event_type,
        "timestamp": time.time(),
        "data": data,
    }
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    timestamp = str(int(payload["timestamp"]))
    headers = {
        "Content-Type": "application/json",
        "X-NWS-Event": event_type,
        "X-NWS-Timestamp": timestamp,
    }
    secret = os.getenv("WEBHOOK_SECRET", "") or str(
        _get_setting("developer", "webhook_secret", "") or ""
    )
    if secret:
        signature = hmac.new(
            secret.encode("utf-8"),
            f"{timestamp}.{body}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        headers["X-NWS-Signature"] = f"sha256={signature}"

    for attempt in range(max_attempts):
        current_url = url
        resolved_ips = validation["resolved_ips"]
        retry = False
        try:
            for _ in range(_MAX_REDIRECTS + 1):
                status, location = await _post_webhook(current_url, body, headers, resolved_ips)
                _log_delivery(event_type, current_url, attempt + 1, status, 200 <= status < 400)
                if status in (301, 302, 303, 307, 308):
                    if not location:
                        return
                    redirect_validation = await asyncio.to_thread(validate_url_for_fetch, location)
                    if not redirect_validation["safe"]:
                        logger.warning(
                            "Webhook %s blocked redirect: %s -> %s — %s",
                            event_type, current_url, location,
                            redirect_validation.get("reason", "unsafe URL"),
                        )
                        return
                    current_url = location
                    resolved_ips = redirect_validation["resolved_ips"]
                    continue
                if status >= 500 and attempt < max_attempts - 1:
                    retry = True
                    break
                if status >= 400:
                    logger.warning(
                        "Webhook %s -> %s returned %d",
                        event_type, current_url, status,
                    )
                return
            if retry:
                await asyncio.sleep(0.5 * (2 ** attempt))
                continue
            return
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            _log_delivery(event_type, current_url, attempt + 1, 0, False, str(exc))
            if attempt < max_attempts - 1:
                await asyncio.sleep(0.5 * (2 ** attempt))
                continue
            logger.warning("Webhook %s -> %s failed: %s", event_type, url, exc)
            return
        except Exception as exc:
            _log_delivery(event_type, current_url, attempt + 1, 0, False, str(exc))
            logger.warning("Webhook %s -> %s failed: %s", event_type, url, exc)
            return


async def send_test_webhook(url: str, secret: str = "") -> dict:
    """Envoie un evenement de test unique et retourne le statut."""
    validation = await asyncio.to_thread(validate_url_for_fetch, url)
    if not validation["safe"]:
        return {"ok": False, "message": f"URL refusee (SSRF): {validation.get('reason', 'non sure')}"}
    payload = {"event": "webhook.test", "timestamp": time.time(), "data": {"message": "Test NWS"}}
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    timestamp = str(int(payload["timestamp"]))
    headers = {
        "Content-Type": "application/json",
        "X-NWS-Event": "webhook.test",
        "X-NWS-Timestamp": timestamp,
    }
    if secret:
        signature = hmac.new(
            secret.encode("utf-8"), f"{timestamp}.{body}".encode("utf-8"), hashlib.sha256
        ).hexdigest()
        headers["X-NWS-Signature"] = f"sha256={signature}"
    try:
        status, _location = await _post_webhook(url, body, headers, validation["resolved_ips"])
    except Exception as exc:
        logger.warning("webhook test -> %s failed: %s", url, exc)
        _log_delivery("webhook.test", url, 1, 0, False, str(exc))
        return {"ok": False, "message": str(exc)}
    _log_delivery("webhook.test", url, 1, status, 200 <= status < 400)
    return {"ok": 200 <= status < 400, "status": status, "message": f"HTTP {status}"}
