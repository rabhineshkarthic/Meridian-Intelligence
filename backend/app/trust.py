"""Read-time trust layer: what each part of a saved analysis has (and has not) been checked for, corrections shown beside
the statements they correct, document coverage, and a neutral reading of the like-for-like benchmark.

Nothing here changes a saved analysis or calls a model. Everything is derived from the stored run, its tasks, its evidence
and analyst records each time the project is read, so historical runs gain the clearer presentation without being altered.

Vocabulary (kept distinct on every screen and in the report):
- workflow completed: the software task ran and its output passed the contract checks;
- citation matched: the quoted words were found in the extracted source text (not proof the claim is true);
- independently corroborated: supporting quotations from two or more independent organisations;
- AI-generated interpretation: anything the model wrote beyond the quoted words;
- analyst reviewed / analyst approved: a recorded analyst decision (approved = marked verified);
- incomplete or uncertain: the module or task did not finish, or billing/outcome is not known.
"""
from __future__ import annotations

import re

from app import db
from app.workflow import checks as C

MODULE_STATUS_LABELS = {
    "verified": "Completed · citations matched", "limited": "Completed with limitations", "incomplete": "Incomplete · resumable",
    "insufficient": "Insufficient evidence", "failed": "Failed", "not_started": "Not started", "not_applicable": "Not applicable",
    "not_selected": "Not assessed (not selected)",
}

# ── Corrections ───────────────────────────────────────────────────────────────

_MODULE_WORDS = {
    "market": r"market (?:size|performance|trend)s?|market module",
    "competitors": r"competitor|benchmark",
    "consumers": r"consumer|customer",
    "pricing": r"pric",
    "regulation": r"regulat|polic",
    "crosssource": r"cross-source|contradiction",
    "strategy": r"strateg|recommendation",
    "executive": r"executive|synthesis|summary",
}
_NEGATIVE = re.compile(r"\b(incomplete|out of date|outdated|failed|did not (?:complete|run|finish)|not (?:completed|started|finished|run)|missing|stale|was flagged)\b", re.I)
_OK_STATUSES = ("verified", "limited")


def limitation_corrections(limitations: str, modules: list[dict]) -> list[dict]:
    """System corrections for the AI-stated limitations: a sentence that says a module is incomplete, failed or out of date
    while Meridian Intelligence's recorded status for that module is completed. The AI text is kept; the correction sits beside it."""
    if not limitations or not modules:
        return []
    status = {m["key"]: m for m in modules}
    out = []
    for sent in re.split(r"(?<=[.;])\s+", limitations.strip()):
        if not _NEGATIVE.search(sent):
            continue
        named = [k for k, rx in _MODULE_WORDS.items() if re.search(rx, sent, re.I) and k in status]
        if not named:
            continue
        wrong = [status[k] for k in named if status[k]["status"] in _OK_STATUSES]
        if wrong and len(wrong) == len(named):
            out.append({
                "id": f"SC-{len(out) + 1}", "kind": "system", "target": "aiLimitations", "status": "active", "statement": sent,
                "text": "Inaccurate: Meridian Intelligence's recorded status is " + "; ".join(f"{m['label']}: {MODULE_STATUS_LABELS.get(m['status'], m['status']).lower()}" for m in wrong)
                        + ". The AI wrote this sentence before or without that status; its text is kept unchanged.",
                "author": "Meridian Intelligence consistency check", "at": None,
            })
    return out


def stored_corrections(conn, run_id: str) -> list[dict]:
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='corrections'").fetchone():
        return []
    return [{"id": r["id"], "kind": r["kind"], "target": r["target"], "targetId": r["target_id"], "status": r["status"],
             "statement": r["statement"], "text": r["correction"], "author": r["author"], "at": r["created_at"],
             "resolvedAt": r["resolved_at"], "resolution": r["resolution"]}
            for r in conn.execute("SELECT * FROM corrections WHERE run_id=? ORDER BY created_at DESC", (run_id,))]


