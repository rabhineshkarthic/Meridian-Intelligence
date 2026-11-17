"""Grand Synthesis: combines completed analyses of one project without re-running them, keeps the source analyses
unchanged, re-checks and traces every citation to the original passages, collapses duplicated evidence, and runs only
its own bounded synthesis tasks under the usual approval and spending rules. Scripted model only: nothing is sent."""
from __future__ import annotations

import hashlib
import html
import json
import re
import uuid

from tests.test_focus import DOCS, ev_project, run
from tests.test_workflow import EV_QUESTION, finish, ledger, tasks, wf  # noqa: F401 (wf is a fixture)

SYNTH_KINDS = {"themes", "cross", "strategy", "executive"}


def themes(model, xml, task):
    lines = re.findall(r"- (F\d+) \[([^;\]]+);", html.unescape(xml))
    by_module: dict[str, str] = {}
    for fid, mod in lines:
        by_module.setdefault(mod, fid)
    ids = list(by_module.values())
    recs = []
    if len(ids) >= 2:
        recs.append({"kind": "theme", "key": "S1", "title": "Consumers and prices connect", "text": "How the perspectives connect (scripted).",
                     "detail": "Why it matters.", "extra": "", "tags": ["type=causal", "strength=Medium"], "links": ids[:2], "cites": []})
    recs.append({"kind": "theme", "key": "S2", "title": "Unfounded", "text": "Rests on one finding only.", "detail": "", "extra": "",
                 "tags": ["type=gap"], "links": ids[:1], "cites": []})
    return json.dumps({"records": recs}), 800, False


# Each area's scripted findings come from passages about that area (a stand-in for the model reading the area's evidence).
AREA_WORDS = {"consumer": r"survey|buyers|consider|respondents|intent", "product": r"owners|service|quality|customis|promise",
              "pricing": r"price|discount|\$|cheaper|lease", "market": r"sales|units|share|registrations"}


def area_topic(word):
    def f(model, xml, task):
        keep = re.compile(AREA_WORDS[word], re.I)
        filtered = re.sub(r'<passage id="[^"]+" location="[^"]*">(.*?)</passage>', lambda mm: mm.group(0) if keep.search(html.unescape(mm.group(1))) else "",
                          xml, flags=re.S)
        return json.dumps(model._topic(filtered, task)), 1500, False
    return f


def setup(client, make, areas=(["consumer"], ["product"], ["competitors"], ["trends"], ["pricing"])):
    m = make("ev")
    m.script["themes"] = themes
    for word in AREA_WORDS:
        m.script[f"topic:{word}"] = area_topic(word)
    pid, ids = ev_project(client)
    runs = [run(client, pid, ids, a)[0] for a in areas]
    return m, pid, ids, runs


def snapshot(run_ids):
    from app import db

    with db.connect() as conn:
        out = {}
        for rid in run_ids:
            r = dict(conn.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone())
            ts = [tuple(x) for x in conn.execute("SELECT * FROM run_tasks WHERE run_id=? ORDER BY seq", (rid,))]
            ev = [tuple(x) for x in conn.execute("SELECT * FROM evidence WHERE run_id=? ORDER BY id", (rid,))]
            out[rid] = hashlib.sha256(json.dumps([r, ts, ev], default=str).encode()).hexdigest()
        return out


def synth(client, pid, run_ids, repair=False, amount=None):
    p = client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": run_ids})
    assert p.status_code == 200, p.text
    p = p.json()
    r = client.post(f"/api/projects/{pid}/synthesis", json={"runIds": run_ids, "confirmedMaxCostUsd": amount if amount is not None else p["maxCostUsd"],
                                                          "idempotencyKey": uuid.uuid4().hex, "repair": repair})
    assert r.status_code == 202, r.text
    return finish(client, r.json()["run"]["id"]), p


def test_candidates_list_eligible_analyses_with_focus_and_reasons(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make)
    c = client.get(f"/api/projects/{pid}/synthesis/candidates").json()
    assert [x["runId"] for x in c["analyses"]] == [r["id"] for r in runs]
    assert all(x["eligible"] and x["selectedByDefault"] for x in c["analyses"])
    assert [x["focus"] for x in c["analyses"]] == [["Consumer perspective"], ["Product & customer experience"], ["Competitors"], ["Market trends"], ["Pricing & positioning"]]


def test_plan_is_free_and_shows_coverage_warnings_tasks_and_cost(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make)
    before = len(m.calls)
    p = client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": [r["id"] for r in runs]}).json()
    assert len(m.calls) == before and not any(c.startswith("synth") for c in m.counts)  # planning sends nothing
    assert [t["kind"] for t in p["tasks"]] == ["themes", "cross", "strategy", "executive"]
    assert 0 < p["maxCostUsd"] <= 0.33 and p["importedFindings"] > 0
    assert [s["alias"] for s in p["synthesis"]["sources"]] == ["A1", "A2", "A3", "A4", "A5"]
    sel = {f["key"] for f in p["focus"]["selected"]}
    assert {"consumer", "product", "competitors", "trends", "pricing", "strategy"} <= sel and {f["key"] for f in p["focus"]["notSelected"]} == {"risks"}
    imported = [x for x in p["modules"] if x["reasons"] and x["reasons"][0].startswith("Verified material")]
    assert imported and all(not x["paid"] for x in imported)


