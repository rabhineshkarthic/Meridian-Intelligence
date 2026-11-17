"""Preparing and scoring a REAL-industry analysis (the paid run itself always needs separate approval in the app).

prepare (free, read-only): the plan Meridian Intelligence would send (modules, tasks, maximum cost), document coverage, relevant
documents that would not reach the AI, publisher independence, and an answer-key template for the analyst to fill with
the facts a good analysis must contain (written before the run, from the documents, by a person).

score (free, read-only): compares a completed run with that answer key: key facts found in verified findings, citation
matching, single-source share, comparability, recommendation structure, corrections and analyst review. It reads a
database file in read-only mode, so it can score the live team database or a copy without changing either.

Usage (from backend/):
  .venv/bin/python -m eval.real_analysis prepare --db data/meridian.sqlite3 --project p_xxx --question "..." [--sources D1,D2] --out key.json
  .venv/bin/python -m eval.real_analysis score --db data/meridian.sqlite3 --run run_xxx --key key.json
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys


def _ro(db: str) -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{os.path.abspath(db)}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def prepare(db: str, project: str, question: str, sources: list[str] | None, out: str | None) -> dict:
    os.environ.setdefault("MERIDIAN_DATA_DIR", os.path.join(os.environ.get("TMPDIR", "/tmp"), "marketradar-prepare"))
    os.environ["MERIDIAN_PEER_LEDGER"] = ""
    from app.insight_checks import independence_group
    from app.llm.prompt import PromptDocument, PromptPassage
    from app.workflow import plan as P

    c = _ro(db)
    rows = [dict(r) for r in c.execute("SELECT * FROM sources WHERE project_id=? AND status!='Unreadable' ORDER BY CAST(SUBSTR(id,2) AS INTEGER)", (project,))]
    if sources:
        rows = [r for r in rows if r["id"] in sources]
    docs, groups = [], {}
    for s in rows:
        ps = [PromptPassage(r["id"], r["location"], r["text"]) for r in c.execute("SELECT id, location, text FROM passages WHERE project_id=? AND source_id=? ORDER BY seq", (project, s["id"]))]
        docs.append(PromptDocument(id=s["id"], title=s["title"], filename=s["filename"], type=s["type"], date=s["date"], publisher=s["publisher"], passages=ps, scope=s["region"] or ""))
        groups[s["id"]] = independence_group(s["publisher"], s.get("origin"))
    scope = json.loads((c.execute("SELECT scope FROM projects WHERE id=?", (project,)).fetchone() or ["[]"])[0] or "[]")
    geography = [x for x in scope if not any(ch.isdigit() for ch in x)]
    pl = P.plan(docs, question, geography, groups, "claude-haiku-5-5")
    report = {
        "project": project, "question": question, "documents": len(docs), "independentSources": pl["independentSources"],
        "maxCostUsd": pl["maxCostUsd"], "requests": pl["requests"],
        "modules": [{"key": m["key"], "status": m["status"], "reasons": m["reasons"][-1:]} for m in pl["modules"]],
        "unusedRelevant": pl.get("unusedRelevant", []),
        "documentsWithoutPublisher": [s["id"] for s in rows if not (s["publisher"] or "").strip()],
        "answerKeyTemplate": {
            "note": "Fill before the run, from the documents, by an analyst. Each fact: a short exact figure or phrase that must appear in a verified finding.",
            "facts": [], "competitors": [], "suppliers": [], "contradictions": [], "revisions": [], "insufficient_modules": [],
        },
    }
    if out:
        with open(out, "w") as f:
            json.dump(report["answerKeyTemplate"], f, indent=1)
    return report


def score(db: str, run_id: str, key_path: str) -> dict:
    c = _ro(db)
    run = c.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if not run:
        raise SystemExit("Run not found.")
    a = json.loads(run["analysis"] or "{}")
    key = json.load(open(key_path))
    findings = [f for f in a.get("findings", []) if f.get("evidenceStatus") != "insufficient"]
    text = " ".join(f["statement"] for f in findings)
    ev = [dict(r) for r in c.execute("SELECT match FROM evidence WHERE run_id=?", (run_id,))]
    reviews = {r["finding_id"]: r["status"] for r in c.execute("SELECT finding_id, status FROM reviews WHERE run_id=?", (run_id,))}
    names = {x["name"] for x in a.get("competitors", [])}
    b = a.get("benchmark") or {}
    compared = {cell["company"] for g in b.get("groups", []) for cell in g["cells"]}
    recs = a.get("recommendationDetails", [])
    single = sum(1 for f in findings if f.get("independentSources", 0) == 1)
    out = {
        "run": run_id, "status": run["status"], "outcome": run["outcome"], "costUsd": run["cost_usd"],
        "keyFactsFound": [x for x in key.get("facts", []) if x in text], "keyFactsMissing": [x for x in key.get("facts", []) if x not in text],
        "competitorsFound": [x for x in key.get("competitors", []) if x in names],
        "suppliersCompared": [x for x in key.get("suppliers", []) if x in compared],
        "citations": {"total": len(ev), "exact": sum(1 for e in ev if e["match"] == "exact")},
        "singleSourceFindings": f"{single} of {len(findings)}",
        "recommendationsWithOwnerRisksValidation": sum(1 for r in recs if r.get("owner") and r.get("risks") and r.get("validate")),
        "recommendations": len(recs),
        "analystReview": {"reviewed": sum(1 for s in reviews.values() if s != "pending"), "approved": sum(1 for s in reviews.values() if s == "verified"),
                          "findings": len(a.get("findings", []))},
        "modules": {m["key"]: m["status"] for m in (a.get("workflow") or {}).get("modules", [])},
    }
    out["keyFactRecall"] = f"{len(out['keyFactsFound'])} of {len(key.get('facts', []))}"
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("prepare")
    p1.add_argument("--db", required=True)
    p1.add_argument("--project", required=True)
    p1.add_argument("--question", required=True)
    p1.add_argument("--sources")
    p1.add_argument("--out")
    p2 = sub.add_parser("score")
    p2.add_argument("--db", required=True)
    p2.add_argument("--run", required=True)
    p2.add_argument("--key", required=True)
    a = ap.parse_args()
    if a.cmd == "prepare":
        r = prepare(a.db, a.project, a.question, a.sources.split(",") if a.sources else None, a.out)
    else:
        r = score(a.db, a.run, a.key)
    json.dump(r, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