def classify_notes(conn, run: dict, notes: list[dict]) -> list[dict]:
    """Meridian Intelligence notes on a workflow run, newest first. A note written before the run's latest approval was settled
    describes a problem that later work addressed: it is history ("resolved"), not a current issue."""
    last = conn.execute("SELECT MAX(created_at) FROM workflow_auth WHERE run_id=?", (run["id"],)).fetchone()[0] if \
        conn.execute("SELECT 1 FROM sqlite_master WHERE name='workflow_auth'").fetchone() else None
    out = []
    for n in sorted(notes, key=lambda x: x.get("at") or "", reverse=True):
        out.append({**n, "state": "resolved" if last and (n.get("at") or "") < last else "current"})
    return out


# ── Coverage: uploaded, selected, indexed, sent, cited ────────────────────────


def document_coverage(conn, project_id: str, run: dict | None, src_rows: list[dict], passage_counts: dict[str, int], evidence: dict) -> dict:
    selected = db.loads(run["source_ids"], []) if run else []
    indexed = [s["id"] for s in src_rows if s["status"] != "Unreadable" and passage_counts.get(s["id"], 0) > 0]
    sent: dict[str, int] = {}
    unused_relevant: list[dict] = []
    if run and run.get("raw_format") == "workflow-v1":
        for t in conn.execute("SELECT params FROM run_tasks WHERE run_id=?", (run["id"],)):
            for pid in (db.loads(t["params"], {}) or {}).get("passageIds") or []:
                sid = pid.split("-")[0]
                sent[sid] = sent.get(sid, 0) + 1
        plan = (db.loads(run.get("raw_output"), {}) or {}).get("plan", {})
        unused_relevant = [x for x in plan.get("unusedRelevant", []) if x.get("sourceId") not in sent]
    elif run:
        sel = db.loads(run.get("selection"), None) or {}
        ids = sel.get("passageIds")
        if ids:
            for pid in ids:
                sid = pid.split("-")[0]
                sent[sid] = sent.get(sid, 0) + 1
        else:  # whole documents were sent
            sent = {s: passage_counts.get(s, 0) for s in selected}
    cited: dict[str, int] = {}
    for e in evidence.values():
        cited[e["sourceId"]] = cited.get(e["sourceId"], 0) + 1
    title = {s["id"]: s["title"] for s in src_rows}
    not_sent = [{"sourceId": s, "title": title.get(s, s)} for s in selected if s not in sent]
    sent_not_cited = [{"sourceId": s, "title": title.get(s, s), "passagesSent": sent[s]} for s in selected if s in sent and s not in cited]
    return {
        "uploaded": len(src_rows), "indexed": len(indexed), "selected": len(selected),
        "sentToAi": len([s for s in selected if s in sent]), "cited": len([s for s in selected if s in cited]),
        "passagesIndexed": sum(passage_counts.get(s, 0) for s in selected), "passagesSent": sum(sent.get(s, 0) for s in selected),
        "notSent": not_sent, "sentNotCited": sent_not_cited, "unusedRelevant": unused_relevant,
        "perSource": {s: {"sent": sent.get(s, 0), "cited": cited.get(s, 0), "indexed": passage_counts.get(s, 0)} for s in selected},
    }


# ── Benchmark: neutral ranking, market context, small bases ───────────────────

_ROW_SPLIT = re.compile(r"\.\s+Row:\s+|\s+Row:\s+")
_TOTAL_ROW = re.compile(r"^\s*(total|all\b|industry|overall|market total|segment total)", re.I)
_CHANGE = re.compile(r"growth|change|yoy|year[- ]on[- ]year|increase|decrease|decline|y/y", re.I)


