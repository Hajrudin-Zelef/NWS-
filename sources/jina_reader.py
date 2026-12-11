"""Jina Reader — lecture d'une page en markdown (r.jina.ai). Pas un moteur."""

import re

import requests

from core.secrets import get_secret
from core.ssrf import validate_url_for_fetch

_URL = "https://r.jina.ai/"


def jina_read(url: str, max_chars: int = 3000) -> dict:
    key = get_secret("JINA_API_KEY")
    if not key:
        raise RuntimeError("JINA_API_KEY non definie.")
    if not validate_url_for_fetch(url)["safe"]:
        raise ValueError("URL refusee (SSRF)")
    resp = requests.get(_URL + url, timeout=15,
                        headers={"Authorization": f"Bearer {key}", "Accept": "text/plain"})
    resp.raise_for_status()
    text = resp.text
    title = ""
    m = re.search(r"^Title:\s*(.+)$", text, re.M)
    if m:
        title = m.group(1).strip()
    return {"url": url, "title": title, "content": text[:max_chars]}
