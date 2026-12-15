"""Tiny HTTP API (Luna apiservice parity, subset). Stdlib http.server.

Routes:
- GET /health -> {"ok": true}
- GET /api/list/translator -> {"translators": [...]}
- GET /api/translate?text=&src=&dst= -> {"src","dst","provider"} (first success)
- GET /api/dictionary?word=&source=&lang= -> {"word","results": [...]}
"""
from __future__ import annotations

import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def sys_default_lang() -> str:
    """Default source language for the legacy dictionary endpoint."""
    return "Japanese"


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # quiet
        pass

    def _factory(self):
        # The chain factory lives on the server *instance*, never on this
        # shared handler class: a class-level function binds as a method
        # on handler instances (so calling it raises TypeError and the
        # routes degrade), and a second ApiServer would clobber it.
        return getattr(self.server, "chain_factory", None)

    def _dict_lookup(self):
        # Optional per-instance override (tests/custom deployments) falling
        # back to the thread-safe unified dictionary service.
        override = getattr(self.server, "dict_lookup", None)
        if callable(override):
            return override
        from ..dict import service as dict_service
        return dict_service.lookup

    def _send(self, obj: dict, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_local_origin(self) -> tuple[bool, str]:
        host = (self.headers.get("Host") or "").strip()
        if host:
            if host.startswith("["):
                h = host.split("]", 1)[0] + "]"
            else:
                h = host.split(":", 1)[0]
            if h.lower() not in ("127.0.0.1", "localhost", "::1", "[::1]"):
                return False, "forbidden host"
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs and sfs not in ("none", "same-origin"):
            return False, "cross-site request blocked"
        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            ohost = (urllib.parse.urlparse(origin).hostname or "").lower()
            if ohost not in ("127.0.0.1", "localhost", "::1"):
                return False, "cross-origin request blocked"
        return True, ""

    def do_GET(self):
        try:
            ok, reason = self._check_local_origin()
            if not ok:
                return self._send({"error": reason}, 403)
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if parsed.path == "/health":
                return self._send({"ok": True})
            if parsed.path == "/api/list/translator":
                c = None
                try:
                    from ..translate.chain import TranslatorChain
                    factory = self._factory()
                    c = (factory() if factory else
                         TranslatorChain.from_names(["google"], use_cache=False))
                    names = [getattr(t, "name", "?") for t in c.translators]
                except Exception:
                    names = ["google"]
                finally:
                    if c is not None and hasattr(c, "close"):
                        try:
                            c.close()
                        except Exception:
                            pass
                return self._send({"translators": names})
            if parsed.path == "/api/translate":
                text = (qs.get("text") or [""])[0]
                src = (qs.get("src") or ["Japanese"])[0]
                dst = (qs.get("dst") or ["English"])[0]
                if not text.strip():
                    return self._send({"error": "empty text"}, 400)
                factory = self._factory()
                chain = factory() if factory else None
                if chain is None:
                    from ..translate.chain import TranslatorChain
                    chain = TranslatorChain.from_names(["google"], use_cache=False)
                try:
                    out = chain.translate(text, src, dst, None)
                finally:
                    if hasattr(chain, "close"):
                        try:
                            chain.close()
                        except Exception:
                            pass
                if out.result is None:
                    return self._send({"error": "; ".join(out.errors)}, 502)
                return self._send({"src": text, "dst": out.result.text,
                                    "provider": out.result.provider})
            if parsed.path == "/api/dictionary":
                word = (qs.get("word") or [""])[0]
                source = (qs.get("source") or [""])[0]
                lang = (qs.get("lang") or qs.get("language")
                        or [sys_default_lang()])[0]
                kwargs = {"language": lang}
                if source:
                    kwargs["source"] = source
                lookup = self._dict_lookup()
                try:
                    results = lookup(word, **kwargs)
                except TypeError:
                    # Legacy injectable callables accepting only word/timeout.
                    results = lookup(word)
                if not isinstance(results, list):
                    results = []
                return self._send({"word": word, "results": results})
            return self._send({"error": "not found"}, 404)
        except Exception as e:  # pragma: no cover - defensive
            try:
                self._send({"error": str(e)}, 500)
            except Exception:
                pass


class _ApiHTTPServer(ThreadingHTTPServer):
    """HTTP server carrying per-instance hooks for _Handler."""
    chain_factory = None
    dict_lookup = None


class ApiServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 45727,
                 chain_factory=None, dict_lookup=None):
        self.host = host
        self.port = int(port)
        self.chain_factory = chain_factory
        self.dict_lookup = dict_lookup
        self._srv: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if self._thread is not None:
            return True
        try:
            self._srv = _ApiHTTPServer((self.host, self.port), _Handler)
            self._srv.chain_factory = self.chain_factory
            self._srv.dict_lookup = self.dict_lookup
            # OS may reassign port when port=0.
            self.port = self._srv.server_address[1]
            self._thread = threading.Thread(target=self._srv.serve_forever, daemon=True)
            self._thread.start()
            return True
        except Exception:
            self._srv = None
            self._thread = None
            return False

    def stop(self) -> None:
        try:
            if self._srv is not None:
                self._srv.shutdown()
                self._srv.server_close()
        except Exception:
            pass
        self._srv = None
        self._thread = None

    @property
    def running(self) -> bool:
        return self._thread is not None