def parse_table(text: str) -> tuple[str, list[list[str]]] | None:
    m = re.match(r"(Table \d+) columns: (.*?)\.\s+Row:\s+(.*)$", text or "", re.S)
    if not m:
        return None
    rows = [r.strip().rstrip(".") for r in _ROW_SPLIT.split("Row: " + m.group(3))]
    return f"{m.group(1)}|{m.group(2)}", [[c.strip() for c in r.replace("Row: ", "", 1).split(" | ")] for r in rows if r]


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def enrich_benchmark(conn, project_id: str, b: dict | None, evidence: dict) -> dict | None:
    """Replaces "advantage / gap" wording with a neutral rank within the compared cells, adds the market-wide value when
    the same table states one (e.g. a Total row in the same column), and flags growth rates that suggest a small base.
    The stored benchmark is unchanged; these are display fields computed from the cited passages."""
    if not b:
        return b
    suppliers = {C.norm_name(x["name"]) for x in b.get("suppliers") or []}
    b = {**b, "groups": [dict(g) for g in b.get("groups", [])],
         # Suppliers are excluded from comparison by design, so their missing figures are not evidence gaps.
         "missing": [m for m in b.get("missing", []) if C.norm_name(m.get("company", "")) not in suppliers]}
    table_cache: dict[tuple[str, str], list[list[str]]] = {}

    def table_rows(source_id: str, key: str) -> list[list[str]]:
        if (source_id, key) not in table_cache:
            rows: list[list[str]] = []
            head = key.split("|", 1)[1]
            for r in conn.execute("SELECT text FROM passages WHERE project_id=? AND source_id=? AND text LIKE ? ORDER BY seq",
                                  (project_id, source_id, f"{key.split('|')[0]} columns: %")):
                t = parse_table(r["text"])
                if t and t[0].split("|", 1)[1] == head:
                    rows += t[1]
            table_cache[(source_id, key)] = rows
        return table_cache[(source_id, key)]

    for g in b["groups"]:
        cells = [dict(c) for c in g["cells"]]
        g["cells"] = cells
        clean = [c for c in cells if not c.get("conflict") and c.get("value") is not None]
        n = len(clean)
        if g.get("direction") in ("higher", "lower") and n >= 2:
            ordered = sorted(clean, key=lambda c: -c["value"] if g["direction"] == "higher" else c["value"])
            for c in clean:
                rank = 1 + sum(1 for x in ordered if (x["value"] > c["value"] if g["direction"] == "higher" else x["value"] < c["value"]))
                c["rank"], c["rankOf"] = rank, n
                c["rankLabel"] = (f"Highest of {n}" if g["direction"] == "higher" else f"Lowest of {n}") if rank == 1 else \
                    (f"Lowest of {n}" if g["direction"] == "higher" else f"Highest of {n}") if rank == n else f"{_ordinal(rank)} of {n}"
        # Market-wide context from the same table: the company's value sits in one column; a total row in that column is the market figure.
        col_hits: dict[tuple[str, str, int], int] = {}
        for c in clean:
            for eid in c.get("evidence", []):
                e = evidence.get(eid)
                if not e:
                    continue
                pt = conn.execute("SELECT text FROM passages WHERE project_id=? AND id=?", (project_id, e["passageId"])).fetchone()
                t = parse_table(pt["text"]) if pt else None
                if not t:
                    continue
                name_c = C.norm_name(c["company"])
                for row in table_rows(e["sourceId"], t[0]):
                    name_r = C.norm_name(row[0]) if row else ""
                    if name_r and (name_r == name_c or re.search(rf"\b{re.escape(name_r)}\b", name_c) or re.search(rf"\b{re.escape(name_c)}\b", name_r)):
                        idx = [i for i, cell in enumerate(row[1:], start=1) if C.value_in_text(c["value"], cell) and _same_sign(cell, c["value"])]
                        if idx:
                            c["tableRow"] = " | ".join(row)
                            c["tableHeader"] = t[0].split("|", 1)[1]
                            for i in idx:
                                col_hits[(e["sourceId"], t[0], i)] = col_hits.get((e["sourceId"], t[0], i), 0) + 1
                        break
        best = max(col_hits.items(), key=lambda kv: kv[1], default=None)
        if best and best[1] >= max(2, n - 1):
            (sid, key, col), _ = best
            total = next((r for r in table_rows(sid, key) if r and _TOTAL_ROW.search(r[0]) and len(r) > col), None)
            if total:
                tv = C.parse_value(re.sub(r"\s?%$", "", total[col].strip()))
                share_total = abs(tv - 100) < 1e-9 and re.search(r"share", g.get("metric", ""), re.I)
                if tv is not None and not share_total:
                    g["marketContext"] = {"label": total[0], "display": total[col], "value": tv, "sourceId": sid,
                                          "note": f"{total[0]} in the same column of the same table ({sid}): {total[col]}."}
                    for c in clean:
                        c["vsMarket"] = "above" if c["value"] > tv else "below" if c["value"] < tv else "equal"
        unit = (g.get("unit") or "").strip().lower()
        if _CHANGE.search(f"{g.get('metric', '')} {unit}") and (unit.startswith("%") or "percent" in unit or "per cent" in unit):
            for c in clean:
                if abs(c["value"]) >= 100:
                    c["smallBase"] = True
            if any(c.get("smallBase") for c in clean):
                g["smallBaseNote"] = ("A change of 100% or more usually reflects a small starting value; compare absolute volumes "
                                      "(shown in the table row) before reading it as market strength.")
    return b


