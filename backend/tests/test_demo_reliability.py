"""Team demo reliability: the $0.33 per-analysis cap, budget enforcement, and how each failure is recorded and billed.
Uses the offline fake Anthropic server: nothing here reaches api.anthropic.com."""

from __future__ import annotations

import dataclasses
import sqlite3
import threading
import time

from tests.conftest import wait_for_run
from tests.test_friends_mode import QUESTION, allowance, env, fake, login, new_project, start  # noqa: F401  (fixtures)


def _rates(monkeypatch, output_per_mtok: float):
    """Makes the estimate land where a test needs it, by pricing output higher (the estimate assumes the full output limit)."""
    from app import config

    m = config.MODEL_CATALOG["claude-haiku-5-5"]
    monkeypatch.setitem(config.MODEL_CATALOG, "claude-haiku-5-5", dataclasses.replace(m, output_per_mtok=output_per_mtok))


def _estimate(c, pid, ids) -> dict:
    return c.post(f"/api/projects/{pid}/analysis/estimate", json={"question": QUESTION, "sourceIds": ids}).json()


def _ledger(run_id: str) -> dict:
    from app import config

    with sqlite3.connect(config.settings.db_path) as conn:
        conn.row_factory = sqlite3.Row
        return dict(conn.execute("SELECT * FROM spend_ledger WHERE run_id=?", (run_id,)).fetchone())


def test_cap_is_033_and_the_other_safeguards_are_unchanged(env):
    from app import config

    s = config.settings
    assert (s.max_cost_per_analysis_usd, s.shared_budget_usd, s.budget_usd, s.analyses_per_user) == (0.33, 1.0, 5.0, 5)


def test_estimate_between_010_and_033_is_allowed_and_reserved_in_full(env, monkeypatch):
    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    _rates(monkeypatch, 8.0)  # 24,000 output tokens at $8/MTok ≈ $0.19
    est = _estimate(a, pid, ids)
    assert 0.10 < est["maxCostUsd"] < 0.33 and est["withinPerAnalysisCap"] and est["perAnalysisCapUsd"] == 0.33
    assert est["teamRemainingUsd"] == 1.0 and est["overallRemainingUsd"] <= 5.0
    r = start(a, pid, ids)
    assert r.status_code == 202, r.text
    run = wait_for_run(a, r.json()["run"]["id"], timeout=30)
    assert run["status"] == "completed" and run["stage"] == "Completed"
    assert run["billing"]["status"] == "recorded" and run["billing"]["amountUsd"] > 0 and run["billing"]["inputTokens"] > 0


def test_estimate_above_033_is_refused_before_any_request(env, monkeypatch):
    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    _rates(monkeypatch, 15.0)  # ≈ $0.36
    est = _estimate(a, pid, ids)
    assert est["maxCostUsd"] > 0.33 and not est["withinPerAnalysisCap"] and est["reduction"]
    r = start(a, pid, ids)
    assert r.status_code == 422 and "0.33" in r.json()["detail"]
    # Approving a smaller amount than the estimate does not get past the exact check either: refused before the paid request.
    assert env["fake"].counts["messages"] == 0 and allowance(a)["remaining"] == 5
    r = a.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.34})
    assert r.status_code == 422 and env["fake"].counts == {"count_tokens": 0, "messages": 0}


def test_remaining_shared_and_overall_budgets_are_enforced(env, monkeypatch):
    from app import config, db

    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    with db.connect() as conn:  # $0.80 of the team's $1.00 already used: a $0.33 approval no longer fits
        conn.execute("INSERT INTO spend_ledger (id, model, status, reserved_usd, amount_usd, created_at, updated_at, user_id) VALUES ('sp_prev','claude-haiku-5-5','recorded',0.80,0.80,'t','t','u_x')")
    r = a.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.33})
    assert r.status_code == 402 and "shared" in r.json()["detail"] and "No request was sent" in r.json()["detail"]
    assert env["fake"].counts["messages"] == 0 and allowance(a)["remaining"] == 5


def test_concurrent_team_requests_never_exceed_one_dollar(env, monkeypatch):
    from app import config, db
    from app.llm import anthropic_client

    real = anthropic_client.count_prompt_tokens

    def slow_count(*a, **k):  # holds every full $0.33 reservation until all requests have been decided
        time.sleep(1.0)
        return real(*a, **k)

    monkeypatch.setattr(anthropic_client, "count_prompt_tokens", slow_count)
    with db.connect() as conn:  # $0.05 already spent: room for two $0.33 reservations, not three
        conn.execute("INSERT INTO spend_ledger (id, model, status, reserved_usd, amount_usd, created_at, updated_at, user_id) VALUES ('sp_prev','claude-haiku-5-5','recorded',0.05,0.05,'t','t','u_x')")
    users = [login(env["codes"][n]) for n in ("alice", "bob", "carol")]
    work = [(u, *new_project(u)) for u in users]
    barrier, codes, peak, started = threading.Barrier(3), [], [], []

    def go(u, pid, ids):
        barrier.wait()
        r = u.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.33})
        codes.append(r.status_code)
        if r.status_code == 202:
            started.append((u, r.json()["run"]["id"]))

    threads = [threading.Thread(target=go, args=w) for w in work]
    [t.start() for t in threads]
    [t.join() for t in threads]
    with sqlite3.connect(config.settings.db_path) as conn:
        peak.append(conn.execute("SELECT SUM(CASE WHEN status='recorded' THEN amount_usd ELSE reserved_usd END) FROM spend_ledger WHERE status!='released'").fetchone()[0])
    assert sorted(codes) == [202, 202, 402], codes
    assert peak[0] <= 1.0 + 1e-9
    for u, rid in started:  # let both runs finish inside this test
        assert wait_for_run(u, rid, timeout=30)["status"] == "completed"


