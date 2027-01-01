"""HTTP opening helpers with proxy handling that keeps loopback direct.

Callers that may target a local service (Ollama, llama.cpp, OpenAI-compatible
servers, LibreTranslate, Lingva, AnkiConnect, CDP) use :func:`urlopen`.
External hosts keep urllib's normal environment proxy handling; loopback
addresses bypass any configured proxy so local prompts and API keys never
travel to a proxy and local services keep working when ``HTTP_PROXY`` is set
without a matching ``NO_PROXY``.
"""
from __future__ import annotations

import ipaddress
import urllib.parse
import urllib.request


def is_loopback_host(host: str | None) -> bool:
    """True for localhost names and loopback IP literals."""
    h = (host or "").strip().strip("[]").rstrip(".").lower()
    if not h:
        return False
    if h == "localhost" or h.endswith(".localhost"):
        return True
    try:
        addr = ipaddress.ip_address(h)
    except ValueError:
        return False
    if addr.is_loopback:
        return True
    mapped = getattr(addr, "ipv4_mapped", None)
    return bool(mapped is not None and mapped.is_loopback)


def is_loopback_url(url: str) -> bool:
    try:
        host = urllib.parse.urlsplit(str(url)).hostname
    except ValueError:
        return False
    return is_loopback_host(host)


def urlopen(req, timeout: float | None = None):
    """Open an HTTP request, bypassing proxies for loopback destinations."""
    raw_url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    if is_loopback_url(raw_url):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)
