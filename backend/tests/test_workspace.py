"""Consolidated workspaces: analyses saved in separate projects (same name, different document collections and numbering)
are combined only after an explicit selection and a free compatibility and citation check. Documents are copied once per
identical file; the analyses are linked, never copied or changed; every citation reaches identical passage text through
the document map, and anything that cannot be mapped stops the operation. Scripted model only: nothing is sent."""
from __future__ import annotations

import uuid

from tests.test_focus import DOCS, ev_project, run
from tests.test_synthesis import snapshot, themes, area_topic, AREA_WORDS
from tests.test_workflow import finish, wf  # noqa: F401 (wf is a fixture)

QUESTION = "Based on the five perspectives, what should the company prioritise to sustain its momentum?"


def three_projects(client, make):
    m = make("ev")
    m.script["themes"] = themes
    for word in AREA_WORDS:
        m.script[f"topic:{word}"] = area_topic(word)
    names = list(DOCS)
    a, ida = ev_project(client, name="Volta — EV study | US 2026")
    b, idb = ev_project(client, docs={k: DOCS[k] for k in reversed(names)}, name="volta – EV study | US 2026")  # same name, other numbering
    c, idc = ev_project(client, docs={k: DOCS[k] for k in names[1:]}, name="Volta — EV study | US 2026")  # a subset
    runs = [run(client, a, ida, ["consumer"])[0], run(client, b, idb, ["product"])[0], run(client, c, idc, ["pricing"])[0],
            run(client, a, ida, ["competitors", "trends", "risks", "strategy", "consumer", "product", "pricing"])[0]]  # an extra one
    return m, (a, b, c), runs


def ledger():
    from app import db

    with db.connect() as conn:
        return [tuple(r) for r in conn.execute("SELECT * FROM spend_ledger ORDER BY id")]


def test_matching_projects_are_listed_but_never_grouped_automatically(wf):
    client, make = wf
    m, (a, b, c), runs = three_projects(client, make)
    other, _ = ev_project(client, name="Unrelated study")
    got = client.get(f"/api/projects/{b}/synthesis/matching").json()
    assert {p["projectId"] for p in got["projects"]} == {a, b, c} and got["subject"].casefold() == "volta" and not got["workspaces"]
    assert other not in {p["projectId"] for p in got["projects"]}
    labels = {x["label"] for p in got["projects"] for x in p["analyses"]}
    assert all(lbl.split()[0].startswith("VES") for lbl in labels)  # project code + run: four "R1"s stay distinguishable


