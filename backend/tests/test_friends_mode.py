"""Invite-only friends mode, tested offline with three simulated users and a fake Anthropic HTTP server.

Covers authentication (no forged identity), per-user isolation, the five-analysis allowance (including concurrent
attempts), the shared $1 budget, the overall budget shared with the owner's local app, failure settlement and secrets."""
from __future__ import annotations

import hashlib
import sqlite3
import threading
import time

import pytest
from fastapi.testclient import TestClient

from tests.conftest import SAMPLE_DOCS, SAMPLES, wait_for_run
from tests.fake_anthropic import FakeAnthropic

FAKE_KEY = "sk-ant-api03-FAKEKEYFORTESTS-" + "z" * 77
QUESTION = "How is competition in Nordic and German heat pumps changing?"


@pytest.fixture
def fake():
    f = FakeAnthropic()
    yield f
    f.close()


def _owner_db(path, spent: float = 0.0):
    """A stand-in for the owner's local database: only its spending ledger matters here."""
    from app import db

    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(db.SCHEMA)
    if spent:
        conn.execute("INSERT INTO spend_ledger (id, model, status, reserved_usd, amount_usd, created_at, updated_at) VALUES ('sp_owner','claude-haiku-5-5','recorded',?,?,'t','t')",
                     (spent, spent))
    conn.commit()
    conn.close()


def private_mode(monkeypatch):
    """The pre-team behaviour (each friend sees only their own projects), kept as the rollback switch."""
    from app import config

    monkeypatch.setenv("MERIDIAN_TEAM_WORKSPACE", "false")
    config.reload_settings()


@pytest.fixture
def env(tmp_path, monkeypatch, fake):
    owner = tmp_path / "owner" / "meridian.sqlite3"
    _owner_db(owner, spent=0.02)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", fake.url)
    monkeypatch.setenv("MERIDIAN_FRIENDS_MODE", "true")
    monkeypatch.setenv("MERIDIAN_DATA_DIR", str(tmp_path / "friends"))
    monkeypatch.setenv("MERIDIAN_PEER_LEDGER", str(owner))
    for k in ("MERIDIAN_FRIENDS_BUDGET_USD", "MERIDIAN_FRIENDS_ANALYSES_PER_USER", "MERIDIAN_FRIENDS_MAX_COST_PER_ANALYSIS_USD"):
        monkeypatch.delenv(k, raising=False)
    # These tests exercise the optional per-member count (off by default); test_no_count_limit_by_default covers the default.
    monkeypatch.setenv("MERIDIAN_FRIENDS_ANALYSES_PER_USER", "5")
    from app import auth, config

    config.reload_settings()
    codes = {name: auth.create_invite(f"{name}@example.com", name.title()) for name in ("alice", "bob", "carol")}
    digest = hashlib.sha256(owner.read_bytes()).hexdigest()
    yield {"codes": codes, "owner": owner, "owner_digest": digest, "fake": fake, "tmp": tmp_path}
    assert hashlib.sha256(owner.read_bytes()).hexdigest() == digest, "the owner's database must never be written"


def client() -> TestClient:
    from app.main import app

    return TestClient(app, base_url="https://meridian.test")


def login(code: str) -> TestClient:
    c = client()
    r = c.post("/api/auth/redeem", json={"code": code})
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf"]
    return c


def new_project(c: TestClient, name: str = "Heat pumps") -> tuple[str, list[str]]:
    pid = c.post("/api/projects", json={"name": name, "question": QUESTION, "allowDuplicateName": True}).json()["id"]
    files = [("files", (n, (SAMPLES / n).read_bytes(), "application/octet-stream")) for n in SAMPLE_DOCS]
    ids = [s["id"] for s in c.post(f"/api/projects/{pid}/sources", files=files).json()["accepted"]]
    assert len(ids) == 3
    return pid, ids


def start(c: TestClient, pid: str, ids: list[str], force: bool = False, question: str = QUESTION):
    est = c.post(f"/api/projects/{pid}/analysis/estimate", json={"question": question, "sourceIds": ids}).json()
    return c.post(f"/api/projects/{pid}/analysis", json={"question": question, "questionId": "RQ1", "sourceIds": ids,
                                                         "confirmedMaxCostUsd": est["maxCostUsd"], "force": force})


