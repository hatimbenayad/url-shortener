"""Minimal URL shortener using only Python's standard library."""

from __future__ import annotations

import html
import json
import re
import secrets
import sqlite3
import string
from contextlib import contextmanager
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse

ALPHABET = string.ascii_letters + string.digits
ALIAS_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
RESERVED_ALIASES = {"api", "shorten"}
DEFAULT_DB = Path("urls.db")


class URLStore:
    def __init__(self, db_path: Path = DEFAULT_DB) -> None:
        self.db_path = db_path
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS urls (
                    code TEXT PRIMARY KEY,
                    target TEXT NOT NULL,
                    clicks INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    @staticmethod
    def validate_url(url: str) -> str:
        cleaned = url.strip()
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("URL must start with http:// or https:// and include a host.")
        return cleaned

    @staticmethod
    def validate_alias(alias: str) -> str:
        cleaned = alias.strip()
        if not ALIAS_RE.match(cleaned) or cleaned.lower() in RESERVED_ALIASES:
            raise ValueError("Alias must be 3-32 letters, digits, '-' or '_' and not reserved.")
        return cleaned

    def shorten(self, url: str, length: int = 6, alias: str | None = None) -> str:
        target = self.validate_url(url)
        with self._connect() as conn:
            if alias is not None and alias.strip():
                code = self.validate_alias(alias)
                try:
                    conn.execute(
                        "INSERT INTO urls (code, target) VALUES (?, ?)", (code, target)
                    )
                    return code
                except sqlite3.IntegrityError as exc:
                    raise ValueError(f"Alias '{code}' is already in use.") from exc

            existing = conn.execute(
                "SELECT code FROM urls WHERE target = ? LIMIT 1", (target,)
            ).fetchone()
            if existing:
                return str(existing["code"])

            for _ in range(10):
                code = "".join(secrets.choice(ALPHABET) for _ in range(length))
                try:
                    conn.execute(
                        "INSERT INTO urls (code, target) VALUES (?, ?)", (code, target)
                    )
                    return code
                except sqlite3.IntegrityError:
                    continue
        raise RuntimeError("Could not generate a unique short code.")

    def resolve(self, code: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT target FROM urls WHERE code = ?", (code,)
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE urls SET clicks = clicks + 1 WHERE code = ?", (code,)
            )
            return str(row["target"])

    def list_recent(self, limit: int = 20) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT code, target, clicks, created_at FROM urls ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>URL Shortener</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 640px; margin: 3rem auto; padding: 0 1rem; color: #111; }
    form { display: flex; gap: 0.5rem; margin-bottom: 1rem; }
    input { flex: 1; padding: 0.6rem 0.75rem; font-size: 1rem; border: 1px solid #ccc; border-radius: 6px; }
    button { padding: 0.6rem 1rem; font-size: 1rem; background: #111; color: #fff; border: 0; border-radius: 6px; cursor: pointer; }
    #result { margin: 1rem 0; font-weight: 600; }
    ul { padding-left: 1.2rem; }
    li { margin: 0.4rem 0; word-break: break-all; }
  </style>
</head>
<body>
  <h1>URL Shortener</h1>
  <form id="form">
    <input id="url" type="url" placeholder="https://example.com/very/long/path" required />
    <input id="alias" type="text" placeholder="custom-alias (optional)" style="max-width: 190px;" />
    <button type="submit">Shorten</button>
  </form>
  <div id="result"></div>
  <h2>Recent links</h2>
  <ul>__RECENT__</ul>
  <script>
    document.getElementById('form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const url = document.getElementById('url').value;
      const alias = document.getElementById('alias').value.trim();
      const payload = alias ? { url, alias } : { url };
      const res = await fetch('/shorten', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      const out = document.getElementById('result');
      if (!res.ok) {
        out.textContent = data.error || 'Failed to shorten URL';
        return;
      }
      out.innerHTML = 'Short URL: <a href="' + data.short_url + '">' + data.short_url + '</a> <button type="button" id="copy-btn" style="margin-left:0.5rem;padding:0.25rem 0.6rem;font-size:0.85rem;">Copy</button>';
      document.getElementById('copy-btn').addEventListener('click', async (ev) => {
        await navigator.clipboard.writeText(data.short_url);
        ev.target.textContent = 'Copied!';
        setTimeout(() => { ev.target.textContent = 'Copy'; }, 1500);
      });
    });
  </script>
</body>
</html>
"""


def make_handler(store: URLStore) -> type[BaseHTTPRequestHandler]:
    class ShortenerHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/":
                items = "".join(
                    f'<li><a href="/{html.escape(str(r["code"]))}">/{html.escape(str(r["code"]))}</a>'
                    f' &rarr; {html.escape(str(r["target"]))} ({r["clicks"]} clicks)</li>'
                    for r in store.list_recent()
                )
                page = INDEX_HTML.replace("__RECENT__", items or "<li>No links yet.</li>").encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return

            if path == "/api/links":
                self._send_json(HTTPStatus.OK, {"links": store.list_recent()})
                return

            code = path.lstrip("/")
            target = store.resolve(code)
            if target is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Short link not found"})
                return

            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", target)
            self.end_headers()

        def do_POST(self) -> None:
            if self.path != "/shorten":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return

            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
                alias = data.get("alias")
                code = store.shorten(str(data.get("url", "")), alias=str(alias) if alias is not None else None)
            except (json.JSONDecodeError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            host = self.headers.get("Host", "127.0.0.1:8000")
            self._send_json(
                HTTPStatus.CREATED,
                {"code": code, "short_url": f"http://{host}/{code}"},
            )

    return ShortenerHandler


def run_server(host: str = "127.0.0.1", port: int = 8000, db_path: Path = DEFAULT_DB) -> None:
    store = URLStore(db_path)
    server = ThreadingHTTPServer((host, port), make_handler(store))
    print(f"URL shortener running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
