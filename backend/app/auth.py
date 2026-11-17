"""Authentication for friends mode: invite codes bound to an email address, exchanged for a session cookie.

Team workspace (the default in friends mode): every signed-in member can read and work on every project; the
creator is kept for attribution only. Permanent deletion is limited to the workspace administrators.

Why not the tunnel: a protected Cloudflare Quick Tunnel checks the visitor's email inside cloudflared and strips the
credentials before forwarding, so the app receives no identity it can verify. Meridian Intelligence therefore never trusts an
email, name or identity header sent by the browser or the network. Identity comes only from:

- an invite code the owner creates locally (scripts/friends_admin.py) for one email address and sends privately to
  that person. Only its SHA-256 hash is stored; it can expire and be revoked.
- a session token (256 random bits) in an HttpOnly, Secure, SameSite=Strict cookie, also stored only as a hash.
- for state-changing requests, a CSRF token derived from the session token, sent in the X-CSRF-Token header.

Anything that cannot be verified is refused (fail closed).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import string
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from app import config, db

_log = logging.getLogger("meridian.auth")

COOKIE = "meridian_session"
CSRF_HEADER = "x-csrf-token"
EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")

# Invite codes carry 192 random bits, so guessing is not feasible; this only slows down noisy clients.
_FAILED_LIMIT = 20
_failed: list[float] = []
_failed_lock = threading.Lock()


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalise_email(email: str) -> str:
    e = (email or "").strip().lower()
    if not EMAIL.fullmatch(e):
        raise ValueError(f"'{email}' is not a single email address.")
    return e


def csrf_for(token: str) -> str:
    return _hash("csrf:" + token)


# ── Owner administration (run locally; never exposed over HTTP) ───────────────


def create_invite(email: str, name: str = "", days: int = 14, expires_at: datetime | None = None) -> str:
    """Creates the user if needed and returns a new invite code (shown once; only its hash is stored).
    `expires_at` (timezone-aware) sets an exact expiry instead of `days`; it is stored in UTC and enforced by redeem()."""
    email = normalise_email(email)
    if expires_at is not None and expires_at.tzinfo is None:
        raise ValueError("The invite expiry needs a time zone.")
    # Letters and digits only (~190 bits): chat apps cannot turn "_" pairs into italics or break the link at "-".
    code = "mrd_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
    now = _now()
    expiry = expires_at.astimezone(timezone.utc) if expires_at is not None else now + timedelta(days=days)
    if expires_at is not None and expiry <= now:
        raise ValueError("The invite expiry is in the past.")
    with db.connect() as conn:
        u = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        uid = u["id"] if u else f"u_{uuid.uuid4().hex[:12]}"
        if not u:
            conn.execute("INSERT INTO users (id, email, name, created_at) VALUES (?,?,?,?)", (uid, email, name.strip()[:80], _iso(now)))
        elif name:
            conn.execute("UPDATE users SET name=? WHERE id=?", (name.strip()[:80], uid))
        conn.execute("UPDATE users SET disabled_at=NULL WHERE id=?", (uid,))
        conn.execute(
            "INSERT INTO invites (id, user_id, code_hash, created_at, expires_at) VALUES (?,?,?,?,?)",
            (f"inv_{uuid.uuid4().hex[:12]}", uid, _hash(code), _iso(now), _iso(expiry)),
        )
    return code


def revoke_user(email: str) -> bool:
    """Disables the user, their invite codes and every session at once."""
    email = normalise_email(email)
    now = _iso(_now())
    with db.connect() as conn:
        u = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if not u:
            return False
        conn.execute("UPDATE users SET disabled_at=? WHERE id=?", (now, u["id"]))
        conn.execute("UPDATE invites SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now, u["id"]))
        conn.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now, u["id"]))
    return True


# ── Sign-in ───────────────────────────────────────────────────────────────────


def _rate_limited() -> bool:
    with _failed_lock:
        cutoff = time.monotonic() - 60
        _failed[:] = [t for t in _failed if t > cutoff]
        return len(_failed) >= _FAILED_LIMIT


def _note_failure() -> None:
    with _failed_lock:
        _failed.append(time.monotonic())


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def redeem(code: str) -> tuple[str, dict]:
    """Exchanges a valid invite code for a new session. Returns (session token, user).
    Not used with email sign-in: a personal link alone must never create a session then."""
    if config.settings.email_otp:
        raise AuthError(403, "Sign-in needs the code sent to your email.")
    if _rate_limited():
        raise AuthError(429, "Too many failed sign-in attempts. Wait a minute and try again.")
    # Pasted or typed codes: drop surrounding quotes/punctuation and undo a phone keyboard's capitalised "Mrd_".
    code = (code or "").strip().strip("\"'.,;:()<>").strip()
    if code[:4].lower() == "mrd_":
        code = "mrd_" + code[4:]
    now = _now()
    with db.connect() as conn:
        inv = db.row(conn.execute(
            """SELECT i.id, i.user_id, i.expires_at, i.revoked_at, u.disabled_at FROM invites i JOIN users u ON u.id = i.user_id
               WHERE i.code_hash=?""", (_hash(code),)
        ).fetchone()) if code else None
        if not inv or inv["revoked_at"] or inv["disabled_at"] or inv["expires_at"] <= _iso(now):
            _note_failure()
            raise AuthError(401, "This invite code is not valid. Ask the person who invited you for a new one.")
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO sessions (id, user_id, token_hash, created_at, expires_at) VALUES (?,?,?,?,?)",
            (f"s_{uuid.uuid4().hex[:12]}", inv["user_id"], _hash(token), _iso(now),
             _iso(now + timedelta(hours=config.settings.session_hours))),
        )
        conn.execute("UPDATE invites SET uses=uses+1, last_used_at=? WHERE id=?", (_iso(now), inv["id"]))
        user = dict(conn.execute("SELECT id, email, name FROM users WHERE id=?", (inv["user_id"],)).fetchone())
    return token, user


def user_for_token(token: str | None) -> dict | None:
    """The signed-in user for a session token, or None if it is missing, unknown, expired, revoked or disabled.
    With email sign-in, only sessions created by a verified email code count, and a session also ends after
    session_idle_hours without use. Each use (any request) renews the inactivity window; the maximum never moves."""
    if not token or len(token) > 200:
        return None
    s = config.settings
    now = _now()
    with db.connect() as conn:
        if not s.email_otp:
            r = conn.execute(
                """SELECT u.id, u.email, u.name FROM sessions s JOIN users u ON u.id = s.user_id
                   WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at > ? AND u.disabled_at IS NULL""",
                (_hash(token), _iso(now)),
            ).fetchone()
            return dict(r) if r else None
        r = conn.execute(
            """SELECT s.id AS sid, s.last_seen_at, s.created_at, u.id, u.email, u.name FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at > ? AND s.method='email_otp' AND u.disabled_at IS NULL""",
            (_hash(token), _iso(now)),
        ).fetchone()
        if not r:
            return None
        seen = datetime.fromisoformat(r["last_seen_at"] or r["created_at"])
        if now - seen >= timedelta(hours=s.session_idle_hours):
            conn.execute("UPDATE sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (_iso(now), r["sid"]))
            return None
        if now - seen >= timedelta(seconds=60):  # at most one write a minute per session
            conn.execute("UPDATE sessions SET last_seen_at=? WHERE id=?", (_iso(now), r["sid"]))
        return {"id": r["id"], "email": r["email"], "name": r["name"]}


def end_session(token: str) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL", (_iso(_now()), _hash(token)))


# ── Email sign-in (MERIDIAN_EMAIL_OTP) ────────────────────────────────────────
#
# 1. A personal link (/i/<invite code>) is checked and starts a pending sign-in: the browser gets a random token in an
#    HttpOnly cookie. Nothing is emailed yet, so link previews and scanners cannot trigger emails or use up limits.
# 2. The sign-in page asks for a code: a random 6-digit code is emailed to the address registered for that invite.
#    Only a hash bound to the browser's token is stored. Codes expire after 10 minutes and allow 5 tries.
# 3. The right code, entered from the same browser, is used once and creates the session.

PENDING_COOKIE = "meridian_signin"
CODE_MINUTES = 10
PENDING_MINUTES = 30
CODE_ATTEMPTS = 5
RESEND_SECONDS = 60
LIMITS = {
    # kind: (scope, window, maximum)
    "send_account_15m": ("account", timedelta(minutes=15), 3),
    "send_account_day": ("account", timedelta(days=1), 10),
    "send_ip_hour": ("ip", timedelta(hours=1), 10),
    "send_all_day": ("all", timedelta(days=1), 200),  # far below the mail provider's daily limit
    "wrong_account_hour": ("account", timedelta(hours=1), 10),
    "wrong_ip_hour": ("ip", timedelta(hours=1), 30),
    "badlink_ip_hour": ("ip", timedelta(hours=1), 20),
    # Failed sends (mail provider unreachable) do not use up the code allowance above; this only stops hammering.
    "sendfail_account_15m": ("account", timedelta(minutes=15), 6),
    "sendfail_ip_hour": ("ip", timedelta(hours=1), 30),
}


def ip_key(ip: str | None) -> str:
    return _hash("ip:" + (ip or "unknown"))


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}{'•' * max(3, min(len(local) - 1, 6))}@{domain}"


def _events(conn, kind: str, since: datetime, user_id: str | None = None, ip: str | None = None) -> int:
    q, args = "SELECT COUNT(*) FROM auth_events WHERE kind=? AND at>?", [kind, _iso(since)]
    if user_id is not None:
        q, args = q + " AND user_id=?", args + [user_id]
    if ip is not None:
        q, args = q + " AND ip_hash=?", args + [ip]
    return conn.execute(q, args).fetchone()[0]


def _over(conn, limit: str, now: datetime, user_id: str | None = None, ip: str | None = None) -> bool:
    scope, window, maximum = LIMITS[limit]
    kind = limit.split("_")[0]
    return _events(conn, kind, now - window, user_id if scope == "account" else None, ip if scope == "ip" else None) >= maximum


def _event(conn, kind: str, now: datetime, user_id: str | None, ip: str | None) -> None:
    conn.execute("INSERT INTO auth_events (kind, user_id, ip_hash, at) VALUES (?,?,?,?)", (kind, user_id, ip, _iso(now)))
    conn.execute("DELETE FROM auth_events WHERE at<?", (_iso(now - timedelta(days=2)),))


def _code_hash(pending_token: str, code: str) -> str:
    return _hash(f"otp:{pending_token}:{code}")


def start_sign_in(code: str, ip: str | None, current: str | None = None) -> str:
    """Checks a personal invite code and starts a pending email sign-in. Returns the browser's pending token.
    `current`: the pending token this browser already holds. If it belongs to a still-usable sign-in for the same invite, it
    is kept, so re-opening the link (for example after switching to the email app) does not void a code already emailed."""
    ipk = ip_key(ip)
    code = (code or "").strip().strip("\"'.,;:()<>").strip()
    if code[:4].lower() == "mrd_":
        code = "mrd_" + code[4:]
    now = _now()
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if _rate_limited() or _over(conn, "badlink_ip_hour", now, ip=ipk):
            raise AuthError(429, "Too many sign-in attempts. Wait a while and try again.")
        inv = db.row(conn.execute(
            """SELECT i.id, i.user_id, i.expires_at, i.revoked_at, u.disabled_at FROM invites i JOIN users u ON u.id = i.user_id
               WHERE i.code_hash=?""", (_hash(code),)
        ).fetchone()) if code else None
        if not inv or inv["revoked_at"] or inv["disabled_at"] or inv["expires_at"] <= _iso(now):
            _note_failure()
            _event(conn, "badlink", now, None, ipk)
            conn.commit()
            raise AuthError(401, "This invite code is not valid. Ask the person who invited you for a new one.")
        existing = _challenge(conn, current, now)
        if existing and existing["invite_id"] == inv["id"]:
            return current  # type: ignore[return-value]
        pending = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO login_challenges (id, user_id, invite_id, pending_hash, created_at, expires_at) VALUES (?,?,?,?,?,?)",
            (f"lc_{uuid.uuid4().hex[:12]}", inv["user_id"], inv["id"], _hash(pending), _iso(now), _iso(now + timedelta(minutes=PENDING_MINUTES))),
        )
    return pending


def _challenge(conn, pending: str | None, now: datetime) -> dict | None:
    """The pending sign-in for this browser, if it is still usable (and its invite and user still are)."""
    if not pending or len(pending) > 200:
        return None
    return db.row(conn.execute(
        """SELECT c.*, u.email, u.name FROM login_challenges c JOIN users u ON u.id = c.user_id JOIN invites i ON i.id = c.invite_id
           WHERE c.pending_hash=? AND c.consumed_at IS NULL AND c.expires_at>? AND u.disabled_at IS NULL
             AND i.revoked_at IS NULL AND i.expires_at>?""",
        (_hash(pending), _iso(now), _iso(now)),
    ).fetchone())


def pending_status(pending: str | None) -> dict | None:
    """What the sign-in page shows: where the code goes (masked), whether one is active, tries and resend wait."""
    now = _now()
    with db.connect() as conn:
        c = _challenge(conn, pending, now)
    if not c:
        return None
    active = bool(c["code_hash"]) and c["code_expires_at"] > _iso(now)
    wait = 0
    if c["sent_at"]:
        wait = max(0, RESEND_SECONDS - int((now - datetime.fromisoformat(c["sent_at"])).total_seconds()))
    return {"email": mask_email(c["email"]), "codeSent": active, "codeExpiresAt": c["code_expires_at"] if active else None,
            "attemptsLeft": CODE_ATTEMPTS - c["attempts"] if active else CODE_ATTEMPTS, "resendInSeconds": wait}


def send_code(pending: str | None, ip: str | None) -> dict:
    """Emails a new code for this pending sign-in (replacing any earlier one), within the rate limits.
    If the email cannot be sent, the new code is withdrawn and no one can sign in with it."""
    from app import mailer

    ipk = ip_key(ip)
    now = _now()
    code = f"{secrets.randbelow(1_000_000):06d}"
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        c = _challenge(conn, pending, now)
        if not c:
            raise AuthError(401, "This sign-in has expired. Open your personal Meridian Intelligence link again.")
        if c["sent_at"] and now - datetime.fromisoformat(c["sent_at"]) < timedelta(seconds=RESEND_SECONDS):
            raise AuthError(429, "A code was sent less than a minute ago. Check your inbox (and spam folder) before asking for another.")
        if _over(conn, "send_account_15m", now, user_id=c["user_id"]) or _over(conn, "send_account_day", now, user_id=c["user_id"]):
            raise AuthError(429, "Too many codes were requested for this account. Wait 15 minutes and try again.")
        if _over(conn, "send_ip_hour", now, ip=ipk) or _over(conn, "send_all_day", now):
            raise AuthError(429, "Too many codes were requested. Wait a while and try again.")
        if _over(conn, "sendfail_account_15m", now, user_id=c["user_id"]) or _over(conn, "sendfail_ip_hour", now, ip=ipk):
            raise AuthError(503, "Meridian Intelligence could not send your sign-in code right now. Please try again in a few minutes.")
        expires = now + timedelta(minutes=CODE_MINUTES)
        conn.execute(
            "UPDATE login_challenges SET code_hash=?, code_expires_at=?, sent_at=?, attempts=0, expires_at=? WHERE id=?",
            (_code_hash(pending, code), _iso(expires), _iso(now), _iso(max(expires, datetime.fromisoformat(c["expires_at"]))), c["id"]),
        )
        _event(conn, "send", now, c["user_id"], ipk)
        event_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        to, name, cid, uid = c["email"], c["name"], c["id"], c["user_id"]
    try:
        mailer.send_sign_in_code(to, name, code)
    except mailer.MailError as e:
        # The type of failure only (never the address or the code), so an outage can be diagnosed from the log.
        _log.warning("Sign-in code email not sent: %s", type(e.__cause__).__name__ if e.__cause__ else str(e))
        with db.connect() as conn:  # fail closed: the unsent code can never be used, and it does not use up the allowance
            conn.execute("UPDATE login_challenges SET code_hash=NULL, code_expires_at=NULL, sent_at=NULL WHERE id=?", (cid,))
            conn.execute("DELETE FROM auth_events WHERE id=?", (event_id,))
            _event(conn, "sendfail", _now(), uid, ipk)
        raise AuthError(503, "Meridian Intelligence could not send your sign-in code right now. Please try again in a few minutes.") from e
    return pending_status(pending) or {}


def verify_code(pending: str | None, code: str, ip: str | None) -> tuple[str, dict]:
    """Checks a 6-digit code against this browser's pending sign-in. The right code is used once and creates a session."""
    ipk = ip_key(ip)
    now = _now()
    entered = re.sub(r"\s", "", code or "")
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        c = _challenge(conn, pending, now)
        if not c:
            raise AuthError(401, "This sign-in has expired. Open your personal Meridian Intelligence link again.")
        if _over(conn, "wrong_account_hour", now, user_id=c["user_id"]) or _over(conn, "wrong_ip_hour", now, ip=ipk):
            raise AuthError(429, "Too many incorrect codes. Wait an hour, or contact the workspace owner.")
        if not c["code_hash"] or c["code_expires_at"] <= _iso(now):
            raise AuthError(410, "This code has expired or was replaced. Ask for a new code.")
        attempts = c["attempts"] + 1
        if not re.fullmatch(r"\d{6}", entered) or not hmac.compare_digest(_code_hash(pending, entered), c["code_hash"]):
            _event(conn, "wrong", now, c["user_id"], ipk)
            if attempts >= CODE_ATTEMPTS:  # the code is withdrawn; a new one must be requested
                conn.execute("UPDATE login_challenges SET attempts=?, code_hash=NULL, code_expires_at=NULL WHERE id=?", (attempts, c["id"]))
                conn.commit()
                raise AuthError(410, "Too many incorrect tries for this code. Ask for a new code.")
            conn.execute("UPDATE login_challenges SET attempts=? WHERE id=?", (attempts, c["id"]))
            conn.commit()
            left = CODE_ATTEMPTS - attempts
            raise AuthError(401, f"That code is not correct. Use the code from the most recent email. {left} {'try' if left == 1 else 'tries'} left.")
        conn.execute("UPDATE login_challenges SET consumed_at=?, code_hash=NULL WHERE id=?", (_iso(now), c["id"]))
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO sessions (id, user_id, token_hash, created_at, expires_at, method, last_seen_at) VALUES (?,?,?,?,?,?,?)",
            (f"s_{uuid.uuid4().hex[:12]}", c["user_id"], _hash(token), _iso(now),
             _iso(now + timedelta(hours=config.settings.session_max_hours)), "email_otp", _iso(now)),
        )
        conn.execute("UPDATE invites SET uses=uses+1, last_used_at=? WHERE id=?", (_iso(now), c["invite_id"]))
        user = {"id": c["user_id"], "email": c["email"], "name": c["name"]}
    return token, user


