"""Trust layer (read time): verification vocabulary, corrections beside statements, document coverage, neutral benchmark
ranks with market context, and review-pace disclosure. Offline; the saved analysis is never changed by any of it."""
from __future__ import annotations

import json

from tests.test_workflow import EV_QUESTION, ev_project, finish, start, wf  # noqa: F401  (fixture re-export)


def test_limitation_sentence_contradicting_module_status_gets_a_system_correction():
    from app import trust

    mods = [{"key": "executive", "label": "Executive intelligence synthesis", "status": "verified"},
            {"key": "competitors", "label": "Competitor analysis", "status": "limited"},
            {"key": "pricing", "label": "Pricing", "status": "incomplete"}]
    text = ("The competitor benchmark rests on one table. The executive synthesis was flagged as out of date and its tasks remain incomplete. "
            "Pricing tasks did not complete.")
    out = trust.limitation_corrections(text, mods)
    assert [c["statement"] for c in out] == ["The executive synthesis was flagged as out of date and its tasks remain incomplete."]
    assert out[0]["kind"] == "system" and out[0]["status"] == "active" and "kept unchanged" in out[0]["text"]
    # A true statement about an incomplete module, or a statement about limited evidence, is not "corrected".
    assert trust.limitation_corrections("Pricing tasks did not complete.", mods) == []
    assert trust.limitation_corrections("The competitor benchmark rests on limited evidence.", mods) == []