def test_synthesis_combines_without_rerunning_and_never_changes_the_sources(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make)
    run_ids = [r["id"] for r in runs]
    before_snap = snapshot(run_ids)
    before = len(m.calls)
    r, p = synth(client, pid, run_ids)
    sent = [c["kind"] for c in m.calls[before:]]
    assert sorted(sent) == sorted(SYNTH_KINDS)  # four synthesis requests; none of the original analysis tasks re-sent
    assert snapshot(run_ids) == before_snap  # the source analyses are byte-for-byte unchanged
    assert r["outcome"] == "complete"
    ts = tasks(client, r["id"])
    assert all(t["costUsd"] == 0 and t["attempts"] == 0 for k, t in ts.items() if k.startswith("import."))
    view = client.get(f"/api/projects/{pid}").json()
    assert view["workflow"]["synthesis"]["sources"][0]["runId"] == run_ids[0]
    # Every synthesised finding names the earlier analysis and finding it comes from, and cites the original passages.
    passages = {e["passageId"] for s in view["sources"] for e in s["excerpts"]}
    for f in view["findings"]:
        assert f["origins"] and all(o["alias"].startswith("A") and o["findingId"].startswith("F") for o in f["origins"])
        assert all(link["excerptId"] for link in f["evidence"])
    assert passages
    th = view["synthesisThemes"]
    assert len(th) == 1 and len(th[0]["modules"]) == 2  # the one-finding theme was dropped
    assert any(d["kind"] == "theme" for d in view["analysis"]["validation"]["dropped"])
    from app import db

    with db.connect() as conn:
        links = conn.execute("SELECT source_run_id, alias FROM synthesis_sources WHERE run_id=? ORDER BY alias", (r["id"],)).fetchall()
    assert [tuple(x) for x in links] == [(rid, f"A{i}") for i, rid in enumerate(run_ids, start=1)]
    assert len(ledger(r["id"])) == 1 and ledger(r["id"])[0]["amount_usd"] <= p["maxCostUsd"] + 1e-9


def test_duplicated_evidence_is_not_counted_twice(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make, areas=(["consumer"], ["consumer"]))
    a1 = client.get(f"/api/projects/{pid}?run={runs[0]['id']}").json()
    r, p = synth(client, pid, [x["id"] for x in runs])
    assert p["synthesis"]["duplicatesMerged"] == p["synthesis"]["sources"][0]["findings"]  # every finding of A2 duplicates one of A1
    view = client.get(f"/api/projects/{pid}").json()
    assert len(view["findings"]) == len([f for f in a1["findings"] if f["evidenceStatus"] != "insufficient"])
    assert all({o["alias"] for o in f["origins"]} == {"A1", "A2"} for f in view["findings"])
    before = {f["statement"]: f["independence"]["independent"] for f in a1["findings"]}
    assert all(f["independence"]["independent"] == before[f["statement"]] for f in view["findings"])  # same documents: no extra corroboration


def test_only_completed_analyses_of_the_same_project_can_be_combined(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make, areas=(["consumer"], ["pricing"]))
    pid2, ids2 = ev_project(client, name="Other project")
    other = run(client, pid2, ids2, ["trends"])[0]
    bad = client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": [runs[0]["id"], other["id"]]})
    assert bad.status_code == 422 and "this project" in bad.json()["detail"]
    assert client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": [runs[0]["id"]]}).status_code == 422
    r, _ = synth(client, pid, [x["id"] for x in runs])
    c = {x["runId"]: x for x in client.get(f"/api/projects/{pid}/synthesis/candidates").json()["analyses"]}
    assert c[r["id"]]["eligible"] is False and "Grand Synthesis" in c[r["id"]]["reason"]
    again = client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": [runs[0]["id"], r["id"]]})
    assert again.status_code == 422


def test_earlier_analysis_without_focus_areas_can_be_combined(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make, areas=(["consumer"],))
    body = {"question": EV_QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.2, "idempotencyKey": uuid.uuid4().hex}
    legacy = finish(client, client.post(f"/api/projects/{pid}/workflow", json=body).json()["run"]["id"])  # the earlier planner, no focus
    p = client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": [runs[0]["id"], legacy["id"]]}).json()
    assert any("predate focus areas" in w for w in p["warnings"])
    r, _ = synth(client, pid, [runs[0]["id"], legacy["id"]])
    assert r["outcome"] == "complete"


def test_removed_document_is_excluded_and_disclosed(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make, areas=(["consumer"], ["pricing"]))
    view = client.get(f"/api/projects/{pid}?run={runs[0]['id']}").json()
    cited = sorted({e["sourceId"] for s in view["sources"] for e in s["excerpts"]})
    assert client.delete(f"/api/projects/{pid}/sources/{cited[0]}").status_code in (200, 204)
    p = client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": [x["id"] for x in runs]}).json()
    assert any("removed" in w for w in p["warnings"])
    r, _ = synth(client, pid, [x["id"] for x in runs])
    v = client.get(f"/api/projects/{pid}").json()
    assert all(e["sourceId"] != cited[0] for s in v["sources"] for e in s["excerpts"])


