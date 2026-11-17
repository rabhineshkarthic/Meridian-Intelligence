"""Meridian Intelligence focus areas: the selection alone decides which tasks run (plus disclosed supporting tasks), every
one of the 127 combinations completes offline, unselected areas are reported as not assessed (never failed), and the
optional repair attempt stays within the approval and never retries a timeout. Scripted model only: nothing is sent."""
from __future__ import annotations

import itertools
import json
import uuid

import pytest

from tests.test_workflow import EV_DOCS, EV_QUESTION, ev_project as _ev_project, finish, modules, tasks, wf  # noqa: F401 (wf is a fixture)

# The EV corpus plus one customer-experience survey, so every focus area has evidence.
CX = """# Electric vehicle ownership experience study 2026

Owners rated product quality and reliability of their electric vehicles at 812 points in 2026, up from 798 in 2025, according to the survey.

Service experience remains the weakest area: 31% of owners reported a service visit that took longer than promised, and complaints about software updates rose in 2026.

Customers who could customise features through the app reported higher satisfaction, and 44% said the product delivered on the brand's promise.
"""
DOCS = {**EV_DOCS, "cx-study.md": ("J.D. Power", "United States", CX)}


def ev_project(client, docs=None, **kw):
    return _ev_project(client, docs=docs or DOCS, **kw)

FOCUS = ("competitors", "trends", "risks", "strategy", "consumer", "product", "pricing")
COMBOS = [list(c) for n in range(1, 8) for c in itertools.combinations(FOCUS, n)]


def plan(client, pid, ids, focus):
    r = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids, "focus": focus})
    assert r.status_code == 200, r.text
    return r.json()


def run(client, pid, ids, focus, amount=None, repair=False):
    p = plan(client, pid, ids, focus)
    body = {"question": EV_QUESTION, "sourceIds": ids, "focus": focus, "repair": repair, "idempotencyKey": uuid.uuid4().hex,
            "confirmedMaxCostUsd": amount if amount is not None else (p["repairMaxCostUsd"] if repair else p["maxCostUsd"])}
    r = client.post(f"/api/projects/{pid}/workflow", json=body)
    assert r.status_code == 202, r.text
    return finish(client, r.json()["run"]["id"]), p


def allowed(focus):
    from app.workflow.plan import focus_modules

    return set(focus_modules(focus)[0])


def test_count_of_combinations():
    assert len(COMBOS) == 127


