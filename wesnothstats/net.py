"""Polite, cached HTTP for replays.wesnoth.org.

The official archive's ``robots.txt`` says ``Disallow: /``; crawling happens on
the user's explicit written permission from the Wesnoth admins, so this module
makes politeness *mechanical* rather than hoped-for:

* one identifiable ``User-Agent`` naming the project as an authorized crawler;
* a configurable minimum inter-request delay per host (``min_delay``, default
  ``0`` — no throttle; raise it to be gentle on the server);
* bounded retries with exponential backoff, honouring ``Retry-After``;
* conditional GETs (``ETag``/``Last-Modified``) and an on-disk cache keyed by
  URL hash, so a resumed run re-downloads nothing it already has;
* hard per-request timeouts and a per-body size cap.

Nothing here touches a display or a GPU (H1/H4): it is pure HTTP + files.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_UA = "WesnothStats/2.0 (contact: elchaschab; authorized crawler)"

# Server errors we retry; client errors we do not.
_RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class FetchError(RuntimeError):
    """A request failed after the allowed retries."""

    def __init__(self, url: str, status: int | None, message: str) -> None:
        super().__init__(f"{url}: {message}")
        self.url = url
        self.status = status
        self.message = message


@dataclass
class Response:
    url: str
    status: int
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)
    from_cache: bool = False

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")


class HttpClient:
    """A throttled, cached, retrying HTTP client.

    ``cache_dir`` stores bodies; ``meta`` alongside records validators so a
    later run can send ``If-None-Match``/``If-Modified-Since`` and treat a 304
    as "unchanged" without re-reading the body from the network.
    """

    def __init__(
        self,
        cache_dir: str | Path,
        *,
        ua: str = DEFAULT_UA,
        min_delay: float = 0.0,
        timeout: float = 45.0,
        retries: int = 4,
        max_bytes: int = 64 * 1024 * 1024,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ua = ua
        self.min_delay = min_delay
        self.timeout = timeout
        self.retries = retries
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._last_request = 0.0

    # -- cache keying -------------------------------------------------------

    def _paths(self, url: str) -> tuple[Path, Path]:
        h = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]
        return self.cache_dir / f"{h}.body", self.cache_dir / f"{h}.meta"

    # -- throttling ---------------------------------------------------------

    def _throttle(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self.min_delay - (now - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

    # -- requests -----------------------------------------------------------

    def get(
        self,
        url: str,
        *,
        force: bool = False,
        accept: str | None = None,
    ) -> Response:
        """Fetch ``url``, serving from cache when validators agree it is fresh."""
        body_path, meta_path = self._paths(url)
        meta: dict[str, str] = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
            except (ValueError, OSError):
                meta = {}

        headers = {"User-Agent": self.ua}
        if accept:
            headers["Accept"] = accept
        if not force and body_path.exists():
            if meta.get("etag"):
                headers["If-None-Match"] = meta["etag"]
            if meta.get("last_modified"):
                headers["If-Modified-Since"] = meta["last_modified"]

        last_exc: Exception | None = None
        for attempt in range(self.retries + 1):
            self._throttle()
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read(self.max_bytes + 1)
                    if len(raw) > self.max_bytes:
                        raise FetchError(url, resp.status, f"body exceeds {self.max_bytes} bytes")
                    hdrs = {k.lower(): v for k, v in resp.headers.items()}
                    body_path.write_bytes(raw)
                    meta_path.write_text(json.dumps({
                        "url": url,
                        "etag": hdrs.get("etag", ""),
                        "last_modified": hdrs.get("last-modified", ""),
                        "fetched_at": time.time(),
                    }))
                    return Response(resp.geturl(), resp.status, raw, hdrs)
            except urllib.error.HTTPError as exc:
                if exc.code == 304 and body_path.exists():
                    # Not modified: cached body is authoritative.
                    return Response(url, 304, body_path.read_bytes(), meta, from_cache=True)
                if exc.code in _RETRY_STATUS:
                    last_exc = exc
                    self._sleep_backoff(attempt, exc.headers.get("Retry-After"))
                    continue
                raise FetchError(url, exc.code, f"HTTP {exc.code} {exc.reason}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                last_exc = exc
                self._sleep_backoff(attempt, None)
        raise FetchError(url, None, f"failed after {self.retries + 1} attempts: {last_exc}")

    @staticmethod
    def _sleep_backoff(attempt: int, retry_after: str | None) -> None:
        if retry_after:
            try:
                time.sleep(min(float(retry_after), 30.0))
                return
            except ValueError:
                pass
        time.sleep(min(2.0 ** attempt, 16.0))

    # -- convenience --------------------------------------------------------

    def get_text(self, url: str, **kw) -> str:
        return self.get(url, **kw).text


def join_url(base: str, *parts: str) -> str:
    out = base.rstrip("/")
    for p in parts:
        out += "/" + urllib.parse.quote(p.strip("/"), safe="/")
    return out
