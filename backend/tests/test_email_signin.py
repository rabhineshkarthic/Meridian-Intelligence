"""Email sign-in (MERIDIAN_EMAIL_OTP): personal link + 6-digit code sent to the invited address.
Mail is captured in-process; nothing is sent. Each test starts from the friends-mode fixture (three invited users)."""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from tests.test_friends_mode import client, env, fake  # noqa: F401  (fixtures)

QUESTION = "How is competition in Nordic and German heat pumps changing?"


@pytest.fixture
def otp(env, monkeypatch):
    from app import config, mailer

    monkeypatch.setenv("MERIDIAN_EMAIL_OTP", "true")
    monkeypatch.setenv("MERIDIAN_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("MERIDIAN_SMTP_SECURITY", "none")
    monkeypatch.setenv("MERIDIAN_MAIL_FROM", "owner@example.com")
    config.reload_settings()
    sent: list[dict] = []
    state = {"fail": False}

    def capture(to, name, code):
        state["attempts"] = state.get("attempts", 0) + 1
        if state["fail"]:
            raise mailer.MailError("simulated outage")
        sent.append({"to": to, "name": name, "code": code})

    monkeypatch.setattr(mailer, "send_sign_in_code", capture)
    return {**env, "sent": sent, "mail": state}


def _db():
    from app import config

    c = sqlite3.connect(config.settings.db_path)
    c.row_factory = sqlite3.Row
    return c


def open_link(c, code):
    return c.get(f"/i/{code}", follow_redirects=False)


def sign_in(otp, name="alice"):
    """The whole browser flow: link → code by email → enter code. Returns the signed-in client."""
    c = client()
    assert open_link(c, otp["codes"][name]).status_code == 303
    assert c.post("/api/auth/send-code").status_code == 200
    r = c.post("/api/auth/verify", json={"code": otp["sent"][-1]["code"]})
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf"]
    return c


# ── The link alone never signs in ─────────────────────────────────────────────


def test_link_starts_sign_in_but_grants_nothing(otp):
    c = client()
    r = open_link(c, otp["codes"]["alice"])
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert "meridian_session" not in c.cookies and "meridian_signin" in c.cookies
    assert c.get("/api/projects").status_code == 401
    me = c.get("/api/auth/me").json()
    assert me["authenticated"] is False and me["signIn"] == "email" and me["pending"]["email"].endswith("@example.com")
    assert me["pending"]["email"] != "alice@example.com" and not me["pending"]["codeSent"]
    assert otp["sent"] == []  # opening the link (or a link preview) sends nothing


def test_old_redeem_path_cannot_bypass_email(otp):
    c = client()
    r = c.post("/api/auth/redeem", json={"code": otp["codes"]["alice"]})
    assert r.status_code == 200 and r.json()["authenticated"] is False and r.json()["pending"]
    assert "meridian_session" not in c.cookies and c.get("/api/projects").status_code == 401
    from app import auth

    with pytest.raises(auth.AuthError):
        auth.redeem(otp["codes"]["alice"])


def test_sessions_created_without_email_are_refused(otp):
    from app import auth, db

    token = "legacy-token-" + "x" * 30
    with db.connect() as conn:
        uid = conn.execute("SELECT id FROM users WHERE email='alice@example.com'").fetchone()[0]
        conn.execute("INSERT INTO sessions (id, user_id, token_hash, created_at, expires_at) VALUES ('s_old', ?, ?, ?, '2099-01-01T00:00:00+00:00')",
                     (uid, auth._hash(token), "2026-11-05T00:00:00+00:00"))
    c = client()
    c.cookies.set("meridian_session", token)
    assert c.get("/api/projects").status_code == 401


# ── Code binding, single use, expiry ──────────────────────────────────────────


def test_code_goes_to_the_invited_address_and_signs_in_once(otp):
    c = client()
    open_link(c, otp["codes"]["bob"])
    c.post("/api/auth/send-code")
    mail = otp["sent"][-1]
    assert mail["to"] == "bob@example.com" and re.fullmatch(r"\d{6}", mail["code"])
    with _db() as d:  # only a hash is stored
        row = dict(d.execute("SELECT * FROM login_challenges ORDER BY created_at DESC LIMIT 1").fetchone())
    assert mail["code"] not in " ".join(str(v) for v in row.values())
    r = c.post("/api/auth/verify", json={"code": mail["code"]})
    assert r.status_code == 200 and r.json()["user"]["email"] == "bob@example.com"
    assert "meridian_session" in c.cookies and "meridian_signin" not in c.cookies
    assert c.get("/api/projects").status_code == 200
    # Replay: the same code cannot be used again, from this or any browser.
    again = client()
    again.cookies.set("meridian_signin", "anything")
    assert again.post("/api/auth/verify", json={"code": mail["code"]}).status_code == 401


def test_code_only_works_in_the_browser_that_opened_the_link(otp):
    owner, attacker = client(), client()
    open_link(owner, otp["codes"]["alice"])
    owner.post("/api/auth/send-code")
    code = otp["sent"][-1]["code"]
    open_link(attacker, otp["codes"]["bob"])  # a different pending sign-in, with its own code
    assert attacker.post("/api/auth/verify", json={"code": code}).status_code == 410  # no code requested there yet
    attacker.post("/api/auth/send-code")
    if otp["sent"][-1]["code"] != code:
        assert attacker.post("/api/auth/verify", json={"code": code}).status_code == 401
    assert client().post("/api/auth/verify", json={"code": code}).status_code == 401  # no pending sign-in at all
    assert owner.post("/api/auth/verify", json={"code": code}).status_code == 200


def test_reopening_the_link_in_the_same_browser_keeps_the_emailed_code(otp):
    c = client()
    open_link(c, otp["codes"]["alice"])
    c.post("/api/auth/send-code")
    code = otp["sent"][-1]["code"]
    pending = c.cookies.get("meridian_signin")
    assert open_link(c, otp["codes"]["alice"]).status_code == 303  # e.g. back from the email app
    assert c.cookies.get("meridian_signin") == pending and len(otp["sent"]) == 1
    with _db() as d:
        assert d.execute("SELECT COUNT(*) FROM login_challenges").fetchone()[0] == 1
    # Another member's link in the same browser starts a separate sign-in; Alice's code does not open Bob's account.
    open_link(c, otp["codes"]["bob"])
    assert c.cookies.get("meridian_signin") != pending
    assert c.post("/api/auth/verify", json={"code": code}).status_code == 410
    # A forged or stale pending cookie is never reused.
    other = client()
    other.cookies.set("meridian_signin", "forged")
    issued = open_link(other, otp["codes"]["alice"]).cookies.get("meridian_signin")
    assert issued and issued not in ("forged", pending)
    assert other.post("/api/auth/verify", json={"code": code}).status_code == 410


def test_wrong_codes_limited_then_code_withdrawn(otp):
    c = client()
    open_link(c, otp["codes"]["alice"])
    c.post("/api/auth/send-code")
    right = otp["sent"][-1]["code"]
    wrong = f"{(int(right) + 1) % 1_000_000:06d}"
    for left in (4, 3, 2, 1):
        r = c.post("/api/auth/verify", json={"code": wrong})
        assert r.status_code == 401 and f"{left} tr" in r.json()["detail"]
    assert c.post("/api/auth/verify", json={"code": wrong}).status_code == 410
    assert c.post("/api/auth/verify", json={"code": right}).status_code == 410  # withdrawn after 5 tries
    assert c.post("/api/auth/verify", json={"code": "12ab56"}).status_code == 410


def test_expired_code_is_refused(otp):
    c = client()
    open_link(c, otp["codes"]["alice"])
    c.post("/api/auth/send-code")
    code = otp["sent"][-1]["code"]
    with _db() as d:
        d.execute("UPDATE login_challenges SET code_expires_at='2020-01-01T00:00:00+00:00'")
    r = c.post("/api/auth/verify", json={"code": code})
    assert r.status_code == 410 and "expired" in r.json()["detail"]


def test_new_code_replaces_the_old_one(otp):
    from app import auth

    c = client()
    open_link(c, otp["codes"]["alice"])
    c.post("/api/auth/send-code")
    first = otp["sent"][-1]["code"]
    assert c.post("/api/auth/send-code").status_code == 429  # resend cooldown
    with _db() as d:
        d.execute("UPDATE login_challenges SET sent_at='2020-01-01T00:00:00+00:00'")
    assert c.post("/api/auth/send-code").status_code == 200
    second = otp["sent"][-1]["code"]
    if first != second:
        assert c.post("/api/auth/verify", json={"code": first}).status_code == 401
    assert c.post("/api/auth/verify", json={"code": second}).status_code == 200
    assert auth.CODE_MINUTES == 10


# ── Rate limits ───────────────────────────────────────────────────────────────


def test_per_account_and_per_address_send_limits(otp):
    from app import auth

    c = client()
    open_link(c, otp["codes"]["alice"])
    for _ in range(3):
        assert c.post("/api/auth/send-code").status_code == 200
        with _db() as d:
            d.execute("UPDATE login_challenges SET sent_at='2020-01-01T00:00:00+00:00'")
    r = c.post("/api/auth/send-code")
    assert r.status_code == 429 and "this account" in r.json()["detail"]
    # Per address: ten code emails an hour from one address, across accounts.
    with _db() as d:
        d.execute("DELETE FROM auth_events")
        for i in range(10):
            d.execute("INSERT INTO auth_events (kind, user_id, ip_hash, at) VALUES ('send', ?, ?, ?)",
                      (f"u{i}", auth.ip_key("testclient"), datetime.now(timezone.utc).isoformat()))
    b = client()
    open_link(b, otp["codes"]["bob"])
    assert b.post("/api/auth/send-code").status_code == 429
    assert len(otp["sent"]) == 3


def test_wrong_code_limit_per_account(otp):
    c = client()
    open_link(c, otp["codes"]["alice"])
    for _ in range(2):  # two codes x 5 wrong tries = 10 wrong codes this hour
        with _db() as d:
            d.execute("UPDATE login_challenges SET sent_at='2020-01-01T00:00:00+00:00'")
        c.post("/api/auth/send-code")
        for _ in range(5):
            c.post("/api/auth/verify", json={"code": "000000" if otp["sent"][-1]["code"] != "000000" else "111111"})
    with _db() as d:
        d.execute("UPDATE login_challenges SET sent_at='2020-01-01T00:00:00+00:00'")
    c.post("/api/auth/send-code")
    r = c.post("/api/auth/verify", json={"code": otp["sent"][-1]["code"]})
    assert r.status_code == 429  # even the right code is refused while the account is locked


def test_invalid_links_are_rejected_and_limited(otp):
    c = client()
    r = open_link(c, "mrd_not_a_real_code_123456789")
    assert r.status_code == 303 and r.headers["location"] == "/?signin=invalid" and "meridian_signin" not in c.cookies
    assert c.post("/api/auth/send-code").status_code == 401


def test_forwarded_address_is_trusted_only_from_the_local_proxy(otp, monkeypatch):
    from types import SimpleNamespace

    from app import config
    from app.main import client_ip

    req = lambda host, xff: SimpleNamespace(client=SimpleNamespace(host=host), headers={"x-forwarded-for": xff})  # noqa: E731
    assert client_ip(req("127.0.0.1", "203.0.113.9")) == "127.0.0.1"  # not trusted unless enabled
    monkeypatch.setenv("MERIDIAN_TRUST_LOCAL_PROXY", "true")
    config.reload_settings()
    assert client_ip(req("127.0.0.1", "198.51.100.1, 203.0.113.9")) == "203.0.113.9"
    assert client_ip(req("203.0.113.50", "198.51.100.1")) == "203.0.113.50"  # a remote client cannot claim an address


# ── Email outage fails closed ─────────────────────────────────────────────────


def test_mail_outage_never_signs_anyone_in(otp):
    c = client()
    open_link(c, otp["codes"]["alice"])
    otp["mail"]["fail"] = True
    r = c.post("/api/auth/send-code")
    assert r.status_code == 503 and "could not send" in r.json()["detail"]
    with _db() as d:
        assert d.execute("SELECT code_hash FROM login_challenges").fetchone()[0] is None
    for guess in ("000000", "123456"):
        assert c.post("/api/auth/verify", json={"code": guess}).status_code == 410
    assert "meridian_session" not in c.cookies and c.get("/api/projects").status_code == 401


def test_failed_sends_do_not_use_up_the_code_allowance(otp, caplog):
    c = client()
    open_link(c, otp["codes"]["alice"])
    otp["mail"]["fail"] = True
    for _ in range(5):  # an outage: five failed attempts in a row
        assert c.post("/api/auth/send-code").status_code == 503
    assert "Sign-in code email not sent" in caplog.text and "alice@example.com" not in caplog.text
    otp["mail"]["fail"] = False  # provider back: the member can still get a code at once
    r = c.post("/api/auth/send-code")
    assert r.status_code == 200, r.text
    assert c.post("/api/auth/verify", json={"code": otp["sent"][-1]["code"]}).status_code == 200
    # Hammering during an outage is still capped (separately from the code allowance).
    b = client()
    open_link(b, otp["codes"]["bob"])
    otp["mail"]["fail"] = True
    before = otp["mail"]["attempts"]
    codes = [b.post("/api/auth/send-code").status_code for _ in range(8)]
    assert codes == [503] * 8 and otp["mail"]["attempts"] - before == 6  # the 7th and 8th never reach the provider


def test_unconfigured_mail_fails_closed(otp, monkeypatch):
    import importlib

    from app import config, mailer

    real = importlib.reload(mailer)  # the module without the test capture
    monkeypatch.setenv("MERIDIAN_SMTP_HOST", "")
    config.reload_settings()
    assert not real.configured()
    with pytest.raises(real.MailError):
        real.send_sign_in_code("a@example.com", "A", "123456")
    monkeypatch.setenv("MERIDIAN_SMTP_HOST", "smtp.example.com")
    config.reload_settings()
    with pytest.raises(real.MailError, match="Unencrypted"):
        real.send_sign_in_code("a@example.com", "A", "123456")


# ── Sessions: persistence, inactivity and maximum ─────────────────────────────


def test_session_persists_across_pages_refreshes_and_tabs(otp):
    c = sign_in(otp)
    pid = c.post("/api/projects", json={"name": "Session test", "question": QUESTION}).json()["id"]
    for _ in range(30):
        for path in ("/api/auth/me", "/api/projects", f"/api/projects/{pid}", "/api/config", "/api/me/allowance"):
            assert c.get(path).status_code == 200
    second_tab = client()
    second_tab.cookies.set("meridian_session", c.cookies.get("meridian_session"))
    assert second_tab.get("/api/auth/me").json()["authenticated"] is True
    assert len(otp["sent"]) == 1  # one code for the whole session


def test_inactivity_and_maximum_lifetime(otp):
    c = sign_in(otp)
    with _db() as d:  # used 7 hours ago: still valid, and the use renews the window
        d.execute("UPDATE sessions SET last_seen_at=?", ((datetime.now(timezone.utc) - timedelta(hours=7)).isoformat(),))
    assert c.get("/api/projects").status_code == 200
    with _db() as d:
        seen = datetime.fromisoformat(d.execute("SELECT last_seen_at FROM sessions").fetchone()[0])
    assert datetime.now(timezone.utc) - seen < timedelta(minutes=1)
    with _db() as d:  # 8 hours without use: ended
        d.execute("UPDATE sessions SET last_seen_at=?", ((datetime.now(timezone.utc) - timedelta(hours=8, minutes=1)).isoformat(),))
    r = c.get("/api/projects")
    assert r.status_code == 401 and r.json()["auth"] == "required"
    c = sign_in(otp)
    with _db() as d:  # active, but past the 24-hour maximum
        d.execute("UPDATE sessions SET expires_at=? WHERE revoked_at IS NULL", ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),))
    assert c.get("/api/projects").status_code == 401
    with _db() as d:
        created, expires = d.execute("SELECT created_at, expires_at FROM sessions ORDER BY created_at DESC LIMIT 1").fetchone()
    assert c.cookies.get("meridian_session")
    from app import config

    assert config.settings.session_max_hours == 24 and config.settings.session_idle_hours == 8


