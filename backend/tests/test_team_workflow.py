"""The modular workflow inside the authenticated team app (MERIDIAN_TEAM_WORKFLOW=true), offline with a scripted model:
sign-in and CSRF on every new route, shared-workspace access, the per-member analysis allowance (a resume never takes a
second analysis), the shared and overall budgets under concurrent starts, analyst corrections credited to the signed-in
member, recovery after an interruption, and the single-pass analysis kept as a fallback."""
from __future__ import annotations

import threading
import uuid

import pytest

from tests.conftest import wait_for_run
from tests.test_friends_mode import allowance, client, env, fake, login, new_project, run_ok  # noqa: F401
from tests.test_workflow import EV_DOCS, EV_QUESTION, Model


@pytest.fixture
def team(env, monkeypatch):
    from app import config
    from app.workflow import orchestrator

    monkeypatch.setenv("MERIDIAN_TEAM_WORKFLOW", "true")
    config.reload_settings()
    m = Model(["Tesla", "General Motors", "Ford", "Hyundai"], ["EV sales | units | higher", "Revenue | USD million | higher"],
              {"EV sales": (r"\bsold\b", "units"), "Revenue": (r"revenues?", "USD million")})
    monkeypatch.setattr(orchestrator, "_call", m.call)
    monkeypatch.setattr(orchestrator, "_count", m.count)
    env["model"] = m
    return env


def ev_team_project(c):
    pid = c.post("/api/projects", json={"name": "EV team", "scope": ["United States"], "question": EV_QUESTION, "allowDuplicateName": True}).json()["id"]
    ids = []
    for name, (pub, region, text) in EV_DOCS.items():
        r = c.post(f"/api/projects/{pid}/sources", files=[("files", (name, text.encode(), "text/markdown"))])
        sid = r.json()["accepted"][0]["id"]
        assert c.patch(f"/api/projects/{pid}/sources/{sid}", json={"publisher": pub, "region": region}).status_code == 200
        ids.append(sid)
    return pid, ids


def wf_start(c, pid, ids, amount=0.2, key=None):
    return c.post(f"/api/projects/{pid}/workflow", json={"question": EV_QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": amount,
                                                       "idempotencyKey": key or uuid.uuid4().hex})


def test_workflow_is_refused_in_the_team_app_unless_switched_on(env):
    alice = login(env["codes"]["alice"])
    pid, ids = new_project(alice)
    assert alice.get("/api/config").json()["analysisMode"] == "single"
    r = alice.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids})
    assert r.status_code == 403 and "not available" in r.json()["detail"]


def test_signed_in_members_plan_run_and_resume_with_csrf_and_allowance(team):
    anon = client()
    alice, bob = login(team["codes"]["alice"]), login(team["codes"]["bob"])
    assert alice.get("/api/config").json()["analysisMode"] == "workflow"
    pid, ids = ev_team_project(alice)
    body = {"question": EV_QUESTION, "sourceIds": ids}
    assert anon.post(f"/api/projects/{pid}/workflow/plan", json=body).status_code == 401
    no_csrf = login(team["codes"]["carol"])
    del no_csrf.headers["X-CSRF-Token"]
    assert no_csrf.post(f"/api/projects/{pid}/workflow/plan", json=body).status_code == 403
    plan = alice.post(f"/api/projects/{pid}/workflow/plan", json=body).json()
    assert plan["maxCostUsd"] < 0.33 and plan["perAnalysisCapUsd"] == 0.33
    # A first run where one task fails without being billed (429): incomplete, resumable.
    from app.llm.anthropic_client import LLMError

    def fail_once(self, xml, task):
        del self.script["topic:prices"]
        raise LLMError("rate_limit", "Rate limited (429).")

    team["model"].script["topic:prices"] = fail_once
    r = wf_start(alice, pid, ids)
    assert r.status_code == 202, r.text
    run = wait_for_run(alice, r.json()["run"]["id"], timeout=30)
    assert run["outcome"] == "incomplete" and allowance(alice)["consumed"] == 1
    # Shared workspace: Bob sees the run and resumes it; the resume takes nothing from his (or Alice's) allowance.
    assert bob.get(f"/api/runs/{run['id']}/workflow").status_code == 200
    rp = bob.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={"includeUncertain": False, "refresh": True}).json()
    assert [t["key"] for t in rp["tasks"] if t["key"] == "pricing"]
    sent_before = len(team["model"].calls)
    r = bob.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": rp["maxCostUsd"], "includeUncertain": False, "refresh": True,
                                                                "idempotencyKey": uuid.uuid4().hex})
    assert r.status_code == 202, r.text
    run = wait_for_run(bob, run["id"], timeout=30)
    assert run["outcome"] == "complete"
    resent = [c["which"] for c in team["model"].calls[sent_before:]]
    assert "topic:prices" in resent and "topic:market" not in resent  # completed tasks are never sent again
    assert allowance(bob)["consumed"] == 0 and allowance(alice)["consumed"] == 1
    # Corrections are credited to the signed-in member, whatever the browser sends.
    c = bob.post(f"/api/projects/{pid}/corrections", json={"runId": run["id"], "target": "takeaway", "correction": "Refers to Q3 only.", "by": "Mallory"})
    assert c.status_code == 201
    view = alice.get(f"/api/projects/{pid}").json()
    assert next(x for x in view["corrections"] if x["id"] == c.json()["id"])["author"] == "Bob"
    assert view["workflow"]["outcome"] == "complete" and view["documentCoverage"]["selected"] == len(ids)