def csrf_ok(token: str, header: str | None) -> bool:
    return bool(header) and hmac.compare_digest(csrf_for(token), header)


# ── Ownership ─────────────────────────────────────────────────────────────────


def display_name(user: dict | None) -> str:
    """How a member is credited on projects, questions and review decisions (set by the server, never by the browser)."""
    if not user:
        return ""
    return (user.get("name") or "").strip() or user.get("email", "")


def is_admin(user: dict | None) -> bool:
    return bool(user) and user.get("email", "").lower() in config.settings.team_admins


def can_access_project(user_id: str, project_id: str) -> bool:
    """Team workspace: every signed-in member works on every project. Otherwise only the project's owner."""
    if config.settings.team_workspace:
        with db.connect() as conn:
            return conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is not None
    return owns_project(user_id, project_id)


def can_access_run(user_id: str, run_id: str) -> bool:
    if config.settings.team_workspace:
        with db.connect() as conn:
            return conn.execute("SELECT 1 FROM runs r JOIN projects p ON p.id = r.project_id WHERE r.id=?", (run_id,)).fetchone() is not None
    return owns_run(user_id, run_id)


def owns_project(user_id: str, project_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM projects WHERE id=? AND owner_id=?", (project_id, user_id)).fetchone() is not None


def owns_run(user_id: str, run_id: str) -> bool:
    with db.connect() as conn:
        return conn.execute(
            "SELECT 1 FROM runs r JOIN projects p ON p.id = r.project_id WHERE r.id=? AND p.owner_id=?", (run_id, user_id)
        ).fetchone() is not None


def current_user_id(request) -> str | None:
    """The authenticated user set by the friends-mode middleware (None outside friends mode)."""
    user = getattr(request.state, "user", None)
    return user["id"] if user else None
