"""Meridian Intelligence API — FastAPI application entry point.

Run from backend/:  .venv/bin/uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import re
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app import auth, budget, config, db
from app.llm import anthropic_client
from app.llm.anthropic_client import LLMError
from app.pipeline import recover_interrupted_runs
from app.routes import analysis, projects, sources, synthesis, workflow


@asynccontextmanager
async def lifespan(_: FastAPI):
    from app import ops

    config.settings.data_dir.mkdir(parents=True, exist_ok=True)
    ops.setup_logging()
    checked = ops.validate_config()
    for w in checked["warnings"]:
        ops.log().warning("config: %s", w)
    if checked["errors"]:
        for e in checked["errors"]:
            ops.log().error("config: %s", e)
        raise RuntimeError("Configuration errors: " + " ".join(checked["errors"]))
    recover_interrupted_runs()
    yield


_demo = config.settings.demo_mode
app = FastAPI(title="Meridian Intelligence API", version="1.0.0", lifespan=lifespan,
              docs_url=None if _demo else "/docs", redoc_url=None if _demo else "/redoc", openapi_url=None if _demo else "/openapi.json")

# Shared demo: an allowlist, so any route not named here (analysis, estimates, re-checks, AI checks, uploads,
# project and source changes, and routes added later) is refused before it reaches its handler.
_P = r"/api/projects/[^/]+"
DEMO_ALLOWED: tuple[tuple[frozenset[str], re.Pattern[str]], ...] = tuple(
    (frozenset(methods), re.compile(pattern))
    for methods, pattern in [
        ({"GET", "HEAD"}, r"/api/(health|config|usage|projects|auth/me)"),
        ({"GET", "HEAD"}, _P + r"(/sources(/[^/]+)?|/runs|/reviews|/evaluation)?"),
        ({"GET", "HEAD"}, r"/api/runs/[^/]+(/validation)?"),
        ({"PUT"}, _P + r"/(reviews|contradiction-reviews)/[^/]+"),
        ({"DELETE"}, _P + r"/reviews"),
        ({"POST"}, _P + r"/(timings|evaluation)"),
        ({"DELETE"}, _P + r"/evaluation/[^/]+"),
    ]
)
DEMO_AI_PATH = re.compile(r"/api/(ai/.*|runs/[^/]+/revalidate|projects/[^/]+/analysis(/.*)?)")
DEMO_AI_MESSAGE = ("Live AI analysis is disabled for invited visitors of this demo. You can explore the results that were "
                   "already generated, review the evidence and export the Executive Brief.")
DEMO_EDIT_MESSAGE = ("This shared demo is read-only apart from analyst reviews: uploading documents and creating or changing "
                     "projects are turned off. All documents in it are fictional.")


def demo_allowed(method: str, path: str) -> bool:
    return any(method in methods and pattern.fullmatch(path) for methods, pattern in DEMO_ALLOWED)


# Friends mode: also an allowlist. Owner-only routes (/api/usage, /api/ai/*) are not on it.
FRIENDS_PUBLIC = frozenset({("GET", "/api/health"), ("HEAD", "/api/health"), ("GET", "/api/auth/me"), ("POST", "/api/auth/redeem"),
                            ("POST", "/api/auth/send-code"), ("POST", "/api/auth/verify")})
FRIENDS_ALLOWED: tuple[tuple[frozenset[str], re.Pattern[str]], ...] = tuple(
    (frozenset(methods), re.compile(pattern))
    for methods, pattern in [
        ({"GET", "HEAD"}, r"/api/(config|projects|me/allowance)"),
        ({"GET", "HEAD"}, _P + r"(/sources(/[^/]+)?|/runs|/reviews|/evaluation)?"),
        ({"GET", "HEAD"}, r"/api/runs/[^/]+(/validation)?"),
        ({"POST"}, r"/api/(projects|auth/logout)"),
        ({"POST"}, _P + r"/(analysis|analysis/estimate|questions|sources|timings|evaluation)"),
        ({"POST"}, r"/api/runs/[^/]+/revalidate"),
        # Modular workflow (refused by the workflow itself unless MERIDIAN_TEAM_WORKFLOW is on) and analyst corrections.
        ({"POST"}, _P + r"/(workflow|workflow/plan|corrections|corrections/[^/]+/resolve)"),
        ({"GET", "HEAD"}, r"/api/runs/[^/]+/workflow"),
        # Grand Synthesis (Combine analyses): same rules as the workflow.
        ({"GET", "HEAD"}, _P + r"/synthesis/(candidates|matching)"),
        ({"POST"}, _P + r"/(synthesis|synthesis/plan|synthesis/workspace|synthesis/workspace/preview)"),
        ({"POST"}, r"/api/runs/[^/]+/workflow/(resume-plan|resume)"),
        ({"PATCH"}, _P + r"(/questions/[^/]+|/sources/[^/]+)?"),
        ({"PUT"}, _P + r"/(reviews|contradiction-reviews)/[^/]+"),
        ({"DELETE"}, _P + r"(/questions/[^/]+|/sources/[^/]+|/reviews|/evaluation/[^/]+)?"),
    ]
)
_PROJECT_PATH = re.compile(r"/api/projects/([^/]+)(?:/.*)?")
_RUN_PATH = re.compile(r"/api/runs/([^/]+)(?:/.*)?")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Personal sign-in link: <tunnel URL>/i/<invite code>. See sign_in_link below.
SIGN_IN_LINK = re.compile(r"/i/[A-Za-z0-9_]{1,200}")


def _deny(status: int, detail: str, **extra) -> JSONResponse:
    return JSONResponse({"detail": detail, **extra}, status_code=status)


def _same_origin(request: Request) -> bool:
    """Browser provenance headers, when present, must say the request came from this site."""
    site = request.headers.get("sec-fetch-site")
    if site is not None and site not in ("same-origin", "none"):
        return False
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("host", ""):
        return False
    return True


async def friends_guard(request: Request, call_next):
    method, path = request.method, request.url.path
    if SIGN_IN_LINK.fullmatch(path):
        return await call_next(request) if method == "GET" else _deny(405, "Method not allowed")
    if not path.startswith("/api/"):
        return _deny(404, "Not found")
    if method not in SAFE_METHODS and not _same_origin(request):
        return _deny(403, "Cross-site request refused.")
    token = request.cookies.get(auth.COOKIE)
    user = await run_in_threadpool(auth.user_for_token, token)
    request.state.user = user
    if (method, path) in FRIENDS_PUBLIC:
        return await call_next(request)
    if not user:
        return _deny(401, "Sign in with your invite code to use Meridian Intelligence.", auth="required")
    if not any(method in methods and pattern.fullmatch(path) for methods, pattern in FRIENDS_ALLOWED):
        return _deny(403, "This action is not available in the invite-only demo.")
    if method not in SAFE_METHODS and not auth.csrf_ok(token, request.headers.get(auth.CSRF_HEADER)):
        return _deny(403, "Missing or invalid security token. Reload the page and try again.")
    m = _PROJECT_PATH.fullmatch(path)
    if m and not await run_in_threadpool(auth.can_access_project, user["id"], m.group(1)):
        return _deny(404, "Project not found.")
    m = _RUN_PATH.fullmatch(path)
    if m and not await run_in_threadpool(auth.can_access_run, user["id"], m.group(1)):
        return _deny(404, "Run not found.")
    # Shared research: only workspace administrators may delete anything permanently (an archive copy is kept first).
    if method == "DELETE" and config.settings.team_workspace and not auth.is_admin(user):
        return _deny(403, "Only the workspace administrator can permanently delete shared research.")
    return await call_next(request)


@app.middleware("http")
async def demo_guard(request: Request, call_next):
    if config.settings.friends_mode:
        return await friends_guard(request, call_next)
    if config.settings.demo_mode:
        path = request.url.path
        if not path.startswith("/api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        if not demo_allowed(request.method, path):
            msg = DEMO_AI_MESSAGE if DEMO_AI_PATH.fullmatch(path) else DEMO_EDIT_MESSAGE
            return JSONResponse({"detail": msg, "demo": True}, status_code=403)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=list(config.settings.cors_origins),
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)
app.include_router(projects.router)
app.include_router(sources.router)
app.include_router(analysis.router)
app.include_router(workflow.router)
app.include_router(synthesis.router)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/config")
def public_config() -> dict:
    s = config.settings
    return {
        "aiConfigured": s.ai_configured,
        "mockAllowed": s.allow_mock,
        "demoMode": s.demo_mode,
        "friendsMode": s.friends_mode,
        "teamWorkspace": s.team_workspace,
        "sandbox": s.sandbox,
        "defaultModel": s.default_model,
        "effort": s.effort,
        "models": [
            {"id": m, "label": config.MODEL_CATALOG[m].label, "inputPerMTok": config.MODEL_CATALOG[m].input_per_mtok,
             "outputPerMTok": config.MODEL_CATALOG[m].output_per_mtok, "note": config.MODEL_CATALOG[m].note,
             "longContextThreshold": config.MODEL_CATALOG[m].long_context_threshold,
             "longInputPerMTok": config.MODEL_CATALOG[m].long_input_per_mtok, "longOutputPerMTok": config.MODEL_CATALOG[m].long_output_per_mtok}
            for m in s.allowed_models
        ],
        "budget": {"budgetUsd": s.shared_budget_usd if s.friends_mode else s.budget_usd, "overallBudgetUsd": s.budget_usd, "maxCostPerAnalysisUsd": s.max_cost_per_analysis_usd, "maxInputTokens": s.max_input_tokens,
                   "maxOutputTokens": s.max_output_tokens, "retries": s.max_retries, "promptCache": s.prompt_cache},
        "limits": {"maxFileMb": s.max_file_mb, "maxSources": s.max_sources_per_project, "maxAnalysisChars": s.max_analysis_chars,
                   "maxProjectWords": s.max_project_words,
                   "accept": [".pdf", ".docx", ".txt", ".md"]},
        "promptVersion": config.PROMPT_VERSION,
        # single = one request; staged = three; workflow = planned modular tasks with checkpoints and resume (never in the team app).
        "analysisMode": s.analysis_mode,
    }


@app.get("/api/usage")
def usage() -> dict:
    """Local spending ledger and budget status. Never includes fabricated usage: only requests this backend made."""
    return budget.summary()


class ProbeIn(BaseModel):
    confirmedMaxCostUsd: float = Field(ge=0, le=1)


@app.post("/api/ai/schema-probe")
def schema_probe(body: ProbeIn) -> dict:
    """PAID (tiny): verifies the API compiles the analysis output schema. Uses the budget ledger like any request."""
    import uuid

    s = config.settings
    if not s.ai_configured:
        raise HTTPException(503, "No Anthropic API key is configured.")
    model = s.default_model
    try:
        counted = anthropic_client.count_prompt_tokens(anthropic_client.PROBE_DOCUMENTS, anthropic_client.PROBE_TASK, model)
    except LLMError as e:
        raise HTTPException(502, e.message) from e
    est = budget.max_cost_usd(model, counted, anthropic_client.PROBE_MAX_TOKENS)
    if body.confirmedMaxCostUsd + 1e-9 < est["maxCostUsd"]:
        raise HTTPException(428, f"Confirm the maximum probe cost of ${est['maxCostUsd']:.6f}. No request was sent.")
    rid = f"probe_{uuid.uuid4().hex[:10]}"
    try:
        budget.reserve(rid, None, model, est["maxCostUsd"], est["longContext"])
    except budget.BudgetError as e:
        raise HTTPException(e.status, e.message) from e
    try:
        u = anthropic_client.probe_schema(model)
    except LLMError as e:
        if e.kind == "bad_request":
            budget.release(rid, "schema probe rejected before processing (400)")
        else:
            budget.mark_unverified(rid, f"schema probe {e.kind}: counted at the reserved maximum")
        raise HTTPException(502, e.message) from e
    cost = budget.record(rid, model, u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_write_tokens, note="schema probe")
    return {"ok": True, "model": model, "countedInputTokens": counted, "maxCostUsd": est["maxCostUsd"],
            "inputTokens": u.input_tokens, "outputTokens": u.output_tokens, "costUsd": cost}


@app.post("/api/ai/check")
def check_ai() -> dict:
    """Verifies the API key and which configured model IDs it can access (Models API, no tokens used)."""
    try:
        return {"ok": True, "models": anthropic_client.check_models()}
    except LLMError as e:
        raise HTTPException(503 if e.kind == "not_configured" else 502, e.message) from e


# ── Sign-in (friends mode) ────────────────────────────────────────────────────


class RedeemIn(BaseModel):
    code: str = Field(min_length=1, max_length=200)


def _user_public(u: dict) -> dict:
    return {"email": u["email"], "name": u["name"], "isAdmin": auth.is_admin(u), "team": config.settings.team_workspace}


def client_ip(request: Request) -> str | None:
    """The visitor's address for rate limits. Behind Tailscale Funnel every request arrives from this machine, so the
    proxy's X-Forwarded-For is used then, and only then (it is never trusted from a remote client)."""
    host = request.client.host if request.client else None
    if config.settings.trust_local_proxy and host in ("127.0.0.1", "::1"):
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd.strip():
            return fwd.split(",")[-1].strip()[:64]
    return host