def test_logout_ends_the_session(otp):
    c = sign_in(otp)
    token = c.cookies.get("meridian_session")
    assert c.post("/api/auth/logout").status_code == 200
    stale = client()
    stale.cookies.set("meridian_session", token)
    assert stale.get("/api/projects").status_code == 401


def test_disabled_member_cannot_finish_sign_in(otp):
    from app import auth

    c = client()
    open_link(c, otp["codes"]["alice"])
    c.post("/api/auth/send-code")
    auth.revoke_user("alice@example.com")
    assert c.post("/api/auth/verify", json={"code": otp["sent"][-1]["code"]}).status_code == 401


# ── Every protected route still needs a session (and CSRF for changes) ────────


def test_every_api_route_requires_a_verified_session(otp):
    c = client()
    open_link(c, otp["codes"]["alice"])  # a pending sign-in grants nothing
    c.post("/api/auth/send-code")
    routes = [("GET", "/api/projects"), ("GET", "/api/config"), ("GET", "/api/me/allowance"), ("GET", "/api/projects/p_x"),
              ("GET", "/api/projects/p_x/sources/D1"), ("GET", "/api/runs/run_x"), ("POST", "/api/projects"),
              ("POST", "/api/projects/p_x/analysis"), ("POST", "/api/projects/p_x/analysis/estimate"), ("POST", "/api/projects/p_x/sources"),
              ("PUT", "/api/projects/p_x/reviews/F1"), ("DELETE", "/api/projects/p_x"), ("GET", "/api/usage"), ("POST", "/api/ai/check"),
              ("POST", "/api/auth/logout")]
    for method, path in routes:
        r = c.request(method, path, json={})
        assert r.status_code == 401, (method, path, r.status_code)
    assert client().get("/library").status_code == 404  # only the gateway serves pages, and it serves no data


