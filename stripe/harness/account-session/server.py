#!/usr/bin/env python3
"""Local, observational AccountSession harness.

The only Stripe operation in this server is POST /v1/account_sessions.  It is
deliberately kept in a small function so offline tests can replace the opener.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = Path(__file__).resolve().parent / "public"
EVIDENCE_DIR = Path(__file__).resolve().parent / "evidence" / "account-sessions"
sys.path.insert(0, str(ROOT / "bin"))
import credentials  # noqa: E402

def configured_account_id() -> str:
    override = os.environ.get("STRIPE_CONNECTED_ACCOUNT_ID")
    if override:
        return override
    config = json.loads((ROOT / "config" / "principals.json").read_text(encoding="utf-8"))
    return str(config["principals"]["D"]["account"])


ACCOUNT_ID = configured_account_id()
ACCOUNT_SESSION_URL = "https://api.stripe.com/v1/account_sessions"
ACCOUNT_SESSION_PAIRS = [
    ("account", ACCOUNT_ID),
    ("components[balances][enabled]", "true"),
]


def _env_enabled(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


LIFECYCLE_MODE = _env_enabled("ACCOUNT_SESSION_LIFECYCLE_MODE")
_LIFECYCLE_LOCK = threading.Lock()
_CACHED_CLIENT_SECRET: str | None = None
_RUN_STATS = {
    "browser_account_session_requests": 0,
    "stripe_account_session_creations": 0,
    "cache_returns": 0,
}


def reset_run_state() -> None:
    global _CACHED_CLIENT_SECRET
    _CACHED_CLIENT_SECRET = None
    for key in _RUN_STATS:
        _RUN_STATS[key] = 0


def _record_lifecycle_event(event: str, **metadata) -> None:
    """Append non-secret lifecycle metadata; never include either secret value."""
    if not LIFECYCLE_MODE:
        return
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "lifecycle_mode": bool(LIFECYCLE_MODE),
        **_RUN_STATS,
        **metadata,
    }
    path = EVIDENCE_DIR / "lifecycle-events.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def run_diagnostics() -> dict:
    return {
        "lifecycle_mode": bool(LIFECYCLE_MODE),
        "browser_account_session_requests": _RUN_STATS["browser_account_session_requests"],
        "stripe_account_session_creations": _RUN_STATS["stripe_account_session_creations"],
        "cache_returns": _RUN_STATS["cache_returns"],
    }


def _response_parts(response) -> tuple[int, list[list[str]], bytes]:
    headers = [[str(key), str(value)] for key, value in response.headers.items()]
    return int(response.status), headers, response.read()


def _preserve_response(status: int, headers: list[list[str]], body: bytes) -> str:
    """Store exact response bytes and a non-authoritative index record locally."""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    stem = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex
    raw_path = EVIDENCE_DIR / f"{stem}.raw"
    metadata_path = EVIDENCE_DIR / f"{stem}.json"
    raw_path.write_bytes(body)
    metadata_path.write_text(
        json.dumps(
            {
                "status": status,
                "headers": headers,
                "raw_artifact": str(raw_path.relative_to(ROOT)),
                "sha256": hashlib.sha256(body).hexdigest(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return str(raw_path.relative_to(ROOT))


def _create_account_session(opener: Callable = urllib.request.urlopen) -> dict:
    """Create D's AccountSession, optionally freezing one secret for this run."""
    global _CACHED_CLIENT_SECRET
    if LIFECYCLE_MODE and _CACHED_CLIENT_SECRET is not None:
        _RUN_STATS["cache_returns"] += 1
        _record_lifecycle_event("account_session_returned_from_memory_cache")
        return {"client_secret": _CACHED_CLIENT_SECRET}
    secret = credentials.require(ROOT, "STRIPE_SECRET_KEY")
    body = urllib.parse.urlencode(ACCOUNT_SESSION_PAIRS).encode("utf-8")
    request = urllib.request.Request(
        ACCOUNT_SESSION_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with opener(request) as response:
            status, headers, raw_body = _response_parts(response)
    except urllib.error.HTTPError as error:
        status = int(error.code)
        headers = [[str(key), str(value)] for key, value in error.headers.items()]
        raw_body = error.read()
    artifact = _preserve_response(status, headers, raw_body)
    if status < 200 or status >= 300:
        raise RuntimeError(f"Stripe AccountSession returned HTTP {status}; evidence={artifact}")
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        client_secret = payload["client_secret"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as error:
        raise RuntimeError(f"AccountSession response lacked client_secret; evidence={artifact}") from error
    if not isinstance(client_secret, str) or not client_secret:
        raise RuntimeError(f"AccountSession client_secret was invalid; evidence={artifact}")
    if LIFECYCLE_MODE:
        _CACHED_CLIENT_SECRET = client_secret
    _RUN_STATS["stripe_account_session_creations"] += 1
    _record_lifecycle_event("account_session_created", raw_artifact=artifact)
    return {"client_secret": client_secret}


def create_account_session(opener: Callable = urllib.request.urlopen) -> dict:
    if LIFECYCLE_MODE:
        with _LIFECYCLE_LOCK:
            return _create_account_session(opener)
    return _create_account_session(opener)


def handle_account_session_request(opener: Callable = urllib.request.urlopen) -> dict:
    _RUN_STATS["browser_account_session_requests"] += 1
    _record_lifecycle_event("account_session_browser_request")
    return create_account_session(opener)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def log_message(self, format, *args):
        # Keep access logs free of response bodies and secrets.
        sys.stderr.write("account-session-harness: " + (format % args) + "\n")

    def _json(self, status: int, value: dict):
        encoded = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        if self.path == "/diagnostics":
            self._json(200, run_diagnostics())
            return
        if self.path == "/config":
            try:
                publishable = credentials.require(ROOT, "STRIPE_PUBLISHABLE_KEY")
            except credentials.EnvFileError:
                self._json(503, {"error": "publishable key unavailable"})
                return
            self._json(200, {"publishableKey": publishable})
            return
        super().do_GET()

    def do_POST(self):
        if self.path != "/account-session":
            self._json(404, {"error": "not found"})
            return
        try:
            result = handle_account_session_request()
        except (credentials.EnvFileError, RuntimeError) as error:
            self._json(502, {"error": str(error)})
            return
        self._json(200, result)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"AccountSession harness: http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