@app.get("/api/auth/me")
def auth_me(request: Request) -> dict:
    s = config.settings
    if not s.friends_mode:
        return {"mode": "demo" if s.demo_mode else "local", "authenticated": True, "user": None}
    user = getattr(request.state, "user", None)
    if not user:
        out: dict = {"mode": "friends", "authenticated": False, "user": None}
        if s.email_otp:
            out.update(signIn="email", pending=auth.pending_status(request.cookies.get(auth.PENDING_COOKIE)))
        return out
    return {"mode": "friends", "authenticated": True, "user": _user_public(user), "csrf": auth.csrf_for(request.cookies[auth.COOKIE])}


def _with_pending(resp, pending: str):
    resp.set_cookie(auth.PENDING_COOKIE, pending, max_age=60 * 60, httponly=True, secure=config.settings.cookie_secure,
                    samesite="strict", path="/")
    return resp


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)


def _auth_error(e: auth.AuthError) -> JSONResponse:
    return JSONResponse({"detail": e.message}, status_code=e.status)


@app.post("/api/auth/send-code")
def auth_send_code(request: Request) -> JSONResponse:
    """Email sign-in: sends a code to the address registered for the invite this browser opened."""
    if not config.settings.email_otp:
        raise HTTPException(404, "Not found")
    try:
        status = auth.send_code(request.cookies.get(auth.PENDING_COOKIE), client_ip(request))
    except auth.AuthError as e:
        return _auth_error(e)
    return JSONResponse({"pending": status})