def review_pace(conn, run_id: str) -> dict | None:
    """How analyst approvals were recorded: a disclosure, not a judgement. Many approvals seconds apart and without notes
    suggest a bulk confirmation rather than a check of each finding's evidence."""
    from datetime import datetime

    rows = [dict(r) for r in conn.execute("SELECT status, note, updated_at FROM reviews WHERE run_id=? AND status!='pending' ORDER BY updated_at", (run_id,))]
    if not rows:
        return None
    times = [datetime.fromisoformat(r["updated_at"]) for r in rows]
    gaps = sorted((b - a).total_seconds() for a, b in zip(times, times[1:]))
    median = gaps[len(gaps) // 2] if gaps else None
    notes = sum(1 for r in rows if (r["note"] or "").strip())
    span = (times[-1] - times[0]).total_seconds() if len(times) > 1 else 0
    rapid = len(rows) >= 5 and median is not None and median < 5 and notes == 0
    return {"decisions": len(rows), "approved": sum(1 for r in rows if r["status"] == "verified"), "withNotes": notes,
            "spanSeconds": round(span), "medianGapSeconds": median, "rapid": rapid,
            "note": (f"{len(rows)} review decisions were recorded within {round(span)} seconds and without notes. Approval in rapid succession "
                     "may not reflect a check of each finding's evidence.") if rapid else ""}


def _same_sign(cell: str, value: float) -> bool:
    s = cell.strip().replace("−", "-")
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    return neg == (value < 0) or value == 0


# ── Recommendation quality ────────────────────────────────────────────────────

_GENERIC = re.compile(r"^\s*(monitor|track|keep (?:an eye|track|monitoring)|stay (?:informed|alert|abreast)|watch|continue to monitor|"
                      r"consider (?:exploring|monitoring)|be aware|remain vigilant|review (?:the )?(?:market|trends))\b", re.I)


def recommendation_checks(r: dict) -> list[dict]:
    """Deterministic flags for a recommendation. Flags only; nothing is dropped or rewritten."""
    out = []
    if _GENERIC.search(r.get("title", "")):
        out.append({"kind": "generic", "text": "Generic action (monitoring or awareness); it does not say what to decide or do."})
    if not r.get("owner"):
        out.append({"kind": "no_owner", "text": "No decision-maker stated."})
    if not r.get("risks"):
        out.append({"kind": "no_risks", "text": "No risks or uncertainties stated."})
    return out
