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

    validation = validate_url_for_fetch(url)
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

    for attempt in range(3):
        current_url = url
        resolved_ips = validation["resolved_ips"]
        retry = False
        try:
            for _ in range(_MAX_REDIRECTS + 1):
                status, location = await _post_webhook(current_url, body, headers, resolved_ips)
                if status in (301, 302, 303, 307, 308):
                    if not location:
                        return
                    redirect_validation = validate_url_for_fetch(location)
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
                if status >= 500 and attempt < 2:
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
            if attempt < 2:
                await asyncio.sleep(0.5 * (2 ** attempt))
                continue
            logger.warning("Webhook %s -> %s failed: %s", event_type, url, exc)
            return
        except Exception as exc:
            logger.warning("Webhook %s -> %s failed: %s", event_type, url, exc)
            return
