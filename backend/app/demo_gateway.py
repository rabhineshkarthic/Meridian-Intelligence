"""Shared-app server: the compiled frontend and the Meridian Intelligence API on one local origin.

    MERIDIAN_DATA_DIR=demo_data .venv/bin/python -m app.demo_gateway                    (scripts/run_demo.sh)
    MERIDIAN_DATA_DIR=friends_data .venv/bin/python -m app.demo_gateway --mode friends  (scripts/run_friends.sh)

- /api/* is passed in-process to the Meridian Intelligence API in demo mode (no API key, allowlisted routes only) or friends mode
  (signed-in users only, ownership checked on every request).
- Every other path serves only files that exist in the compiled frontend (dist/), indexed once at startup, so
  .env, databases, source code, logs and anything outside dist/ cannot be requested. Other extension-less paths
  are client-side routes and get index.html; dot- and @-segments (/.git/…, /@vite/…) are 404.
- No WebSockets, no SSE (the frontend polls), no API docs, no server header. Listens on 127.0.0.1 only.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".woff2": "font/woff2", ".woff": "font/woff",
}
SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
    # Same-origin API only; Google Fonts is the one third-party resource the page loads.
    (b"content-security-policy", b"default-src 'self'; connect-src 'self'; script-src 'self'; "
     b"style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
     b"img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
]


class RedactSignInLinks(logging.Filter):
    """Keeps personal sign-in links (/i/<invite code>) out of the server log."""
    LINK = re.compile(r"/i/[^\s\"?#]+")

    def filter(self, record: logging.LogRecord) -> bool:
        # Redact in place: uvicorn's access formatter unpacks record.args (client, method, path, version, status).
        hide = lambda v: self.LINK.sub("/i/[redacted]", v) if isinstance(v, str) else v  # noqa: E731
        record.msg = hide(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(hide(v) for v in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: hide(v) for k, v in record.args.items()}
        return True


def log_config() -> dict:
    import copy

    from uvicorn.config import LOGGING_CONFIG

    cfg = copy.deepcopy(LOGGING_CONFIG)
    cfg.setdefault("filters", {})["redact_links"] = {"()": RedactSignInLinks}
    for handler in cfg["handlers"].values():
        handler.setdefault("filters", []).append("redact_links")
    return cfg


def index_dist(dist: Path) -> dict[str, Path]:
    """URL path -> file, for the compiled frontend's servable files only (no dotfiles, maps or other types)."""
    files = {}
    for p in dist.rglob("*"):
        rel = p.relative_to(dist)
        if p.is_file() and not p.is_symlink() and p.suffix in STATIC_TYPES and not any(part.startswith(".") for part in rel.parts):
            files["/" + rel.as_posix()] = p
    if "/index.html" not in files:
        raise RuntimeError(f"{dist} has no index.html. Build the frontend first: npm run build")
    return files