@app.post("/api/auth/verify")
def auth_verify(body: CodeIn, request: Request) -> JSONResponse:
    """Email sign-in: the right code, from the browser that opened the link, creates the session (once)."""
    if not config.settings.email_otp:
        raise HTTPException(404, "Not found")
    try:
        token, user = auth.verify_code(request.cookies.get(auth.PENDING_COOKIE), body.code, client_ip(request))
    except auth.AuthError as e:
        return _auth_error(e)
    resp = _with_session(JSONResponse({"mode": "friends", "authenticated": True, "user": _user_public(user), "csrf": auth.csrf_for(token)}), token)
    resp.delete_cookie(auth.PENDING_COOKIE, path="/", secure=config.settings.cookie_secure, httponly=True, samesite="strict")
    return resp


@app.post("/api/auth/redeem")
def auth_redeem(body: RedeemIn, request: Request) -> JSONResponse:
    s = config.settings
    if not s.friends_mode:
        raise HTTPException(404, "Not found")
    if s.email_otp:  # a code alone never signs in: it starts an email sign-in
        try:
            pending = auth.start_sign_in(body.code, client_ip(request), request.cookies.get(auth.PENDING_COOKIE))
        except auth.AuthError as e:
            return _auth_error(e)
        return _with_pending(JSONResponse({"mode": "friends", "authenticated": False, "user": None, "signIn": "email",
                                           "pending": auth.pending_status(pending)}), pending)
    try:
        token, user = auth.redeem(body.code)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.message) from e
    return _with_session(JSONResponse({"mode": "friends", "authenticated": True, "user": _user_public(user), "csrf": auth.csrf_for(token)}), token)