def run_ok(c: TestClient, pid: str, ids: list[str], **kw) -> dict:
    r = start(c, pid, ids, **kw)
    assert r.status_code == 202, r.text
    return wait_for_run(c, r.json()["run"]["id"], timeout=30)


def allowance(c: TestClient) -> dict:
    return c.get("/api/me/allowance").json()


# ── Authentication ────────────────────────────────────────────────────────────


def test_authentication_cannot_be_bypassed_or_forged(env):
    anon = client()
    forged = {"X-Email": "alice@example.com", "Cf-Access-Authenticated-User-Email": "alice@example.com", "X-Forwarded-User": "alice",
              "Cf-Access-Jwt-Assertion": "eyJhbGciOiJub25lIn0.eyJlbWFpbCI6ImFsaWNlQGV4YW1wbGUuY29tIn0."}
    for method, path in [("GET", "/api/projects"), ("GET", "/api/config"), ("GET", "/api/me/allowance"), ("POST", "/api/projects"),
                         ("POST", "/api/projects/p_x/analysis"), ("GET", "/api/usage"), ("POST", "/api/ai/check")]:
        assert anon.request(method, path, headers=forged, json={}).status_code == 401, (method, path)
    anon.cookies.set("meridian_session", "not-a-real-session", domain="meridian.test")
    assert anon.get("/api/projects").status_code == 401
    assert client().post("/api/auth/redeem", json={"code": "mrd_guessing"}).status_code == 401
    assert client().get("/api/auth/me").json() == {"mode": "friends", "authenticated": False, "user": None}

    from app import auth

    expired = auth.create_invite("dave@example.com", days=0)
    assert client().post("/api/auth/redeem", json={"code": expired}).status_code == 401

    a = login(env["codes"]["alice"])
    me = a.get("/api/auth/me").json()
    assert me["authenticated"] and me["user"]["email"] == "alice@example.com"
    # The session cookie is HttpOnly, Secure and SameSite=Strict.
    r = client().post("/api/auth/redeem", json={"code": env["codes"]["alice"]})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie

    # CSRF: unsafe requests need the token, and cross-site provenance is refused.
    bare = client()
    bare.cookies = a.cookies
    assert bare.post("/api/projects", json={"name": "No token"}).status_code == 403
    assert bare.post("/api/projects", json={"name": "Bad token"}, headers={"X-CSRF-Token": "0" * 64}).status_code == 403
    assert a.post("/api/projects", json={"name": "Cross site"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert a.post("/api/projects", json={"name": "Cross site"}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert a.post("/api/projects", json={"name": "Same site"}, headers={"Origin": "https://meridian.test", "Sec-Fetch-Site": "same-origin"}).status_code == 201

    # Owner-only routes stay closed to signed-in friends; docs are not served.
    assert a.get("/api/usage").status_code == 403
    assert a.post("/api/ai/check").status_code == 403
    assert a.post("/api/ai/schema-probe", json={"confirmedMaxCostUsd": 1}).status_code == 403
    assert a.get("/docs").status_code == 404 and a.get("/openapi.json").status_code == 404

    # Revoking the user ends their session immediately; logging out ends that session.
    b = login(env["codes"]["bob"])
    assert b.post("/api/auth/logout").status_code == 200 and b.get("/api/projects").status_code == 401
    b2 = login(env["codes"]["bob"])
    auth.revoke_user("bob@example.com")
    assert b2.get("/api/projects").status_code == 401
    assert client().post("/api/auth/redeem", json={"code": env["codes"]["bob"]}).status_code == 401


# ── Isolation ─────────────────────────────────────────────────────────────────


def test_projects_documents_runs_and_reviews_are_isolated(env, monkeypatch):
    private_mode(monkeypatch)
    a, b = login(env["codes"]["alice"]), login(env["codes"]["bob"])
    pid, ids = new_project(a, "Alice's project")
    run = run_ok(a, pid, ids)
    assert run["status"] == "completed"
    fid = a.get(f"/api/projects/{pid}").json()["findings"][0]["id"]
    assert a.put(f"/api/projects/{pid}/reviews/{fid}", json={"status": "verified", "note": "alice's private note"}).status_code == 200

    assert b.get("/api/projects").json() == []
    rid = run["id"]
    for method, path, body in [
        ("GET", f"/api/projects/{pid}", None), ("GET", f"/api/projects/{pid}/sources", None), ("GET", f"/api/projects/{pid}/sources/D1", None),
        ("GET", f"/api/projects/{pid}/runs", None), ("GET", f"/api/projects/{pid}/reviews", None), ("GET", f"/api/projects/{pid}/evaluation", None),
        ("GET", f"/api/runs/{rid}", None), ("GET", f"/api/runs/{rid}/validation", None), ("POST", f"/api/runs/{rid}/revalidate", None),
        ("PUT", f"/api/projects/{pid}/reviews/{fid}", {"status": "rejected"}), ("DELETE", f"/api/projects/{pid}/reviews", None),
        ("PATCH", f"/api/projects/{pid}", {"name": "Hijacked"}), ("DELETE", f"/api/projects/{pid}/sources/D1", None),
        ("POST", f"/api/projects/{pid}/sources", None), ("POST", f"/api/projects/{pid}/questions", {"question": "Hijack this project?"}),
        ("POST", f"/api/projects/{pid}/analysis", {"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.05}),
        ("POST", f"/api/projects/{pid}/analysis/estimate", {"question": QUESTION, "sourceIds": ids}), ("DELETE", f"/api/projects/{pid}", None),
    ]:
        r = b.request(method, path, json=body)
        assert r.status_code == 404, (method, path, r.status_code)
        assert "alice" not in r.text.lower()

    # Bob cannot pull Alice's documents into his own project by ID: only his project's sources are loaded.
    bpid = b.post("/api/projects", json={"name": "Bob's project", "question": QUESTION}).json()["id"]
    r = b.post(f"/api/projects/{bpid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.05})
    assert r.status_code in (404, 422) and allowance(b)["remaining"] == 5
    # Alice's data is intact and her review still there.
    assert a.get(f"/api/projects/{pid}/reviews").json()["reviews"][fid]["status"] == "verified"
    assert a.get(f"/api/projects/{pid}").json()["name"] == "Alice's project"


# ── Full workflow and the allowance ───────────────────────────────────────────


def test_workflow_counter_cache_and_sixth_request_denied(env):
    a, b = login(env["codes"]["alice"]), login(env["codes"]["bob"])
    assert allowance(a)["remaining"] == 5 and allowance(b)["remaining"] == 5 and allowance(login(env["codes"]["carol"]))["remaining"] == 5
    pid, ids = new_project(a)
    run = run_ok(a, pid, ids)
    assert run["status"] == "completed" and run["model"] == "claude-haiku-5-5"
    view = a.get(f"/api/projects/{pid}").json()
    v = view["analysis"]["validation"]["citations"]
    assert v["valid"] > 0 and view["findings"] and view["competitors"] and view["connections"] and view["recommendations"]
    assert all(link["excerptId"] in {e["id"] for s in view["sources"] for e in s["excerpts"]} for f in view["findings"] for link in f["evidence"])
    al = allowance(a)
    assert al["remaining"] == 4 and al["consumed"] == 1 and al["spentUsd"] > 0 and al["history"][0]["costUsd"] == pytest.approx(run["usage"]["costUsd"], abs=1e-6)
    assert al["spentUsd"] < run["usage"]["maxCostUsd"] <= 0.05

    # Opening the same analysis again is free.
    r = start(a, pid, ids)
    assert r.status_code == 202 and r.json()["cached"] is True and allowance(a)["remaining"] == 4
    assert env["fake"].counts["messages"] == 1

    # Analyst review persists.
    fid = view["findings"][0]["id"]
    a.put(f"/api/projects/{pid}/reviews/{fid}", json={"status": "verified"})
    assert a.get(f"/api/projects/{pid}/reviews").json()["reviews"][fid]["status"] == "verified"

    for i in range(4):
        assert run_ok(a, pid, ids, force=True)["status"] == "completed"
    assert allowance(a)["remaining"] == 0
    sixth = start(a, pid, ids, force=True)
    assert sixth.status_code == 429 and "all 5" in sixth.json()["detail"]
    assert env["fake"].counts["messages"] == 5
    # Alice's exhaustion does not touch Bob's allowance, and Bob's runs do not touch hers.
    bpid, bids = new_project(b)
    assert run_ok(b, bpid, bids)["status"] == "completed"
    assert allowance(b)["remaining"] == 4 and allowance(a)["remaining"] == 0


def test_no_count_limit_by_default_but_every_spending_limit_still_applies(env, monkeypatch):
    """Meridian Intelligence: no lifetime count of analyses per member. Usage history is still recorded, and the shared
    budget, the per-analysis cap and the overall safeguard still refuse spending that does not fit."""
    from app import config, db

    monkeypatch.delenv("MERIDIAN_FRIENDS_ANALYSES_PER_USER")
    config.reload_settings()
    assert config.settings.analyses_per_user == 0
    a, b = login(env["codes"]["alice"]), login(env["codes"]["bob"])
    assert allowance(a)["unlimited"] is True and allowance(a)["remaining"] is None and allowance(a)["limit"] is None
    pid, ids = new_project(a)
    for i in range(7):  # beyond the former five
        assert run_ok(a, pid, ids, force=i > 0)["status"] == "completed"
    al = allowance(a)
    assert al["consumed"] == 7 and al["unlimited"] is True and len(al["history"]) == 7 and al["spentUsd"] > 0
    assert env["fake"].counts["messages"] == 7
    bpid, bids = new_project(b)
    assert run_ok(b, bpid, bids)["status"] == "completed" and allowance(b)["consumed"] == 1
    with db.connect() as conn:  # the shared budget almost spent: refused, nothing sent, nothing counted
        conn.execute("INSERT INTO spend_ledger (id, model, status, reserved_usd, amount_usd, created_at, updated_at, user_id) VALUES ('sp_prev','claude-haiku-5-5','recorded',0.995,0.995,'t','t','u_other')")
    r = start(a, pid, ids, force=True)
    assert r.status_code == 402 and "shared" in r.json()["detail"]
    assert env["fake"].counts["messages"] == 8 and allowance(a)["consumed"] == 7
    r = a.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.34, "force": True})
    assert r.status_code == 422


def test_concurrent_requests_cannot_exceed_the_allowance(env):
    env["fake"].delay = 0.6  # keep every accepted request in flight while the others arrive
    c = login(env["codes"]["carol"])
    projects = [new_project(c, f"P{i}") for i in range(8)]
    ests = [c.post(f"/api/projects/{pid}/analysis/estimate", json={"question": QUESTION, "sourceIds": ids}).json() for pid, ids in projects]
    barrier = threading.Barrier(len(projects))
    codes: list[int] = []

    def go(i):
        pid, ids = projects[i]
        barrier.wait()
        r = c.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": ests[i]["maxCostUsd"]})
        codes.append(r.status_code)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(len(projects))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes) == [202] * 5 + [429] * 3, codes
    deadline = time.time() + 30
    while time.time() < deadline and allowance(c)["inProgress"]:
        time.sleep(0.1)
    assert env["fake"].counts["messages"] == 5 and allowance(c)["consumed"] == 5 and allowance(c)["remaining"] == 0


# ── Budgets ───────────────────────────────────────────────────────────────────


def test_shared_budget_cannot_be_exceeded_even_concurrently(env, monkeypatch):
    from app import config

    users = [login(env["codes"][n]) for n in ("alice", "bob", "carol")]
    work = [(u, *new_project(u)) for u in users]
    est = users[0].post(f"/api/projects/{work[0][1]}/analysis/estimate", json={"question": QUESTION, "sourceIds": work[0][2]}).json()["maxCostUsd"]
    monkeypatch.setenv("MERIDIAN_FRIENDS_BUDGET_USD", f"{est * 2.5:.6f}")  # room for exactly two maximum reservations
    config.reload_settings()
    env["fake"].delay = 0.5
    barrier, codes = threading.Barrier(3), []

    def go(u, pid, ids):
        barrier.wait()
        codes.append(u.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": est}).status_code)

    threads = [threading.Thread(target=go, args=w) for w in work]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes) == [202, 202, 402], codes
    time.sleep(1.5)
    with sqlite3.connect(config.settings.db_path) as conn:
        total = conn.execute("SELECT SUM(CASE WHEN status='recorded' THEN amount_usd ELSE reserved_usd END) FROM spend_ledger WHERE status!='released'").fetchone()[0]
    assert total <= config.settings.shared_budget_usd


def test_the_one_dollar_budget_and_per_analysis_cap(env, monkeypatch):
    from app import config, db

    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    assert config.settings.shared_budget_usd == 1.0 and config.settings.max_cost_per_analysis_usd == 0.33
    with db.connect() as conn:  # earlier friends' spending: $0.995 of the $1.00
        conn.execute("INSERT INTO spend_ledger (id, model, status, reserved_usd, amount_usd, created_at, updated_at, user_id) VALUES ('sp_prev','claude-haiku-5-5','recorded',0.995,0.995,'t','t','u_other')")
    r = start(a, pid, ids)
    assert r.status_code == 402 and "shared" in r.json()["detail"] and allowance(a)["remaining"] == 5
    with db.connect() as conn:
        conn.execute("DELETE FROM spend_ledger WHERE id='sp_prev'")
    # A confirmed amount above $0.33 is refused before anything is sent.
    r = a.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.34})
    assert r.status_code == 422
    assert env["fake"].counts == {"count_tokens": 0, "messages": 0}


def test_overall_budget_includes_the_owners_local_spending(env, monkeypatch):
    from app import config

    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    near_full = env["tmp"] / "owner2" / "meridian.sqlite3"
    _owner_db(near_full, spent=4.995)
    monkeypatch.setenv("MERIDIAN_PEER_LEDGER", str(near_full))
    config.reload_settings()
    r = start(a, pid, ids)
    assert r.status_code == 402 and "overall" in r.json()["detail"]
    # An unreadable owner ledger fails closed.
    broken = env["tmp"] / "broken.sqlite3"
    broken.write_bytes(b"not a database" * 100)
    monkeypatch.setenv("MERIDIAN_PEER_LEDGER", str(broken))
    config.reload_settings()
    assert start(a, pid, ids).status_code == 503
    assert env["fake"].counts["messages"] == 0 and allowance(a)["remaining"] == 5


def test_local_app_counts_friends_spending_against_the_five_dollars(env, monkeypatch, tmp_path):
    from app import budget, config, db

    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    with db.connect() as conn:
        conn.execute("INSERT INTO spend_ledger (id, model, status, reserved_usd, amount_usd, created_at, updated_at, user_id) VALUES ('sp_f','claude-haiku-5-5','recorded',0.99,0.99,'t','t','u1')")
    friends_db = config.settings.db_path
    # Switch this process to the owner's local app, with the friends database as its peer.
    monkeypatch.setenv("MERIDIAN_FRIENDS_MODE", "")
    monkeypatch.setenv("MERIDIAN_DATA_DIR", str(tmp_path / "local"))
    monkeypatch.setenv("MERIDIAN_PEER_LEDGER", str(friends_db))
    monkeypatch.setenv("MERIDIAN_BUDGET_USD", "1.00")
    config.reload_settings()
    with pytest.raises(budget.BudgetError):
        budget.reserve("run_local", None, "claude-haiku-5-5", 0.02, False)
    assert budget.summary()["otherAppUsd"] == pytest.approx(0.99)


# ── Failures, retries and settlement ──────────────────────────────────────────


def test_failed_requests_are_settled_without_free_retries(env):
    from app import config

    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    f = env["fake"]
    f.fail_messages = 400  # rejected before processing: not billed -> allowance refunded, ledger released
    run = run_ok(a, pid, ids)
    assert run["status"] == "failed" and allowance(a)["remaining"] == 5 and allowance(a)["refunded"] == 1
    f.fail_messages = 500  # may have been processed: counted at the maximum, allowance consumed, no retry
    before = f.counts["messages"]
    run = run_ok(a, pid, ids, force=True)
    assert run["status"] == "failed" and f.counts["messages"] == before + 1
    al = allowance(a)
    assert al["remaining"] == 4 and al["consumed"] == 1
    with sqlite3.connect(config.settings.db_path) as conn:
        assert conn.execute("SELECT status FROM spend_ledger WHERE run_id=?", (run["id"],)).fetchone()[0] == "unverified"
    f.fail_messages = None
    f.fail_count = 500  # the free token count failed: nothing paid was sent -> refunded
    before = f.counts["messages"]
    run = run_ok(a, pid, ids, force=True)
    assert run["status"] == "failed" and f.counts["messages"] == before and allowance(a)["remaining"] == 4


# ── Uploads ───────────────────────────────────────────────────────────────────


def test_upload_validation_and_quotas(env, monkeypatch):
    from app import config

    a = login(env["codes"]["alice"])
    pid = a.post("/api/projects", json={"name": "Uploads"}).json()["id"]
    bad = [("evil.exe", b"MZ" + b"\0" * 400), ("fake.pdf", b"<html>not a pdf</html>" * 20), ("fake.docx", b"not a zip" * 50),
           ("binary.txt", b"\0\1\2" * 300), ("script.html", b"<script>alert(1)</script>"), ("../../etc/passwd.txt", b"root:x:0:0" * 30)]
    r = a.post(f"/api/projects/{pid}/sources", files=[("files", (n, d, "application/octet-stream")) for n, d in bad]).json()
    assert len(r["rejected"]) == 5 and len(r["accepted"]) == 1 and r["accepted"][0]["filename"] == "passwd.txt"
    stored = list((config.settings.upload_dir / pid).iterdir())
    assert [p.name for p in stored] == ["D1.txt"]  # stored under a server-generated name only
    monkeypatch.setenv("MERIDIAN_FRIENDS_MAX_STORAGE_MB", "1")
    monkeypatch.setenv("MERIDIAN_MAX_FILE_MB", "2")
    config.reload_settings()
    big = ("big.txt", ("Plain text paragraph about markets. " * 40 + "\n\n").encode() * 800)
    r = a.post(f"/api/projects/{pid}/sources", files=[("files", (big[0], big[1], "text/plain"))]).json()
    assert r["rejected"] and "storage" in r["rejected"][0]["error"]
    for i in range(config.settings.max_projects_per_user):
        a.post("/api/projects", json={"name": f"Extra {i}"})
    assert a.post("/api/projects", json={"name": "One too many"}).status_code == 429
    assert env["fake"].counts["messages"] == 0


# ── Secrets and the shared server ─────────────────────────────────────────────


def test_no_secret_reaches_responses_or_the_database(env, tmp_path):
    from app import config
    from app.demo_gateway import create_gateway
    from app.main import app

    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    run = run_ok(a, pid, ids)
    texts = [a.get(p).text for p in ("/api/config", "/api/auth/me", "/api/me/allowance", f"/api/projects/{pid}", f"/api/runs/{run['id']}",
                                     f"/api/runs/{run['id']}/validation", f"/api/projects/{pid}/runs", "/api/projects")]
    assert all(FAKE_KEY not in t and "sk-ant" not in t for t in texts)
    assert FAKE_KEY.encode() not in config.settings.db_path.read_bytes()
    assert env["fake"].seen_keys == {FAKE_KEY}  # the key is used only towards the (fake) Anthropic API
    # The invite codes and session tokens are stored only as hashes.
    raw = config.settings.db_path.read_bytes()
    assert env["codes"]["alice"].encode() not in raw

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Meridian</title>")
    (dist / ".env").write_text("ANTHROPIC_API_KEY=" + FAKE_KEY)
    g = TestClient(create_gateway(app, dist), base_url="https://meridian.test")
    assert g.get("/").status_code == 200 and g.get("/.env").status_code == 404 and g.get("/friends_data/meridian.sqlite3").status_code == 404
    assert g.get("/api/projects").status_code == 401 and g.get("/api/usage").status_code == 401


def test_invite_codes_survive_chat_apps_and_phone_keyboards(env):
    from app import auth

    code = auth.create_invite("erin@example.com")
    assert code.startswith("mrd_") and code[4:].isalnum() and len(code) == 36  # no "_" or "-" for WhatsApp to mangle
    for typed in (code, f"  {code}. ", f'"{code}"', "Mrd_" + code[4:], "MRD_" + code[4:]):
        assert client().post("/api/auth/redeem", json={"code": typed}).status_code == 200, typed
    assert client().post("/api/auth/redeem", json={"code": "mrd_" + code[4:].swapcase()}).status_code == 401  # body stays case-sensitive


def test_personal_link_signs_in_with_one_tap(env, monkeypatch):
    private_mode(monkeypatch)
    """<tunnel>/i/<code> survives the tunnel's email check (which keeps the path) and signs the friend straight in."""
    c = client()
    r = c.get(f"/i/{env['codes']['alice']}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    cookie = r.headers["set-cookie"].lower()
    assert all(a in cookie for a in ("httponly", "secure", "samesite=strict", "path=/"))
    me = c.get("/api/auth/me").json()
    assert me["authenticated"] and me["user"]["email"] == "alice@example.com"
    # Reusable until it expires or is revoked: a second tap, another browser or the WhatsApp in-app browser all work.
    assert client().get(f"/i/{env['codes']['alice']}", follow_redirects=False).headers["location"] == "/"
    # The same account as before: Bob's link never opens Alice's projects.
    a = login(env["codes"]["alice"])
    pid = a.post("/api/projects", json={"name": "Alice only", "question": QUESTION}).json()["id"]
    b = client()
    b.get(f"/i/{env['codes']['bob']}")
    assert b.get("/api/auth/me").json()["user"]["email"] == "bob@example.com"
    assert b.get(f"/api/projects/{pid}").status_code == 404


def test_personal_link_fails_closed_without_revealing_the_code(env):
    from app import auth

    for bad in ("mrd_" + "x" * 32, "nonsense", env["codes"]["carol"].swapcase()):
        c = client()
        r = c.get(f"/i/{bad}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/?signin=invalid" and "set-cookie" not in r.headers
        assert not c.get("/api/auth/me").json()["authenticated"]
    auth.revoke_user("carol@example.com")
    r = client().get(f"/i/{env['codes']['carol']}", follow_redirects=False)
    assert r.headers["location"] == "/?signin=invalid"
    # Only a plain GET signs in; nothing else is routed outside /api/.
    assert client().post(f"/i/{env['codes']['alice']}").status_code == 405
    assert client().get("/i/").status_code == 404 and client().get("/i/a/b").status_code == 404
    for _ in range(25):
        client().get("/i/mrd_guess", follow_redirects=False)
    assert client().get(f"/i/{env['codes']['alice']}", follow_redirects=False).headers["location"] == "/?signin=busy"
    auth._failed.clear()  # the limiter is process-wide; do not slow down later tests


def test_personal_links_never_reach_the_server_log():
    import logging

    from app.demo_gateway import RedactSignInLinks

    code = "mrd_" + "S3cret" * 5 + "ab"
    access = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                               ("1.2.3.4:5", "GET", f"/i/{code}", "1.1", 303), None)
    error = logging.LogRecord("uvicorn.error", logging.ERROR, "", 0, f"Exception in ASGI application for /i/{code}?x=1", None, None)
    for rec in (access, error):
        assert RedactSignInLinks().filter(rec)
        assert code not in rec.getMessage() and "/i/[redacted]" in rec.getMessage()
    assert access.args[2] == "/i/[redacted]" and access.args[4] == 303  # uvicorn's access formatter unpacks these


def test_personal_links_do_nothing_outside_friends_mode(tmp_path, monkeypatch):
    from app import config

    monkeypatch.delenv("MERIDIAN_FRIENDS_MODE", raising=False)
    monkeypatch.setenv("MERIDIAN_DATA_DIR", str(tmp_path))
    config.reload_settings()
    assert client().get("/i/mrd_" + "a" * 32, follow_redirects=False).status_code == 404


def test_a_friend_cannot_open_another_friends_saved_analysis(env, monkeypatch):
    private_mode(monkeypatch)
    alice, bob = login(env["codes"]["alice"]), login(env["codes"]["bob"])
    pid, ids = new_project(alice)
    run = run_ok(alice, pid, ids)
    assert alice.get(f"/api/projects/{pid}?run={run['id']}").json()["analysis"]["run"]["id"] == run["id"]
    bob_pid, _ = new_project(bob, "Bob's project")
    for url in (f"/api/projects/{pid}?run={run['id']}", f"/api/projects/{pid}/reviews?run={run['id']}",
                f"/api/projects/{bob_pid}?run={run['id']}", f"/api/projects/{bob_pid}/reviews?run={run['id']}"):
        assert bob.get(url).status_code == 404, url
    assert client().get(f"/api/projects/{pid}?run={run['id']}").status_code == 401


def test_invite_with_an_exact_expiry_is_enforced_at_the_boundary(env, monkeypatch):
    """--until: 2026-12-25 23:59:59 Europe/Berlin is stored as 22:59:59 UTC and refused from that second on."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from app import auth, db

    until = datetime(2026, 12, 25, 23, 59, 59, tzinfo=ZoneInfo("Europe/Berlin"))
    monkeypatch.setattr(auth, "_now", lambda: datetime(2026, 10, 29, 12, 0, tzinfo=timezone.utc))
    code = auth.create_invite("frank@example.com", "Frank", expires_at=until)
    with db.connect() as conn:
        stored = conn.execute("SELECT i.expires_at FROM invites i JOIN users u ON u.id=i.user_id WHERE u.email='frank@example.com'").fetchone()[0]
    assert stored == "2026-12-25T22:59:59+00:00"

    with pytest.raises(ValueError):
        auth.create_invite("frank@example.com", expires_at=datetime(2026, 12, 25, 23, 59, 59))  # no time zone
    with pytest.raises(ValueError):
        auth.create_invite("frank@example.com", expires_at=datetime(2026, 1, 1, tzinfo=timezone.utc))  # in the past

    for now, ok in [(datetime(2026, 12, 25, 22, 59, 58, tzinfo=timezone.utc), True),
                    (datetime(2026, 12, 25, 22, 59, 59, tzinfo=timezone.utc), False),
                    (datetime(2026, 12, 26, 9, 0, tzinfo=timezone.utc), False)]:
        monkeypatch.setattr(auth, "_now", lambda now=now: now)
        auth._failed.clear()
        r = client().post("/api/auth/redeem", json={"code": code})
        assert (r.status_code == 200) is ok, (now, r.status_code)


def test_cross_project_consolidation_needs_access_to_every_project(env, monkeypatch):
    """Matching names never grant access: another member's same-named project is neither listed nor consolidated."""
    private_mode(monkeypatch)
    monkeypatch.setenv("MERIDIAN_TEAM_WORKFLOW", "true")
    from app import config

    config.reload_settings()
    a, b = login(env["codes"]["alice"]), login(env["codes"]["bob"])
    apid, aids = new_project(a, "Heat pumps")
    bpid, bids = new_project(b, "Heat pumps")
    ra, rb = run_ok(a, apid, aids), run_ok(b, bpid, bids)
    assert {p["projectId"] for p in b.get(f"/api/projects/{bpid}/synthesis/matching").json()["projects"]} == {bpid}
    for path in ("synthesis/workspace/preview", "synthesis/workspace"):
        r = b.post(f"/api/projects/{bpid}/{path}", json={"runIds": [rb["id"], ra["id"]]})
        assert r.status_code == 403 and "alice" not in r.text.lower(), (path, r.status_code)
    assert len(b.get("/api/projects").json()) == 1  # nothing was created