def create_gateway(api_app, dist: Path):
    files = index_dist(dist.resolve())
    bodies = {k: v.read_bytes() for k, v in files.items()}

    async def respond(send, status: int, body: bytes, ctype: str, extra: list[tuple[bytes, bytes]] = (), head: bool = False):
        headers = [(b"content-type", ctype.encode()), (b"content-length", str(len(body)).encode()), *extra, *SECURITY_HEADERS]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": b"" if head else body})

    async def gateway(scope, receive, send):
        if scope["type"] == "lifespan":
            return await api_app(scope, receive, send)
        if scope["type"] != "http":  # WebSockets are not used by Meridian Intelligence and are refused.
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            return
        path = scope["path"]
        if path.startswith(("/api/", "/i/")):  # /i/<code>: friends-mode sign-in link, answered by the API
            async def send_secure(message):
                if message["type"] == "http.response.start":
                    message = {**message, "headers": [*message.get("headers", []), (b"cache-control", b"no-store"), *SECURITY_HEADERS]}
                await send(message)
            return await api_app(scope, receive, send_secure)
        method = scope["method"]
        if method not in ("GET", "HEAD"):
            return await respond(send, 405, b"Method not allowed", "text/plain; charset=utf-8", [(b"allow", b"GET, HEAD")])
        head = method == "HEAD"
        if path in bodies and path != "/index.html":
            cache = b"public, max-age=31536000, immutable" if path.startswith("/assets/") else b"no-cache"
            return await respond(send, 200, bodies[path], STATIC_TYPES[files[path].suffix], [(b"cache-control", cache)], head)
        segments = path.split("/")
        if "." in segments[-1] or any(seg[:1] in (".", "@") for seg in segments):  # not part of the compiled frontend
            return await respond(send, 404, b"Not found", "text/plain; charset=utf-8", [(b"cache-control", b"no-store")], head)
        return await respond(send, 200, bodies["/index.html"], STATIC_TYPES[".html"], [(b"cache-control", b"no-cache")], head)

    return gateway


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="Serve a shared Meridian Intelligence app on 127.0.0.1.")
    ap.add_argument("--mode", choices=("demo", "friends"), default="demo",
                    help="demo = read-only, no API key; friends = invite-only accounts with a per-user AI allowance")
    ap.add_argument("--port", type=int, default=int(os.environ.get("MERIDIAN_DEMO_PORT", 0)) or None)
    ap.add_argument("--dist", default=os.environ.get("MERIDIAN_DIST_DIR", str(ROOT / "dist")))
    a = ap.parse_args()
    port = a.port or (8787 if a.mode == "demo" else 8788)

    # The mode is forced here, before the API is imported. Demo mode never reads backend/.env.
    if a.mode == "demo":
        os.environ["MERIDIAN_DEMO_MODE"] = "true"
        os.environ.pop("MERIDIAN_FRIENDS_MODE", None)
    else:
        os.environ["MERIDIAN_FRIENDS_MODE"] = "true"
        os.environ.pop("MERIDIAN_DEMO_MODE", None)
    if not os.environ.get("MERIDIAN_DATA_DIR"):
        raise SystemExit("Set MERIDIAN_DATA_DIR to this app's own data directory.")
    import uvicorn

    from app import config
    from app.main import app as api_app

    s = config.settings
    if a.mode == "demo":
        assert s.demo_mode and not s.ai_configured and not s.allow_mock
        if not s.db_path.exists():
            raise SystemExit(f"No demo database at {s.db_path}. Create it with: .venv/bin/python scripts/make_demo_data.py")
        label = "shared demo (fictional data, live AI disabled)"
    else:
        assert s.friends_mode and not s.allow_mock and s.max_retries == 0 and s.allowed_models == ("claude-haiku-5-5",)
        if not s.ai_configured:
            raise SystemExit("Friends mode needs ANTHROPIC_API_KEY in backend/.env.")
        if not s.db_path.exists():
            raise SystemExit(f"No friends database at {s.db_path}. Create it with: .venv/bin/python scripts/friends_admin.py init")
        # Real launches must talk to the official API only (no leftover fake or proxy endpoint from testing).
        import anthropic

        endpoint = str(anthropic.Anthropic(api_key="unused").base_url).rstrip("/")
        if endpoint != "https://api.anthropic.com" and os.environ.get("MERIDIAN_ALLOW_TEST_API_URL") != "1":
            raise SystemExit(f"Refusing to start: the Anthropic endpoint is {endpoint}, not https://api.anthropic.com. Remove ANTHROPIC_BASE_URL.")
        print(f"Anthropic endpoint: {endpoint}{'' if endpoint == 'https://api.anthropic.com' else ' (TEST ENDPOINT - offline testing only)'}")
        if s.email_otp:  # fail closed: email sign-in cannot start without a working, encrypted mail configuration
            from app import mailer

            if not mailer.configured():
                raise SystemExit("Email sign-in is on (MERIDIAN_EMAIL_OTP) but sending is not configured: set MERIDIAN_SMTP_* and MERIDIAN_MAIL_FROM.")
            if s.smtp_security == "none" and s.smtp_host not in mailer.LOCAL_HOSTS:
                raise SystemExit("Refusing to start: unencrypted SMTP to a remote server.")
            print(f"Email sign-in: codes sent from {s.mail_from} via {s.smtp_host}; sessions end after {s.session_idle_hours} h idle, "
                  f"{s.session_max_hours} h at most")
        label = (f"invite-only friends app ({f'{s.analyses_per_user} analyses per person' if s.analyses_per_user else 'no limit on the number of analyses'}, ${s.shared_budget_usd:.2f} shared budget, "
                 f"${s.max_cost_per_analysis_usd:.2f} per analysis)")
    gateway = create_gateway(api_app, Path(a.dist))
    print(f"Meridian Intelligence {label} on http://127.0.0.1:{port}")
    uvicorn.run(gateway, host="127.0.0.1", port=port, server_header=False, date_header=False, proxy_headers=False,
                ws="none", log_level="info", log_config=log_config())


if __name__ == "__main__":
    main()