def _with_session(resp, token: str):
    s = config.settings
    hours = s.session_max_hours if s.email_otp else s.session_hours
    resp.set_cookie(auth.COOKIE, token, max_age=hours * 3600, httponly=True, secure=s.cookie_secure, samesite="strict", path="/")
    return resp


@app.get("/i/{code}", include_in_schema=False)
def sign_in_link(code: str, request: Request) -> RedirectResponse:
    """One-tap sign-in from a personal link. The code sits in the path because the tunnel's email check returns the
    visitor to the original path and query only (a #fragment is always lost). The link is reachable only after that
    email check, is answered with an immediate redirect to / (never rendered, so it cannot leak as a referrer), and is
    redacted from the server log (demo_gateway). Failures redirect without the code."""
    if not config.settings.friends_mode:
        raise HTTPException(404, "Not found")
    headers = {"cache-control": "no-store", "referrer-policy": "no-referrer"}
    if config.settings.email_otp:  # the link starts an email sign-in; it never creates a session by itself
        try:
            pending = auth.start_sign_in(code, client_ip(request), request.cookies.get(auth.PENDING_COOKIE))
        except auth.AuthError as e:
            return RedirectResponse("/?signin=" + ("busy" if e.status == 429 else "invalid"), 303, headers)
        return _with_pending(RedirectResponse("/", 303, headers), pending)
    try:
        token, _ = auth.redeem(code)
    except auth.AuthError as e:
        return RedirectResponse("/?signin=" + ("busy" if e.status == 429 else "invalid"), 303, headers)
    return _with_session(RedirectResponse("/", 303, headers), token)