def test_every_combination_plans_only_selected_and_disclosed_supporting_tasks(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    for focus in COMBOS:
        p = plan(client, pid, ids, focus)
        ok = allowed(focus)
        mods = {x["key"]: x for x in p["modules"]}
        assert {t["module"] for t in p["tasks"]} <= ok, focus
        for k, x in mods.items():
            if k == "sources":
                continue
            if k in ok:
                assert x["status"] in ("planned", "insufficient"), (focus, k)
                assert x["reasons"] and (x["reasons"][0].startswith("Selected focus area") or x["reasons"][0].startswith("Supporting task")), (focus, k)
            else:
                assert x["status"] == "not_selected" and not x["tasks"], (focus, k)
        assert [f["key"] for f in p["focus"]["selected"]] == [f for f in FOCUS if f in focus]
        assert {f["key"] for f in p["focus"]["notSelected"]} == set(FOCUS) - set(focus)
        assert p["deliverables"] and p["maxCostUsd"] <= p["repairMaxCostUsd"] <= 0.33
    assert m.calls == [] and m.counts == []  # planning is free


def test_consumer_only_sends_only_consumer_cross_check_and_summary(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    r, p = run(client, pid, ids, ["consumer"])
    assert r["outcome"] == "complete"
    assert sorted(c["which"] for c in m.calls) == ["cross", "executive", "topic:consumer"]
    supporting = {x["key"]: x["reasons"][0] for x in p["modules"] if x.get("supporting")}
    assert set(supporting) == {"crosssource", "executive"} and all(v.startswith("Supporting task") for v in supporting.values())
    mods = modules(client, r["id"])
    assert mods["consumers"]["status"] in ("verified", "limited")
    for k in ("market", "competitors", "pricing", "regulation", "product", "strategy"):
        assert mods[k]["status"] == "not_selected" and mods[k]["statusLabel"] == "Not assessed (not selected)"
    # Every task was told its scope, including what it does not assess.
    assert all("<analysis_scope>" in c["task"] and "Not assessed in this analysis" in c["task"] for c in m.calls)
    view = client.get(f"/api/projects/{pid}").json()
    assert all(f["module"] == "consumers" for f in view["findings"])
    assert view["workflow"]["scope"]["selected"][0]["key"] == "consumer"


def test_competitors_and_pricing_without_market_or_strategy(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    r, _ = run(client, pid, ids, ["competitors", "pricing"])
    kinds = {c["which"] for c in m.calls}
    assert {"roster", "facts", "profiles", "topic:pricing", "executive"} <= kinds
    assert not kinds & {"topic:market", "topic:consumer", "topic:risks", "strategy", "topic:product", "topic:strategic"}
    assert r["outcome"] == "complete"


def test_strategy_alone_runs_one_disclosed_evidence_scan(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    r, p = run(client, pid, ids, ["strategy"])
    scan = next(x for x in p["modules"] if x["key"] == "strategyscan")
    assert scan["supporting"] and "Strategy needs evidence" in scan["reasons"][0]
    assert sorted(c["which"] for c in m.calls) == ["cross", "executive", "strategy", "topic:strategic"]
    ts = tasks(client, r["id"])
    assert ts["strategy"]["status"] == "completed" and r["outcome"] == "complete"
    view = client.get(f"/api/projects/{pid}").json()
    assert view["recommendations"]


def test_all_seven_runs_every_module(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    r, _ = run(client, pid, ids, list(FOCUS))
    mods = modules(client, r["id"])
    assert r["outcome"] == "complete"
    for k in ("market", "competitors", "consumers", "pricing", "regulation", "product", "crosssource", "strategy", "executive"):
        assert mods[k]["status"] in ("verified", "limited", "insufficient"), (k, mods[k])
    assert "strategyscan" not in mods  # evidence areas are selected: no scan
    assert {"topic:market", "topic:consumer", "topic:pricing", "topic:risks", "topic:product", "roster", "strategy", "executive"} <= {c["which"] for c in m.calls}


def test_every_combination_completes_end_to_end_with_only_its_tasks(wf, monkeypatch):
    from app import config

    monkeypatch.setenv("MERIDIAN_BUDGET_USD", "1000")  # 127 scripted runs in a temporary database; no real spending exists here
    config.reload_settings()
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    for focus in COMBOS:
        before = len(m.calls)
        r, _ = run(client, pid, ids, focus)
        assert r["outcome"] == "complete", (focus, r.get("stage"))
        d = client.get(f"/api/runs/{r['id']}/workflow").json()
        ok = allowed(focus)
        assert all(t["module"] in ok for t in d["tasks"]), focus
        assert all(t["attempts"] <= 1 for t in d["tasks"]), focus  # no task sent twice
        for x in d["modules"]:
            if x["key"] not in ok and x["key"] != "sources":
                assert x["status"] == "not_selected", (focus, x)
            elif x["key"] != "sources":
                assert x["status"] not in ("failed", "incomplete", "not_started"), (focus, x)
        assert len(m.calls) - before == sum(t["attempts"] for t in d["tasks"])


def _implications_only(model, xml, task):
    data = model._strategy(xml, task)
    return json.dumps({"implications": [r for r in data["records"] if r["kind"] == "implication"], "recommendations": [], "open_questions": []}), 900, False


def _split(model, xml, task):
    data = model._strategy(xml, task)
    by = lambda k: [{x: v for x, v in r.items() if x != "kind"} for r in data["records"] if r["kind"] == k]  # noqa: E731
    return json.dumps({"recommendations": by("recommendation"), "implications": by("implication"), "open_questions": by("open_question")}), 1500, False


def test_split_strategy_output_is_parsed_into_its_record_kinds(wf):
    client, make = wf
    m = make("ev")
    m.script["strategy"] = _split
    pid, ids = ev_project(client)
    r, _ = run(client, pid, ids, ["trends", "pricing", "strategy"])
    ts = tasks(client, r["id"])
    assert ts["strategy"]["status"] == "completed" and ts["strategy"]["counts"] == {"implication": 2, "recommendation": 3, "open_question": 1}
    assert r["outcome"] == "complete"


def test_shortfall_without_repair_stops_with_a_resumable_partial(wf):
    client, make = wf
    m = make("ev")
    m.script["strategy"] = _implications_only
    pid, ids = ev_project(client)
    r, _ = run(client, pid, ids, ["trends", "pricing", "strategy"])
    assert tasks(client, r["id"])["strategy"]["status"] == "partial" and r["outcome"] == "incomplete"
    assert sum(1 for c in m.calls if c["which"] == "strategy") == 1


def test_opt_in_repair_completes_the_analysis_within_the_approval(wf):
    client, make = wf
    m = make("ev")
    state = {"n": 0}

    def first_short(model, xml, task):
        state["n"] += 1
        return _implications_only(model, xml, task) if state["n"] == 1 else _split(model, xml, task)
    m.script["strategy"] = first_short
    pid, ids = ev_project(client)
    r, p = run(client, pid, ids, ["trends", "pricing", "strategy"], repair=True)
    ts = tasks(client, r["id"])
    assert ts["strategy"]["status"] == "completed" and ts["strategy"]["attempts"] == 2 and r["outcome"] == "complete"
    assert sum(1 for c in m.calls if c["which"] == "strategy") == 2
    assert all(t["attempts"] <= 1 for k, t in ts.items() if k != "strategy")  # completed tasks are never repeated
    # The executive summary is written after the repaired strategy: never out of date, no resume needed.
    order = [c["which"] for c in m.calls]
    assert order.index("executive") > max(i for i, w in enumerate(order) if w == "strategy")
    from tests.test_workflow import ledger

    led = ledger(r["id"])
    assert len(led) == 1 and led[0]["amount_usd"] <= p["repairMaxCostUsd"] + 1e-9


def test_repair_never_retries_timeouts_or_uncertain_billing(wf):
    from app.llm.anthropic_client import LLMError

    client, make = wf
    m = make("ev")

    def timeout(model, xml, task):
        raise LLMError("timeout", "Timed out.")
    m.script["strategy"] = timeout
    pid, ids = ev_project(client)
    r, _ = run(client, pid, ids, ["trends", "pricing", "strategy"], repair=True)
    ts = tasks(client, r["id"])
    assert ts["strategy"]["status"] == "uncertain" and ts["strategy"]["attempts"] == 1
    assert sum(1 for c in m.calls if c["which"] == "strategy") == 1


def test_repair_of_unusable_output_is_sent_once_only(wf):
    client, make = wf
    m = make("ev")
    m.script["topic:pricing"] = lambda model, xml, task: ("not json at all", 200, False)
    pid, ids = ev_project(client)
    r, _ = run(client, pid, ids, ["pricing", "trends"], repair=True)
    ts = tasks(client, r["id"])
    assert ts["pricing"]["status"] == "failed" and ts["pricing"]["attempts"] == 2
    assert sum(1 for c in m.calls if c["which"] == "topic:pricing") == 2


def test_repair_is_not_sent_when_it_does_not_fit_the_approval(wf):
    client, make = wf
    m = make("ev")
    m.script["strategy"] = _implications_only
    pid, ids = ev_project(client)
    p = plan(client, pid, ids, ["trends", "pricing", "strategy"])
    r, _ = run(client, pid, ids, ["trends", "pricing", "strategy"], amount=p["maxCostUsd"], repair=True)
    ts = tasks(client, r["id"])
    # Approved only the base maximum: the repair either fits or is reported as not sent; the partial result is kept.
    assert ts["strategy"]["status"] in ("partial", "completed")
    from tests.test_workflow import ledger

    assert ledger(r["id"])[0]["amount_usd"] <= p["maxCostUsd"] + 1e-9


def test_area_without_evidence_is_refused_before_anything_is_sent(wf):
    client, make = wf
    m = make("ev")
    pid, ids = _ev_project(client)  # the EV corpus alone has no product or service-experience passages
    p = plan(client, pid, ids, ["product"])
    assert {x["key"]: x for x in p["modules"]}["product"]["status"] == "insufficient" and not p["tasks"]
    r = client.post(f"/api/projects/{pid}/workflow", json={"question": EV_QUESTION, "sourceIds": ids, "focus": ["product"],
                                                           "confirmedMaxCostUsd": 0.05, "idempotencyKey": uuid.uuid4().hex})
    assert r.status_code == 422 and "No request was sent" in r.json()["detail"] and m.calls == []


def test_unknown_focus_area_is_refused(wf):
    client, make = wf
    make("ev")
    pid, ids = ev_project(client)
    r = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids, "focus": ["weather"]})
    assert r.status_code == 422
    r = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids, "focus": []})
    assert r.status_code == 422


@pytest.mark.parametrize("focus", [["risks"], ["product"], ["competitors"]])
def test_single_area_reports_are_standalone(wf, focus):
    client, make = wf
    make("ev")
    pid, ids = ev_project(client)
    r, _ = run(client, pid, ids, focus)
    assert r["outcome"] == "complete"
    view = client.get(f"/api/projects/{pid}").json()
    assert view["executiveSummary"] or view["takeaway"]