def test_shared_budget_holds_under_concurrent_starts(team, monkeypatch):
    from app import config, db

    monkeypatch.setenv("MERIDIAN_FRIENDS_BUDGET_USD", "0.15")
    config.reload_settings()
    alice, bob = login(team["codes"]["alice"]), login(team["codes"]["bob"])
    (p1, i1), (p2, i2) = ev_team_project(alice), ev_team_project(bob)
    results = {}
    barrier = threading.Barrier(2)

    def go(name, c, pid, ids):
        barrier.wait()
        results[name] = wf_start(c, pid, ids, amount=0.1)

    ts = [threading.Thread(target=go, args=("a", alice, p1, i1)), threading.Thread(target=go, args=("b", bob, p2, i2))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    codes = sorted(r.status_code for r in results.values())
    assert codes == [202, 402], {k: (r.status_code, r.text[:120]) for k, r in results.items()}
    for r in results.values():
        if r.status_code == 202:
            wait_for_run(alice, r.json()["run"]["id"], timeout=30)
    with db.connect() as conn:
        committed = conn.execute("SELECT COALESCE(SUM(CASE WHEN status='reserved' THEN reserved_usd ELSE amount_usd END),0) FROM spend_ledger").fetchone()[0]
    assert committed <= 0.15 + 1e-9
    # The refused member kept their allowance.
    refused = "a" if results["a"].status_code == 402 else "b"
    assert allowance(alice if refused == "a" else bob)["consumed"] == 0


def test_interrupted_workflow_is_recovered_at_its_maximum_and_counts_the_allowance(team, monkeypatch):
    from app import db
    from app.workflow import orchestrator

    alice = login(team["codes"]["alice"])
    pid, ids = ev_team_project(alice)
    r = wf_start(alice, pid, ids)
    run = wait_for_run(alice, r.json()["run"]["id"], timeout=30)
    # Simulate a restart while a resumed task was in flight.
    with db.connect() as conn:
        conn.execute("UPDATE run_tasks SET status='sending', max_cost_usd=0.004, auth_id=(SELECT id FROM workflow_auth WHERE run_id=? LIMIT 1) WHERE run_id=? AND key='executive'",
                     (run["id"], run["id"]))
        conn.execute("UPDATE workflow_auth SET status='active' WHERE run_id=?", (run["id"],))
        conn.execute("UPDATE spend_ledger SET status='reserved' WHERE run_id=?", (run["id"],))
        conn.execute("UPDATE runs SET status='running' WHERE id=?", (run["id"],))
    orchestrator.recover()
    t = {x["key"]: x for x in alice.get(f"/api/runs/{run['id']}/workflow").json()["tasks"]}
    assert t["executive"]["status"] == "uncertain" and t["executive"]["countedAtMax"]
    assert allowance(alice)["consumed"] == 1


def test_single_pass_fallback_and_earlier_runs_still_work_with_the_workflow_on(team):
    alice = login(team["codes"]["alice"])
    pid, ids = new_project(alice)
    run = run_ok(alice, pid, ids)  # POST /analysis: the original single-pass analysis
    assert run["status"] == "completed" and run.get("analysisMode") in (None, "single")
    view = alice.get(f"/api/projects/{pid}").json()
    assert view["findings"] and view.get("workflow") is None and view["corrections"] == []