@app.post("/api/auth/logout")
def auth_logout(request: Request) -> JSONResponse:
    token = request.cookies.get(auth.COOKIE)
    if token:
        auth.end_session(token)
    resp = JSONResponse({"authenticated": False})
    resp.delete_cookie(auth.COOKIE, path="/", secure=config.settings.cookie_secure, httponly=True, samesite="strict")
    resp.delete_cookie(auth.PENDING_COOKIE, path="/", secure=config.settings.cookie_secure, httponly=True, samesite="strict")
    return resp


@app.get("/api/me/allowance")
def my_allowance(request: Request) -> dict:
    """The signed-in friend's analysis allowance, their own spending and what remains of the shared demo budget."""
    s = config.settings
    uid = auth.current_user_id(request)
    if not s.friends_mode or not uid:
        raise HTTPException(404, "Not found")
    with db.connect() as conn:
        counts = budget.allowance_counts(conn, uid)
        try:
            left = budget.remaining_usd(conn)
        except budget.BudgetError:
            left = 0.0
        spent = conn.execute(
            """SELECT COALESCE(SUM(CASE WHEN status='recorded' THEN amount_usd WHEN status IN ('reserved','unverified') THEN reserved_usd END), 0)
               FROM spend_ledger WHERE user_id=?""", (uid,)
        ).fetchone()[0]
        history = [
            {"runId": r["run_id"], "label": f"R{r['seq']}" if r["seq"] else None, "project": r["name"], "status": r["status"],
             "note": r["note"], "costUsd": r["amount_usd"] if r["ledger"] == "recorded" else None,
             "inputTokens": r["input_tokens"], "outputTokens": r["output_tokens"], "at": r["updated_at"]}
            for r in conn.execute(
                """SELECT a.run_id, a.status, a.note, a.updated_at, l.status AS ledger, l.amount_usd, l.input_tokens, l.output_tokens,
                          r.seq, p.name FROM analysis_allowance a
                   LEFT JOIN spend_ledger l ON l.run_id = a.run_id LEFT JOIN runs r ON r.id = a.run_id LEFT JOIN projects p ON p.id = r.project_id
                   WHERE a.user_id=? ORDER BY a.created_at DESC""", (uid,)
            )
        ]
    return {**counts, "spentUsd": round(spent, 6), "sharedBudgetUsd": s.shared_budget_usd, "sharedRemainingUsd": round(max(left, 0), 6),
            "maxCostPerAnalysisUsd": s.max_cost_per_analysis_usd, "model": config.MODEL_CATALOG[s.default_model].label, "history": history}
