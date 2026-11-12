"""One shared team workspace, Focused Intelligence on large collections, the offline sandbox and project migration.
All offline: fake Anthropic server or scripted fakes, temporary databases."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import BACKEND, wait_for_run
from tests.test_friends_mode import QUESTION, allowance, client, env, fake, login, new_project, run_ok  # noqa: F401


# ── Team workspace ─────────────────────────────────────────────────────────────


def test_every_member_sees_and_works_on_the_same_research(env):
    alice, bob, carol = (login(env["codes"][n]) for n in ("alice", "bob", "carol"))
    pid, ids = new_project(alice, "Cocoa market")
    run = run_ok(alice, pid, ids)
    for member in (bob, carol):
        assert [p["id"] for p in member.get("/api/projects").json()] == [pid]
        view = member.get(f"/api/projects/{pid}").json()
        assert view["findings"] and view["analysis"]["run"]["id"] == run["id"]
        assert member.get(f"/api/projects/{pid}?run={run['id']}").status_code == 200
        assert member.get(f"/api/runs/{run['id']}").status_code == 200
        assert member.get(f"/api/projects/{pid}/sources/{ids[0]}").json()["passages"]
    assert bob.get(f"/api/projects/{pid}/runs").json()[0]["startedBy"] == "Alice"
    assert alice.get("/api/projects").json()[0]["createdBy"] == "Alice"

    # Bob reviews Alice's finding: credited to Bob by the server, whatever name the browser sends.
    f1 = bob.get(f"/api/projects/{pid}").json()["findings"][0]["id"]
    r = bob.put(f"/api/projects/{pid}/reviews/{f1}", json={"status": "verified", "note": "checked", "by": "Mallory"})
    assert r.status_code == 200 and r.json()["by"] == "Bob"
    assert carol.get(f"/api/projects/{pid}/reviews").json()["reviews"][f1]["by"] == "Bob"

    # Carol adds research to Alice's project and starts its next analysis on her own allowance.
    from tests.conftest import SAMPLES
    up = carol.post(f"/api/projects/{pid}/sources", files=[("files", ("extra.md", b"# Extra\n\nCocoa grindings fell in Europe in 2025 by four per cent.", "text/markdown"))])
    new = up.json()["accepted"][0]
    passages = carol.get(f"/api/projects/{pid}/sources/{new['id']}").json()["passages"]
    assert up.status_code == 201 and new["wordCount"] == sum(len(x["text"].split()) for x in passages) > 0
    assert {s["id"] for s in alice.get(f"/api/projects/{pid}/sources").json()} >= {up.json()["accepted"][0]["id"]}
    run_ok(carol, pid, ids, force=True)
    assert allowance(alice)["consumed"] == 1 and allowance(carol)["consumed"] == 1 and allowance(bob)["consumed"] == 0
    assert SAMPLES


def test_uninvited_and_revoked_people_see_nothing(env):
    from app import auth

    alice = login(env["codes"]["alice"])
    pid, _ = new_project(alice)
    stranger = client()
    for url in ("/api/projects", f"/api/projects/{pid}", f"/api/projects/{pid}/sources", f"/api/projects/{pid}/runs"):
        assert stranger.get(url).status_code == 401
    stranger.cookies.set("meridian_session", "forged-token")
    assert stranger.get("/api/projects").status_code == 401
    bob = login(env["codes"]["bob"])
    auth.revoke_user("bob@example.com")
    assert bob.get("/api/projects").status_code == 401


def test_only_the_administrator_deletes_and_an_archive_is_kept(env, monkeypatch):
    from app import config

    monkeypatch.setenv("MERIDIAN_TEAM_ADMINS", "alice@example.com")
    config.reload_settings()
    alice, bob = login(env["codes"]["alice"]), login(env["codes"]["bob"])
    pid, ids = new_project(bob, "Bob's research")
    for url in (f"/api/projects/{pid}/sources/{ids[0]}", f"/api/projects/{pid}", f"/api/projects/{pid}/reviews"):
        r = bob.delete(url)
        assert r.status_code == 403 and "administrator" in r.json()["detail"]
    assert len(bob.get(f"/api/projects/{pid}/sources").json()) == 3, "nothing was deleted"
    assert alice.delete(f"/api/projects/{pid}/sources/{ids[0]}").status_code == 204
    assert alice.delete(f"/api/projects/{pid}").status_code == 204
    archived = sorted((config.settings.data_dir / "archive").iterdir())
    assert len(archived) == 2
    folder = next(f for f in archived if json.loads((f / "rows.json").read_text())["_meta"]["kind"] == "project")
    rows = json.loads((folder / "rows.json").read_text())
    assert rows["projects"][0]["id"] == pid and rows["_meta"]["deletedBy"] == "Alice" and len(rows["sources"]) == 2
    assert any((folder / "uploads").iterdir())
    assert alice.get("/api/auth/me").json()["user"]["isAdmin"] and not bob.get("/api/auth/me").json()["user"]["isAdmin"]


# ── Focused Intelligence on large collections ─────────────────────────────────

TOPICS = ("cocoa prices", "grindings", "farm incomes", "deforestation rules", "chocolate demand", "Ghana exports", "hedging",
          "retail prices", "sustainability premiums", "Ivory Coast harvest")


def _big_doc(i: int, words: int) -> bytes:
    """A document of exactly `words` whitespace-separated words, with one topic per paragraph block."""
    para = []
    n = 0
    k = 0
    while n < words:
        topic = TOPICS[(i + k) % len(TOPICS)]
        sentence = f"Report {i} section {k} discusses {topic} in detail for the 2025 season with figures and context ."
        para.append(sentence)
        n += len(sentence.split())
        k += 1
        if k % 6 == 0:
            para.append("\n\n")
    text = " ".join(para)
    toks = text.split(" ")
    out, count = [], 0
    for t in toks:  # trim to exactly `words` words
        if t.strip() and count == words:
            break
        out.append(t)
        count += 1 if t.strip() else 0
    return " ".join(out).encode()


@pytest.fixture
def big_project(client, monkeypatch):
    """Local app with live AI faked: ten documents, 1,000,000 extracted words in total."""
    r = client.post("/api/projects", json={"name": "Large cocoa collection", "question": "How are cocoa prices and grindings changing?"})
    pid = r.json()["id"]
    sizes = [100_000] * 10
    ids = []
    for i, n in enumerate(sizes):
        up = client.post(f"/api/projects/{pid}/sources", files=[("files", (f"report-{i}.txt", _big_doc(i, n), "text/plain"))])
        assert up.status_code == 201 and up.json()["accepted"], up.text
        ids.append(up.json()["accepted"][0]["id"])
    return pid, ids, sizes


def test_a_million_words_are_indexed_and_counted_exactly(client, big_project):
    pid, ids, sizes = big_project
    sources = client.get(f"/api/projects/{pid}/sources").json()
    assert [s["wordCount"] for s in sources] == sizes and sum(s["wordCount"] for s in sources) == 1_000_000
    extra = client.post(f"/api/projects/{pid}/sources", files=[("files", ("one-more.txt", b"eleven words would push this project over its word limit now", "text/plain"))])
    assert extra.json()["accepted"] == [] and "1,000,000-word limit" in extra.json()["rejected"][0]["error"]


def test_focused_analysis_reads_every_document_within_the_price_threshold(client, big_project, monkeypatch):
    from app import config
    from app.llm import anthropic_client
    from tests.test_api import scripted_output  # noqa: F401  (fake LLM below)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")  # live path, faked below; nothing leaves the machine
    config.reload_settings()
    pid, ids, _ = big_project
    q = "How are cocoa prices and grindings changing? Focus on competitor positioning, market trends, risks and strategic implications."
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json={"question": q, "sourceIds": ids}).json()
    cov = est["coverage"]
    assert est["mode"] == "focused" and not est["longContext"] and est["promptTokens"] < 100_000
    assert est["maxCostUsd"] <= config.settings.max_cost_per_analysis_usd and est["withinPerAnalysisCap"]
    assert cov["documents"] == 10 and cov["documentsRepresented"] == 10 and cov["wordsTotal"] == 1_000_000
    assert 0 < cov["wordsSelected"] < cov["wordsTotal"] and cov["percentWords"] < 100
    per = cov["perDocument"]
    # Balanced coverage: with comparable relevance, no single document takes much more than its share of what is sent.
    assert max(d["wordsSelected"] for d in per) <= cov["wordsSelected"] * 0.36
    assert "passageIds" not in cov, "the internal passage list is not sent to the browser"

    sent = {}

    def fake_count(documents_xml, task, model):
        sent["xml"], sent["task"] = documents_xml, task
        return est["promptTokens"]

    def fake_run(documents_xml, task, model, max_tokens=None):
        from app.llm.anthropic_client import LLMResult, Usage
        from app.llm.schema import AnalysisOutput

        return LLMResult(output=AnalysisOutput.model_validate({
            "takeaway": "t", "executive_summary": "s", "findings": [], "trends": [], "connections": [], "contradictions": [],
            "competitors": [], "comparison_dimensions": [], "comparison": [], "landscape_insights": [], "implications": [],
            "open_questions": [], "recommendations": []}), usage=Usage(input_tokens=60_000, output_tokens=4_000, served_by=model))

    monkeypatch.setattr(anthropic_client, "count_prompt_tokens", fake_count)
    monkeypatch.setattr(anthropic_client, "run_analysis", fake_run)
    r = client.post(f"/api/projects/{pid}/analysis", json={"question": q, "sourceIds": ids, "confirmedMaxCostUsd": est["maxCostUsd"]})
    assert r.status_code == 202, r.text
    run = wait_for_run(client, r.json()["run"]["id"])
    assert run["status"] == "completed" and run["coverage"]["mode"] == "focused" and run["coverage"]["documentsRepresented"] == 10
    assert all(f'<document id="{d}"' in sent["xml"] for d in ids), "every selected document is in the prompt"
    assert "only the passages most relevant" in sent["task"]
    n_sent = sent["xml"].count("<passage ")
    assert n_sent == cov["passagesSelected"] < cov["passagesTotal"]


def test_an_analysis_above_ten_cents_is_refused_before_any_request(env, monkeypatch):
    from app import config

    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    monkeypatch.setenv("MERIDIAN_MAX_OUTPUT_TOKENS", "128000")  # 128K output tokens alone could cost $0.064 + input
    monkeypatch.setenv("MERIDIAN_FRIENDS_MAX_COST_PER_ANALYSIS_USD", "0.05")
    config.reload_settings()
    est = a.post(f"/api/projects/{pid}/analysis/estimate", json={"question": QUESTION, "sourceIds": ids}).json()
    assert not est["withinPerAnalysisCap"] and est["maxCostUsd"] > 0.05
    r = a.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": est["maxCostUsd"]})
    assert r.status_code == 422 and env["fake"].counts == {"count_tokens": 0, "messages": 0}
    assert allowance(a)["remaining"] == 5


def test_estimate_shows_everything_needed_before_paying(env):
    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    est = a.post(f"/api/projects/{pid}/analysis/estimate", json={"question": QUESTION, "sourceIds": ids}).json()
    cov = est["coverage"]
    assert cov["documents"] == 3 and cov["wordsTotal"] > 0 and cov["charsTotal"] > 0 and cov["passagesSelected"] == cov["passagesTotal"]
    assert est["mode"] == "complete" and est["promptTokens"] > 0 and est["maxOutputTokens"] > 0
    assert est["teamRemainingUsd"] == 1.0 and est["overallRemainingUsd"] <= 5.0 and est["perAnalysisCapUsd"] == 0.33
    assert est["rates"]["inputPerMTok"] == 0.10 and est["rates"]["outputPerMTok"] == 0.50 and est["modelLabel"] == "Claude Haiku 5.5"


# ── Offline development sandbox ────────────────────────────────────────────────


def test_the_local_app_is_an_offline_sandbox_by_default(client, monkeypatch):
    from app import config

    monkeypatch.delenv("MERIDIAN_LOCAL_LIVE_AI", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-real-looking-key")
    config.reload_settings()
    cfg = client.get("/api/config").json()
    assert cfg["sandbox"] and not cfg["aiConfigured"] and cfg["mockAllowed"]
    pid = client.post("/api/projects", json={"name": "Sandbox", "question": QUESTION}).json()["id"]
    from tests.conftest import SAMPLE_DOCS, upload

    ids = [s["id"] for s in upload(client, pid, *SAMPLE_DOCS).json()["accepted"]]
    r = client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.05})
    assert r.status_code == 503
    assert wait_for_run(client, client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "provider": "mock"}).json()["run"]["id"])["status"] == "completed"


# ── Migration into the team workspace ──────────────────────────────────────────


def test_migration_copies_a_project_exactly_without_spending_and_can_be_undone(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import auth, config, db
    from tests.conftest import SAMPLE_DOCS, upload

    # 1. A source database made by the local app: a project, a mock analysis, a review decision.
    src = tmp_path / "local"
    monkeypatch.setenv("MERIDIAN_DATA_DIR", str(src))
    config.reload_settings()
    from app.main import app

    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"name": "Cocoa", "question": QUESTION}).json()["id"]
        ids = [s["id"] for s in upload(c, pid, *SAMPLE_DOCS).json()["accepted"]]
        run = wait_for_run(c, c.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids[:2], "provider": "mock"}).json()["run"]["id"])
        c.put(f"/api/projects/{pid}/reviews/F1", json={"status": "verified", "note": "ok", "by": "A. Karthic"})
    with sqlite3.connect(src / "meridian.sqlite3") as conn:
        conn.execute("INSERT INTO spend_ledger (id, run_id, project_id, model, status, reserved_usd, amount_usd, created_at, updated_at) "
                     "VALUES ('sp_x', ?, ?, 'claude-haiku-5-5', 'recorded', 0.1, 0.0648, 't', 't')", (run["id"], pid))

    # 2. A team workspace with one member.
    team = tmp_path / "team"
    monkeypatch.setenv("MERIDIAN_FRIENDS_MODE", "true")
    monkeypatch.setenv("MERIDIAN_DATA_DIR", str(team))
    config.reload_settings()
    auth.create_invite("owner@example.com", "Owner")
    src_hash = (src / "meridian.sqlite3").read_bytes()

    def migrate(*args):
        env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "MERIDIAN_PEER_LEDGER": ""}
        return subprocess.run([sys.executable, str(BACKEND / "scripts" / "migrate_to_team.py"), "--source-dir", str(src),
                               "--target-dir", str(team), "--backup-dir", str(tmp_path / "backups"), *args],
                              capture_output=True, text=True, env=env, cwd=BACKEND)

    dry = migrate("--project", pid, "--owner-email", "owner@example.com")
    assert dry.returncode == 0 and "Dry run only" in dry.stdout and "analysed 2 documents" in dry.stdout
    with db.connect() as conn:
        assert not conn.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone(), "a dry run changes nothing"
    done = migrate("--project", pid, "--owner-email", "owner@example.com", "--apply")
    assert done.returncode == 0 and "every dossier identical" in done.stdout, done.stdout + done.stderr
    assert (src / "meridian.sqlite3").read_bytes() == src_hash, "the source database is only read"
    assert any((tmp_path / "backups").iterdir())
    with db.connect() as conn:
        assert conn.execute("SELECT owner_id FROM projects WHERE id=?", (pid,)).fetchone()[0]
        assert conn.execute("SELECT COUNT(*) FROM spend_ledger").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM analysis_allowance").fetchone()[0] == 0
        assert conn.execute("SELECT status FROM reviews WHERE run_id=?", (run["id"],)).fetchone()[0] == "verified"
        assert json.loads(conn.execute("SELECT source_ids FROM runs WHERE id=?", (run["id"],)).fetchone()[0]) == ids[:2]
        import_id = conn.execute("SELECT id FROM imports").fetchone()[0]
    again = migrate("--project", pid, "--owner-email", "owner@example.com", "--apply")
    assert again.returncode != 0 and "already exists" in again.stdout
    undone = migrate("--undo", import_id)
    assert undone.returncode == 0, undone.stdout + undone.stderr
    with db.connect() as conn:
        assert not conn.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone()
        assert not conn.execute("SELECT 1 FROM passages WHERE project_id=?", (pid,)).fetchone()
    assert not (team / "uploads" / pid).exists()
    assert Path(team / "archive").exists()