def test_workspace_copies_documents_once_links_analyses_and_keeps_originals(wf):
    from app import db

    client, make = wf
    m, (a, b, c), runs = three_projects(client, make)
    chosen = [r["id"] for r in runs[:3]]  # the extra all-areas analysis is not selected
    snap, spent, calls = snapshot([r["id"] for r in runs]), ledger(), len(m.calls)
    pv = client.post(f"/api/projects/{a}/synthesis/workspace/preview", json={"runIds": chosen}).json()
    assert pv["ready"] and not pv["blockers"], pv
    assert len(pv["documents"]) == len(DOCS) and pv["duplicateDocuments"] == pv["documentReferences"] - len(DOCS) > 0
    r = client.post(f"/api/projects/{a}/synthesis/workspace", json={"runIds": chosen})
    assert r.status_code == 201, r.text
    ws = r.json()["projectId"]
    assert r.json()["name"].endswith("· Consolidated workspace") and r.json()["documents"] == len(DOCS)
    assert len(m.calls) == calls and ledger() == spent and snapshot([x["id"] for x in runs]) == snap  # free, originals unchanged
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM runs WHERE project_id=?", (ws,)).fetchone()[0] == 0  # linked, not copied
        assert conn.execute("SELECT COUNT(DISTINCT sha256) FROM sources WHERE project_id=?", (ws,)).fetchone()[0] == len(DOCS)
        # Every cited passage reaches identical text through the document map.
        for link in conn.execute("SELECT * FROM workspace_links WHERE workspace_id=?", (ws,)):
            dmap = db.loads(link["doc_map"])
            a_ = db.loads(conn.execute("SELECT analysis FROM runs WHERE id=?", (link["source_run_id"],)).fetchone()[0])
            for e in a_["evidence"].values():
                sid, suf = e["passageId"].split("-", 1)
                old = conn.execute("SELECT text FROM passages WHERE project_id=? AND id=?", (link["source_project_id"], e["passageId"])).fetchone()[0]
                new = conn.execute("SELECT text FROM passages WHERE project_id=? AND id=?", (ws, f"{dmap[sid]}-{suf}")).fetchone()[0]
                assert old == new and e["quote"][:20].lower() in new.lower()
    cands = client.get(f"/api/projects/{ws}/synthesis/candidates").json()
    assert cands["workspace"] and [x["runId"] for x in cands["analyses"]] == chosen and runs[3]["id"] not in {x["runId"] for x in cands["analyses"]}
    assert all(x["linked"] and x["eligible"] and x["projectId"] in (a, b, c) for x in cands["analyses"])
    # A second workspace of the same name is listed so the analyst can open it instead.
    assert client.get(f"/api/projects/{a}/synthesis/matching").json()["workspaces"][0]["projectId"] == ws

    # Grand Synthesis in the workspace: imports re-checked (none rejected), the question and three recommendations as asked.
    p = client.post(f"/api/projects/{ws}/synthesis/plan", json={"runIds": chosen, "question": QUESTION, "recommendations": 3}).json()
    assert p["rejectedQuotations"] == 0 and p["importedFindings"] > 0 and p["question"] == QUESTION, p.get("warnings")
    assert [s["runLabel"].split()[0][:3] for s in p["synthesis"]["sources"]] == ["VES"] * 3
    s = client.post(f"/api/projects/{ws}/synthesis", json={"runIds": chosen, "question": QUESTION, "recommendations": 3,
                                                           "confirmedMaxCostUsd": p["maxCostUsd"], "idempotencyKey": uuid.uuid4().hex})
    assert s.status_code == 202, s.text
    done = finish(client, s.json()["run"]["id"])
    assert done["status"] == "completed"
    view = client.get(f"/api/projects/{ws}").json()
    # The scripted model links two recommendations to findings: the shortfall against the three requested is disclosed.
    assert len(view["recommendationDetails"]) == 2 and any("2 of the 3 requested" in g["text"] for g in view["evidenceGaps"])
    p1 = client.post(f"/api/projects/{ws}/synthesis/plan", json={"runIds": chosen, "recommendations": 1}).json()
    s1 = client.post(f"/api/projects/{ws}/synthesis", json={"runIds": chosen, "recommendations": 1, "confirmedMaxCostUsd": p1["maxCostUsd"],
                                                            "idempotencyKey": uuid.uuid4().hex})
    finish(client, s1.json()["run"]["id"])
    assert [r["title"] for r in client.get(f"/api/projects/{ws}").json()["recommendationDetails"]] == ["Protect share with targeted pricing"]
    with db.connect() as conn:
        assert {r[0] for r in conn.execute("SELECT source_run_id FROM synthesis_sources WHERE run_id=?", (done["id"],))} == set(chosen)
        assert conn.execute("SELECT project_id FROM runs WHERE id=?", (done["id"],)).fetchone()[0] == ws
    assert snapshot([x["id"] for x in runs]) == snap


def test_unmappable_citation_or_different_subject_stops_and_changes_nothing(wf):
    from app import db

    client, make = wf
    m, (a, b, c), runs = three_projects(client, make)
    other, ido = ev_project(client, name="Another subject entirely")
    x = run(client, other, ido, ["consumer"])[0]
    with db.connect() as conn:
        before = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    r = client.post(f"/api/projects/{a}/synthesis/workspace", json={"runIds": [runs[0]["id"], x["id"]]})
    assert r.status_code == 422 and "confirm that they study the same" in r.json()["detail"]
    pv = client.post(f"/api/projects/{a}/synthesis/workspace/preview", json={"runIds": [runs[0]["id"], x["id"]], "confirmSubject": True}).json()
    assert pv["ready"] and any("different names" in w for w in pv["warnings"])
    # A cited passage that no longer contains its quotation: the consolidation stops, nothing is created.
    with db.connect() as conn:
        e = next(iter(db.loads(conn.execute("SELECT analysis FROM runs WHERE id=?", (runs[1]["id"],)).fetchone()[0])["evidence"].values()))
        conn.execute("UPDATE passages SET text='altered' WHERE project_id=? AND id=?", (b, e["passageId"]))
    r = client.post(f"/api/projects/{a}/synthesis/workspace", json={"runIds": [r_["id"] for r_ in runs[:3]]})
    assert r.status_code == 422 and "no longer matches" in r.json()["detail"]
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == before
        assert conn.execute("SELECT COUNT(*) FROM workspace_links").fetchone()[0] == 0
    # A Grand Synthesis never takes an analysis of another project that is not linked to it.
    r = client.post(f"/api/projects/{a}/synthesis/plan", json={"runIds": [runs[0]["id"], runs[2]["id"]]})
    assert r.status_code == 422
