"""Runtime configuration, read from environment variables and backend/.env.

Secrets never leave the backend: the API key is read here and only used by the
Anthropic client. The /api/config endpoint reports whether a key is present,
never its value.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = BACKEND_DIR / "data"
# Variables that could give the process a usable Anthropic credential.
SECRET_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


def _demo_requested() -> bool:
    return os.environ.get("MERIDIAN_DEMO_MODE", "").strip().lower() in {"1", "true", "yes", "on"}


# Shared demo mode never reads backend/.env (it holds the API key) and drops any key inherited from the shell.
if _demo_requested():
    for _k in SECRET_ENV:
        os.environ.pop(_k, None)
else:
    load_dotenv(BACKEND_DIR / ".env", override=False)

# Bump when the system prompt or output schema changes, so cached runs are not reused.
PROMPT_VERSION = "2026-10-27.2"


@dataclass(frozen=True)
class ModelInfo:
    """List prices in USD per million tokens, from https://platform.claude.com/docs/en/about-claude/pricing
    (checked 2026-10-26). Used for estimates and budget accounting only; Anthropic's invoice is authoritative.

    Some models price a request by prompt length: when the prompt (input + cache reads + cache writes) is over
    `long_context_threshold` tokens, every token in that request is billed at the `long_*` rates."""

    id: str
    label: str
    input_per_mtok: float
    output_per_mtok: float
    cache_read_per_mtok: float
    long_context_threshold: int | None = None
    long_input_per_mtok: float | None = None
    long_output_per_mtok: float | None = None
    long_cache_read_per_mtok: float | None = None
    note: str = ""

    def rates(self, prompt_tokens: int) -> dict[str, float]:
        long = self.long_context_threshold is not None and prompt_tokens > self.long_context_threshold
        i = self.long_input_per_mtok if long and self.long_input_per_mtok is not None else self.input_per_mtok
        return {
            "input": i,
            "output": self.long_output_per_mtok if long and self.long_output_per_mtok is not None else self.output_per_mtok,
            "cache_read": self.long_cache_read_per_mtok if long and self.long_cache_read_per_mtok is not None else self.cache_read_per_mtok,
            "cache_write": i * 1.25,  # 5-minute cache write
            "long": long,
        }


# Only models listed here can be selected. Meridian is configured for low-cost use: Claude Haiku 5.5 only.
# To offer another model later, add a ModelInfo entry with its verified prices and list it in MERIDIAN_MODELS.
MODEL_CATALOG: dict[str, ModelInfo] = {
    m.id: m
    for m in [
        ModelInfo(
            "claude-haiku-5-5", "Claude Haiku 5.5", 0.10, 0.50, 0.01,
            long_context_threshold=100_000, long_input_per_mtok=0.50, long_output_per_mtok=2.50, long_cache_read_per_mtok=0.05,
            note="$0.10 / $0.50 per MTok for prompts up to 100K tokens; $0.50 / $2.50 above",
        ),
    ]
}


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str | None
    default_model: str
    allowed_models: tuple[str, ...]
    effort: str
    max_output_tokens: int
    request_timeout_s: int
    max_retries: int
    allow_mock: bool
    budget_usd: float
    max_cost_per_analysis_usd: float
    max_input_tokens: int
    prompt_cache: bool
    output_mode: str
    data_dir: Path
    max_file_mb: int
    max_sources_per_project: int
    max_analysis_chars: int
    cors_origins: tuple[str, ...] = field(default_factory=tuple)
    # Shared, invite-only demo: no API key, no paid or mutating AI routes, isolated data directory.
    demo_mode: bool = False
    # Invite-only friends mode: authenticated users, per-user projects, a per-user analysis allowance and a separate
    # shared budget, with its own data directory.
    friends_mode: bool = False
    shared_budget_usd: float = 0.0
    # Team workspace (friends mode): every signed-in member sees and works on every project; ownership is attribution only.
    team_workspace: bool = False
    # Emails allowed to permanently delete projects, documents, questions, review sets and evaluation records.
    team_admins: tuple[str, ...] = ()
    # Largest collection a project may hold (extracted words). Analyses read all of it or a focused, disclosed selection.
    max_project_words: int = 1_000_000
    # Local app without MERIDIAN_LOCAL_LIVE_AI=true: an offline development sandbox (mock provider only, no API key).
    sandbox: bool = False
    # single = one request (the original analysis); staged = three focused requests under one approval (app/staged.py).
    analysis_mode: str = "single"
    # Team app only: the modular workflow is offered to signed-in members (off unless MERIDIAN_TEAM_WORKFLOW=true; the
    # original single-pass analysis stays available as a fallback either way).
    team_workflow: bool = False
    analyses_per_user: int = 0
    max_projects_per_user: int = 0
    max_storage_mb_per_user: int = 0
    session_hours: int = 0
    cookie_secure: bool = True
    # Email sign-in (friends mode): a personal link alone no longer signs in; a 6-digit code sent to the invited
    # address must be entered. Sessions then end after session_idle_hours without use or session_max_hours in total.
    email_otp: bool = False
    session_idle_hours: int = 8
    session_max_hours: int = 24
    # Outgoing mail for sign-in codes. The password is read from backend/.env and never leaves the backend.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: str = "starttls"  # starttls | ssl | none (none only for a test server on this machine)
    smtp_user: str = ""
    smtp_password: str = field(default="", repr=False)
    mail_from: str = ""
    mail_from_name: str = "Meridian Intelligence"
    # Reverse proxy on this machine (Tailscale Funnel) whose X-Forwarded-For names the visitor, for per-address limits.
    trust_local_proxy: bool = False
    # The other process's database whose spending also counts against budget_usd (local app <-> friends app).
    peer_ledger: Path | None = None
    # Lock file that serialises reservations across both processes.
    spend_lock: Path = BACKEND_DIR / ".meridian-spend.lock"

    @property
    def ai_configured(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "meridian.sqlite3"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"


def load_settings() -> Settings:
    allowed = tuple(
        m.strip()
        for m in os.environ.get("MERIDIAN_MODELS", ",".join(MODEL_CATALOG)).split(",")
        if m.strip() in MODEL_CATALOG
    ) or tuple(MODEL_CATALOG)
    default_model = os.environ.get("MERIDIAN_DEFAULT_MODEL", "claude-haiku-5-5")
    if default_model not in allowed:
        default_model = allowed[0]
    effort = os.environ.get("MERIDIAN_EFFORT", "medium")
    if effort not in {"low", "medium", "high", "xhigh", "max"}:
        effort = "medium"
    data_dir = Path(os.environ.get("MERIDIAN_DATA_DIR", DEFAULT_DATA_DIR)).resolve()
    demo = _demo_requested()
    friends = _bool("MERIDIAN_FRIENDS_MODE", False)
    if demo and friends:
        raise RuntimeError("MERIDIAN_DEMO_MODE and MERIDIAN_FRIENDS_MODE cannot both be on.")
    if friends and data_dir == DEFAULT_DATA_DIR.resolve():
        raise RuntimeError("Friends mode needs its own MERIDIAN_DATA_DIR; friends' data never goes into backend/data.")
    if "MERIDIAN_PEER_LEDGER" in os.environ:
        peer = Path(os.environ["MERIDIAN_PEER_LEDGER"]).resolve() if os.environ["MERIDIAN_PEER_LEDGER"].strip() else None
    elif friends:
        peer = DEFAULT_DATA_DIR / "meridian.sqlite3"
    elif not demo:
        peer = BACKEND_DIR / "friends_data" / "meridian.sqlite3"
    else:
        peer = None
    # The local app is a development sandbox unless live AI is explicitly enabled: real team research happens in the
    # team workspace, so a local experiment can never make a paid request by accident.
    sandbox = not demo and not friends and not _bool("MERIDIAN_LOCAL_LIVE_AI", False)
    if demo:
        for k in SECRET_ENV:
            os.environ.pop(k, None)
        if data_dir == DEFAULT_DATA_DIR.resolve():
            raise RuntimeError("Demo mode needs its own MERIDIAN_DATA_DIR; it never runs on the original backend/data database.")
    return Settings(
        anthropic_api_key=None if demo or sandbox else (os.environ.get("ANTHROPIC_API_KEY") or None),
        default_model=default_model,
        allowed_models=allowed,
        effort=effort,
        max_output_tokens=max(1000, min(_int("MERIDIAN_MAX_OUTPUT_TOKENS", 24000), 128000)),
        request_timeout_s=_int("MERIDIAN_REQUEST_TIMEOUT_S", 600),
        # 0 = no automatic retries. A retried request can be billed twice, so retries are off by default.
        max_retries=0 if friends else max(0, min(_int("MERIDIAN_MAX_RETRIES", 0), 3)),
        allow_mock=False if demo or friends else (sandbox or _bool("MERIDIAN_ALLOW_MOCK", False)),
        # Overall budget shared by every Meridian process on this machine (the friends app counts against it too).
        budget_usd=max(0.0, _float("MERIDIAN_BUDGET_USD", 5.00)),
        max_cost_per_analysis_usd=(
            max(0.0, _float("MERIDIAN_FRIENDS_MAX_COST_PER_ANALYSIS_USD", 0.33)) if friends
            else max(0.0, _float("MERIDIAN_MAX_COST_PER_ANALYSIS_USD", 0.50))
        ),
        max_input_tokens=max(1000, _int("MERIDIAN_MAX_INPUT_TOKENS", 200_000)),
        prompt_cache=False if friends else _bool("MERIDIAN_PROMPT_CACHE", False),
        # schema = structured outputs (API-enforced JSON schema); prompt = JSON requested in the prompt and validated here.
        output_mode=os.environ.get("MERIDIAN_OUTPUT_MODE", "schema") if os.environ.get("MERIDIAN_OUTPUT_MODE", "schema") in {"schema", "prompt"} else "schema",
        data_dir=data_dir,
        max_file_mb=_int("MERIDIAN_MAX_FILE_MB", 40),
        max_sources_per_project=_int("MERIDIAN_MAX_SOURCES", 25),
        max_analysis_chars=_int("MERIDIAN_MAX_ANALYSIS_CHARS", 600_000),
        cors_origins=tuple(
            o.strip()
            for o in os.environ.get("MERIDIAN_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
            if o.strip() and not demo and not friends
        ),
        demo_mode=demo,
        friends_mode=friends,
        shared_budget_usd=max(0.0, _float("MERIDIAN_FRIENDS_BUDGET_USD", 1.00)),
        team_workspace=friends and _bool("MERIDIAN_TEAM_WORKSPACE", True),
        team_admins=tuple(e.strip().lower() for e in os.environ.get("MERIDIAN_TEAM_ADMINS", "").split(",") if e.strip()),
        max_project_words=max(1000, _int("MERIDIAN_MAX_PROJECT_WORDS", 1_000_000)),
        sandbox=sandbox,
        # The invite-only team app always uses the original single-pass analysis.
        # The demo is always single-pass. The team app is single-pass unless the modular workflow is explicitly enabled for it.
        analysis_mode="single" if demo or (friends and not _bool("MERIDIAN_TEAM_WORKFLOW", False)) else "workflow" if friends else
        (m if (m := os.environ.get("MERIDIAN_ANALYSIS_MODE", "").strip().lower()) in ("staged", "workflow") else "single"),
        team_workflow=friends and _bool("MERIDIAN_TEAM_WORKFLOW", False),
        # 0 = no limit on the number of analyses (the default): spending is bounded by the per-analysis cap, the shared team
        # budget and the overall safeguard. A positive value restores a per-member count.
        analyses_per_user=max(0, _int("MERIDIAN_FRIENDS_ANALYSES_PER_USER", 0)),
        max_projects_per_user=max(1, _int("MERIDIAN_FRIENDS_MAX_PROJECTS", 10)),
        # Team workspace: one shared storage quota for all members' documents; otherwise per member.
        max_storage_mb_per_user=max(1, _int("MERIDIAN_FRIENDS_MAX_STORAGE_MB", 1000 if _bool("MERIDIAN_TEAM_WORKSPACE", True) else 100)),
        session_hours=max(1, _int("MERIDIAN_FRIENDS_SESSION_HOURS", 72)),
        cookie_secure=_bool("MERIDIAN_COOKIE_SECURE", True),
        email_otp=friends and _bool("MERIDIAN_EMAIL_OTP", False),
        session_idle_hours=max(1, _int("MERIDIAN_SESSION_IDLE_HOURS", 8)),
        session_max_hours=max(1, _int("MERIDIAN_SESSION_MAX_HOURS", 24)),
        smtp_host=os.environ.get("MERIDIAN_SMTP_HOST", "").strip(),
        smtp_port=_int("MERIDIAN_SMTP_PORT", 587),
        smtp_security=os.environ.get("MERIDIAN_SMTP_SECURITY", "starttls").strip().lower(),
        smtp_user=os.environ.get("MERIDIAN_SMTP_USER", "").strip(),
        smtp_password="".join(os.environ.get("MERIDIAN_SMTP_PASSWORD", "").split()),  # Google shows app passwords in groups of four
        mail_from=os.environ.get("MERIDIAN_MAIL_FROM", "").strip(),
        mail_from_name=os.environ.get("MERIDIAN_MAIL_FROM_NAME", "Meridian Intelligence").strip(),
        trust_local_proxy=_bool("MERIDIAN_TRUST_LOCAL_PROXY", False),
        peer_ledger=peer,
        spend_lock=Path(os.environ.get("MERIDIAN_SPEND_LOCK", BACKEND_DIR / ".meridian-spend.lock")).resolve(),
    )


settings = load_settings()


def reload_settings() -> Settings:
    """Used by tests after changing environment variables."""
    global settings
    settings = load_settings()
    return settings