def test_synthesis_spending_is_capped_and_refused_without_approval(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make, areas=(["consumer"], ["pricing"]))
    body = {"runIds": [x["id"] for x in runs], "idempotencyKey": uuid.uuid4().hex}
    assert client.post(f"/api/projects/{pid}/synthesis", json=body).status_code == 428
    assert client.post(f"/api/projects/{pid}/synthesis", json={**body, "confirmedMaxCostUsd": 0.34}).status_code == 422
    before = len(m.calls)
    key = uuid.uuid4().hex
    p = client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": body["runIds"]}).json()
    first = client.post(f"/api/projects/{pid}/synthesis", json={**body, "idempotencyKey": key, "confirmedMaxCostUsd": p["maxCostUsd"]}).json()
    second = client.post(f"/api/projects/{pid}/synthesis", json={**body, "idempotencyKey": key, "confirmedMaxCostUsd": p["maxCostUsd"]}).json()
    assert second["duplicate"] is True and second["run"]["id"] == first["run"]["id"]
    finish(client, first["run"]["id"])
    assert len(m.calls) - before == 4  # one approval, one set of synthesis requests


def test_failed_synthesis_step_resumes_without_touching_imports_or_completed_steps(wf):
    client, make = wf
    m, pid, ids, runs = setup(client, make, areas=(["consumer"], ["pricing"], ["trends"]))
    m.script["strategy"] = lambda model, xml, task: ("not json", 300, False)
    r, _ = synth(client, pid, [x["id"] for x in runs])
    ts = tasks(client, r["id"])
    assert ts["strategy"]["status"] == "failed" and r["outcome"] == "incomplete"
    del m.script["strategy"]
    rp = client.post(f"/api/runs/{r['id']}/workflow/resume-plan", json={}).json()
    keys = [t["key"] for t in rp["tasks"]]
    assert "strategy" in keys and not any(k.startswith("import.") or k == "themes" for k in keys)
    before = len(m.calls)
    client.post(f"/api/runs/{r['id']}/workflow/resume", json={"confirmedMaxCostUsd": rp["maxCostUsd"], "idempotencyKey": uuid.uuid4().hex})
    done = finish(client, r["id"])
    assert done["outcome"] == "complete"
    assert set(c["kind"] for c in m.calls[before:]) <= {"strategy", "executive"}


def test_deleting_a_project_removes_its_analyses_but_keeps_spending_records(wf):
    from app import db

    client, make = wf
    m, pid, ids, runs = setup(client, make, areas=(["consumer"], ["pricing"]))
    r, _ = synth(client, pid, [x["id"] for x in runs])
    with db.connect() as conn:
        spent = conn.execute("SELECT COUNT(*), SUM(amount_usd) FROM spend_ledger").fetchone()
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM runs WHERE project_id=?", (pid,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM run_tasks WHERE run_id=?", (r["id"],)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM synthesis_sources WHERE run_id=?", (r["id"],)).fetchone()[0] == 0
        assert tuple(conn.execute("SELECT COUNT(*), SUM(amount_usd) FROM spend_ledger").fetchone()) == tuple(spent)  # the budget still counts it
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_project_identity_is_its_id_never_its_name(wf):
    """Same-named projects stay separate: a second one needs explicit confirmation and gets its own code; analyses of one
    are never combined with the other's, and each project lists only its own analyses."""
    client, make = wf
    m, pid, ids, runs = setup(client, make, areas=(["consumer"], ["pricing"]))
    name = client.get(f"/api/projects/{pid}").json()["name"]
    for variant in (name, f"  {name.upper()} ", name.replace("-", "—")):
        r = client.post("/api/projects", json={"name": variant})
        assert r.status_code == 409 and "already exists" in r.json()["detail"], r.text
    twin, twin_ids = ev_project(client)  # the shared helper confirms the duplicate explicitly
    assert twin != pid
    other = run(client, twin, twin_ids, ["product"])[0]
    summaries = {p["id"]: p for p in client.get("/api/projects").json()}
    assert summaries[pid]["name"] == summaries[twin]["name"] and summaries[pid]["code"] != summaries[twin]["code"]
    assert summaries[pid]["analyses"] == 2 and summaries[twin]["analyses"] == 1 and summaries[twin]["createdAt"]
    listed = {a["runId"] for a in client.get(f"/api/projects/{pid}/synthesis/candidates").json()["analyses"]}
    assert listed == {x["id"] for x in runs} and other["id"] not in listed
    r = client.post(f"/api/projects/{pid}/synthesis/plan", json={"runIds": [runs[0]["id"], other["id"]]})
    assert r.status_code == 422 and "other projects" in r.json()["detail"]
    r, _ = synth(client, pid, [x["id"] for x in runs])
    from app import db

    with db.connect() as conn:  # the Grand Synthesis is saved in the same project as the analyses it combines
        assert conn.execute("SELECT project_id FROM runs WHERE id=?", (r["id"],)).fetchone()[0] == pid