def _failed_run(env, setup) -> tuple[dict, dict, object]:
    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    setup()
    r = start(a, pid, ids)
    assert r.status_code == 202, r.text
    return wait_for_run(a, r.json()["run"]["id"], timeout=30), a, pid


def test_overload_without_usage_is_unconfirmed_not_a_budget_problem(env):
    run, a, _ = _failed_run(env, lambda: setattr(env["fake"], "fail_messages", 529))
    assert run["status"] == "failed" and run["errorKind"] == "overloaded" and "529" in run["error"]
    assert "budget" not in run["error"].lower()
    assert run["stage"].startswith("Failed: Synthesising")  # where it stopped survives a reload
    b = run["billing"]
    assert b["status"] == "unverified" and b["amountUsd"] == 0 and b["reservedUsd"] > 0 and b["inputTokens"] == 0
    assert (run["usage"]["costUsd"] or 0) == 0  # no amount is attributed to Anthropic without reported usage
    assert env["fake"].counts["messages"] == 1  # never retried


def test_timeout_is_its_own_error_and_unconfirmed(env, monkeypatch):
    from app import config

    monkeypatch.setenv("MERIDIAN_REQUEST_TIMEOUT_S", "1")
    config.reload_settings()
    run, *_ = _failed_run(env, lambda: setattr(env["fake"], "delay", 2.5))
    assert run["errorKind"] == "timeout" and run["billing"]["status"] == "unverified" and run["stage"].startswith("Failed: Synthesising")
    assert env["fake"].counts["messages"] == 1, (env["fake"].counts, env["fake"].retry_counts, run["error"])


def test_provider_error_with_reported_usage_is_recorded_from_tokens(env):
    run, *_ = _failed_run(env, lambda: setattr(env["fake"], "stop_reason", "max_tokens"))
    assert run["status"] == "failed" and run["errorKind"] == "truncated"
    b = run["billing"]
    assert b["status"] == "recorded" and b["inputTokens"] > 0 and b["outputTokens"] == 4000 and b["amountUsd"] > 0
    assert abs(b["amountUsd"] - run["usage"]["costUsd"]) < 1e-9


def test_rate_limit_and_oversized_requests_are_not_charged(env):
    run, a, _ = _failed_run(env, lambda: setattr(env["fake"], "fail_messages", 429))
    assert run["errorKind"] == "rate_limit" and run["billing"]["status"] == "released" and allowance(a)["refunded"] == 1
    env["fake"].fail_messages = 413
    pid, ids = new_project(a, "Second")
    r = start(a, pid, ids)
    run2 = wait_for_run(a, r.json()["run"]["id"], timeout=30)
    assert run2["errorKind"] == "too_large" and run2["billing"]["status"] == "released"


def test_token_limit_is_refused_before_starting(env, monkeypatch):
    from app import config

    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    monkeypatch.setenv("MERIDIAN_MAX_INPUT_TOKENS", "2000")
    config.reload_settings()
    est = a.post(f"/api/projects/{pid}/analysis/estimate", json={"question": QUESTION, "sourceIds": ids})
    assert est.status_code == 422 and "No request was sent" in est.json()["detail"]
    r = a.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.05})
    assert r.status_code == 422 and env["fake"].counts == {"count_tokens": 0, "messages": 0} and allowance(a)["remaining"] == 5


def test_interrupted_run_keeps_its_stage_and_is_never_completed(env):
    from app import db, pipeline

    a = login(env["codes"]["alice"])
    pid, _ = new_project(a)
    with db.connect() as conn:
        conn.execute("INSERT INTO runs (id, project_id, seq, status, stage, provider, model, effort, prompt_version, question, source_ids, input_fingerprint, started_at) "
                     "VALUES ('run_int', ?, 9, 'running', 'Synthesising with Claude Haiku 5.5', 'anthropic', 'claude-haiku-5-5', '', 'x', ?, '[]', 'fp', 't')", (pid, QUESTION))
        conn.execute("INSERT INTO spend_ledger (id, run_id, model, status, reserved_usd, created_at, updated_at) VALUES ('sp_int','run_int','claude-haiku-5-5','reserved',0.2,'t','t')")
    pipeline.recover_interrupted_runs()
    run = a.get("/api/runs/run_int").json()
    assert run["status"] == "failed" and run["errorKind"] == "interrupted" and run["stage"] == "Failed: Synthesising with Claude Haiku 5.5"
    assert run["billing"]["status"] == "unverified"
    assert a.get(f"/api/projects/{pid}").json()["analysis"]["run"] is None  # a failed run never appears as an analysis


def test_successful_run_reports_its_recorded_charge(env):
    a = login(env["codes"]["alice"])
    pid, ids = new_project(a)
    r = start(a, pid, ids)
    run = wait_for_run(a, r.json()["run"]["id"], timeout=30)
    assert run["status"] == "completed" and run["billing"]["status"] == "recorded"
    assert abs(run["billing"]["amountUsd"] - run["usage"]["costUsd"]) < 1e-9 and run["billing"]["amountUsd"] <= 0.33