def test_csrf_still_required_after_email_sign_in(otp):
    c = sign_in(otp)
    del c.headers["X-CSRF-Token"]
    assert c.post("/api/projects", json={"name": "x", "question": QUESTION}).status_code == 403
    cross = c.post("/api/auth/verify", json={"code": "123456"}, headers={"Origin": "https://evil.example"})
    assert cross.status_code == 403


def test_secrets_never_reach_the_logs(otp, caplog):
    caplog.set_level(logging.DEBUG)
    c = sign_in(otp)
    code, invite = otp["sent"][-1]["code"], otp["codes"]["alice"]
    token = c.cookies.get("meridian_session")
    # Server-side records only (the test client's own request log naturally shows the URLs it called).
    logged = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert code not in logged and invite not in logged and token not in logged


def test_invite_expiry_is_still_enforced(otp):
    with _db() as d:
        d.execute("UPDATE invites SET expires_at='2020-01-01T00:00:00+00:00'")
    c = client()
    assert open_link(c, otp["codes"]["alice"]).headers["location"] == "/?signin=invalid"


def test_link_mode_unchanged_when_email_sign_in_is_off(env):
    from app import config

    assert config.settings.email_otp is False
    c = client()
    r = c.get(f"/i/{env['codes']['alice']}", follow_redirects=False)
    assert r.status_code == 303 and "meridian_session" in c.cookies