def test_benchmark_ranks_are_neutral_and_market_total_comes_from_the_same_table(client):
    from app import db, trust

    pid = client.post("/api/projects", json={"name": "Tables", "question": "How do brands compare?"}).json()["id"]
    table = ("Table 1 columns: Brand | Q3 2026 | Q3 2025 | YOY. Row: Alpha | 1,000 | 250 | 300.0%. Row: Beta | 5,000 | 6,000 | -16.7%. "
             "Row: Gamma | 800 | 1,600 | -50.0%. Row: Total | 6,800 | 7,850 | -13.4%.")
    with db.connect() as conn:
        conn.execute("INSERT INTO sources (pk, id, project_id, filename, stored_name, kind, title, publisher, type, date, reliability, region, size_bytes, sha256, pages, char_count, status, warnings, added_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (f"{pid}:D1", "D1", pid, "t.md", "D1.md", "md", "T", "", "Document", "", "Unrated", "", 1, "x", 0, 1, "Processed", "[]", db.now_iso()))
        conn.execute("INSERT INTO passages (id, project_id, source_id, seq, page, section, location, text) VALUES (?,?,?,?,?,?,?,?)", ("D1-1", pid, "D1", 1, None, None, "—", table))
        ev = {"D1-E1": {"sourceId": "D1", "passageId": "D1-1"}}
        cell = lambda i, name, v: {"id": f"M1.{i}", "competitorId": f"C{i}", "company": name, "value": v, "values": [v], "conflict": False, "display": f"{v}%",  # noqa: E731
                                   "text": "", "basis": "", "evidence": ["D1-E1"], "sourceIds": ["D1"], "position": None}
        b = {"groups": [{"id": "M1", "metric": "Sales growth", "unit": "% year over year", "period": "Q3 2026", "geography": "US", "direction": "higher",
                         "label": "x", "cells": [cell(1, "Alpha", 300.0), cell(2, "Beta", -16.7), cell(3, "Gamma", -50.0)], "basisDiffers": False, "notes": []}],
             "missing": [{"company": "Supplier Co", "metric": "Sales growth"}], "suppliers": [{"name": "Supplier Co", "basis": ""}]}
        out = trust.enrich_benchmark(conn, pid, b, ev)
    g = out["groups"][0]
    labels = {c["company"]: c["rankLabel"] for c in g["cells"]}
    assert labels == {"Alpha": "Highest of 3", "Beta": "2nd of 3", "Gamma": "Lowest of 3"}
    assert g["marketContext"]["display"] == "-13.4%" and g["marketContext"]["label"] == "Total"
    assert {c["company"]: c["vsMarket"] for c in g["cells"]} == {"Alpha": "above", "Beta": "below", "Gamma": "below"}
    assert next(c for c in g["cells"] if c["company"] == "Alpha")["smallBase"] and g["smallBaseNote"]
    assert out["missing"] == []  # a supplier's missing figure is not an evidence gap
    assert b["groups"][0]["cells"][0].get("rankLabel") is None  # the stored benchmark is not modified


def test_workflow_project_view_exposes_trust_coverage_and_corrections_without_changing_the_run(wf):
    client, make = wf
    m = make("ev")
    m.script["executive"] = lambda self, xml, task: (json.dumps({
        "takeaway": "Scripted takeaway.", "executive_summary": "Scripted summary [F1].",
        "limitations": "The executive synthesis is out of date and incomplete. Benchmark evidence is limited."}), 800, False)
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids[:2], EV_QUESTION, 0.2)["run"]["id"])
    from app import db

    with db.connect() as conn:
        saved = conn.execute("SELECT analysis FROM runs WHERE id=?", (run["id"],)).fetchone()[0]
    p = client.get(f"/api/projects/{pid}").json()
    # Verification vocabulary: module labels never say "verified" for a software step; citation checks are counted per finding.
    assert all("verified" not in x["statusLabel"].lower() for x in p["workflow"]["modules"])
    assert all(f["citationCheck"]["total"] >= 1 for f in p["findings"])
    # The AI's wrong limitation sentence is kept verbatim and a system correction targets exactly that sentence.
    assert p["aiLimitations"].startswith("The executive synthesis is out of date")
    sc = [c for c in p["corrections"] if c["kind"] == "system"]
    assert len(sc) == 1 and sc[0]["statement"] == "The executive synthesis is out of date and incomplete."
    # Coverage: uploaded, selected, sent and cited are distinct counts; the unselected document is reported.
    dc = p["documentCoverage"]
    assert (dc["uploaded"], dc["selected"]) == (len(ids), 2) and dc["sentToAi"] <= 2 and dc["cited"] <= dc["sentToAi"]
    assert "advantage" not in json.dumps(p["benchmark"]["groups"][0]["cells"][0].get("rankLabel", ""))
    # Analyst corrections: recorded, shown, resolved; the saved analysis is identical afterwards.
    r = client.post(f"/api/projects/{pid}/corrections", json={"runId": run["id"], "target": "finding", "targetId": "F1", "statement": "x",
                                                            "correction": "The figure refers to Q2, not Q3.", "by": "Tester"})
    assert r.status_code == 201
    cid = r.json()["id"]
    p = client.get(f"/api/projects/{pid}").json()
    assert any(c["id"] == cid and c["status"] == "active" and c["targetId"] == "F1" for c in p["corrections"])
    assert client.post(f"/api/projects/{pid}/corrections/{cid}/resolve", json={"resolution": "Confirmed with source"}).status_code == 200
    assert client.post(f"/api/projects/{pid}/corrections/{cid}/resolve", json={}).status_code == 404
    p = client.get(f"/api/projects/{pid}").json()
    assert next(c for c in p["corrections"] if c["id"] == cid)["status"] == "resolved"
    assert client.post(f"/api/projects/{pid}/corrections", json={"runId": "run_missing", "target": "other", "correction": "abc"}).status_code == 404
    with db.connect() as conn:
        assert conn.execute("SELECT analysis FROM runs WHERE id=?", (run["id"],)).fetchone()[0] == saved


def test_rapid_bulk_approval_is_disclosed(wf):
    client, make = wf
    make("ev")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids[:2], EV_QUESTION, 0.2)["run"]["id"])
    fids = [f["id"] for f in client.get(f"/api/projects/{pid}").json()["findings"]]
    for f in fids:
        assert client.put(f"/api/projects/{pid}/reviews/{f}", json={"status": "verified", "runId": run["id"]}).status_code == 200
    pace = client.get(f"/api/projects/{pid}").json()["reviewPace"]
    assert pace["decisions"] == len(fids) and pace["approved"] == len(fids)
    assert pace["rapid"] is (len(fids) >= 5) and (not pace["rapid"] or "rapid succession" in pace["note"])
