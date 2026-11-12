"""Assembles the frontend `Project` shape (src/data/types.ts) from stored records.

Built at read time, so removing a source immediately removes its evidence from
every screen, and findings left without evidence are re-flagged.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from functools import lru_cache
from typing import Any

from app import config, db
from app.pipeline import evidence_basis, run_public

POSITION_SCORE = {"advantage": 4, "parity": 3, "gap": 2}


def fmt_date(value: str) -> str:
    """ISO dates → '05 Mar 2025' (the format the frontend uses); anything else is returned as entered."""
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value[:10]).strftime("%d %b %Y")
    except ValueError:
        return value


def fmt_datetime(value: str | None) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%d %b %Y, %H:%M")
    except ValueError:
        return value


def fmt_duration(ms: int | None) -> str:
    if ms is None:
        return ""
    s = round(ms / 1000)
    return f"{s // 60}m {s % 60:02d}s" if s >= 60 else f"{s}s"


def window(text: str, quote: str, pad: int = 220) -> tuple[str, str]:
    """A readable excerpt around the quotation. Ellipses mark where passage text was trimmed for display."""
    i = text.find(quote)
    if i < 0 or len(text) <= len(quote) + 2 * pad:
        return text, quote
    start = max(0, i - pad)
    end = min(len(text), i + len(quote) + pad)
    if start > 0:
        sp = text.find(" ", start)
        start = sp + 1 if 0 <= sp < i else start
    if end < len(text):
        sp = text.rfind(" ", i + len(quote), end)
        end = sp if sp > 0 else end
    return ("…" if start > 0 else "") + text[start:end] + ("…" if end < len(text) else ""), quote


SAMPLES_DIR = config.BACKEND_DIR / "samples"
SYNTHETIC_NOTE = "Synthetic sample document bundled with MarketRadar for testing (fictional companies and figures)."


@lru_cache(maxsize=1)
def sample_hashes() -> frozenset[str]:
    """SHA-256 of the bundled synthetic sample documents, so uploads of them are labelled as synthetic."""
    if not SAMPLES_DIR.is_dir():
        return frozenset()
    return frozenset(hashlib.sha256(f.read_bytes()).hexdigest() for f in SAMPLES_DIR.iterdir()
                     if f.suffix.lower() in {".pdf", ".docx", ".md", ".txt"})


_word_cache: dict[tuple[str, str, str], int] = {}


def count_words(text: str) -> int:
    """Extracted words: whitespace-separated tokens of the stored passage text (what MarketRadar can cite)."""
    return len(text.split())


def fill_word_counts(conn, rows: list[dict]) -> list[dict]:
    """Sources uploaded before word counts were stored are counted from their passages once per process (read-only)."""
    for r in rows:
        if r.get("word_count") is None:
            key = (str(config.settings.db_path), r["project_id"], f"{r['id']}:{r['sha256']}")
            if key not in _word_cache:
                _word_cache[key] = sum(count_words(t[0]) for t in conn.execute(
                    "SELECT text FROM passages WHERE project_id=? AND source_id=?", (r["project_id"], r["id"])))
            r["word_count"] = _word_cache[key]
    return rows


def source_public(s: dict, passage_count: int = 0) -> dict:
    return {
        "id": s["id"], "title": s["title"], "filename": s["filename"], "kind": s["kind"], "publisher": s["publisher"] or "Uploaded document",
        "type": s["type"], "date": fmt_date(s["date"]) or "Undated", "rawDate": s["date"], "added": fmt_date(s["added_at"]),
        "reliability": s["reliability"], "region": s["region"] or "—", "pages": s["pages"], "status": s["status"],
        "warnings": db.loads(s["warnings"], []), "sizeBytes": s["size_bytes"], "charCount": s["char_count"], "passageCount": passage_count,
        "sha256": s["sha256"], "wordCount": s.get("word_count"),
    }


def project_summary(conn, p: dict) -> dict:
    n_sources = conn.execute("SELECT COUNT(*) FROM sources WHERE project_id=?", (p["id"],)).fetchone()[0]
    last = conn.execute(
        "SELECT * FROM runs WHERE project_id=? AND status='completed' ORDER BY seq DESC LIMIT 1", (p["id"],)
    ).fetchone()
    return {
        "id": p["id"], "name": p["name"], "shortName": p["short_name"], "code": p["code"], "status": p["status"],
        "objective": p["objective"], "updated": fmt_datetime(p["updated_at"]), "sourceCount": n_sources,
        "lastRun": run_public(dict(last)) if last else None, "createdBy": p.get("owner") or "",
    }


_CLAIM_LABEL = re.compile(r"^\s*\(?claim\s*[ab12]\)?\s*[:.\-–—]\s*", re.IGNORECASE)


def strip_claim_label(text: str) -> str:
    """Display only: drop a leading "Claim A:" the model sometimes writes, since the UI labels each claim.
    The stored analysis and its evidence are unchanged."""
    out = _CLAIM_LABEL.sub("", text, count=1)
    return out[:1].upper() + out[1:] if out else text


def build_project(conn, project_id: str, run_id: str | None = None) -> dict | None:
    """The project dossier for its latest completed run, or for an earlier completed run of the same project (read-only
    history: the saved analysis and the review decisions recorded on that run, nothing regenerated)."""
    p = db.row(conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone())
    if not p:
        return None
    src_rows = fill_word_counts(conn, [dict(r) for r in conn.execute("SELECT * FROM sources WHERE project_id=? ORDER BY CAST(SUBSTR(id,2) AS INTEGER)", (project_id,))])
    counts = {r[0]: r[1] for r in conn.execute("SELECT source_id, COUNT(*) FROM passages WHERE project_id=? GROUP BY source_id", (project_id,))}
    present = {s["id"] for s in src_rows}

    latest = db.row(conn.execute("SELECT * FROM runs WHERE project_id=? ORDER BY seq DESC LIMIT 1", (project_id,)).fetchone())
    newest = db.row(conn.execute("SELECT * FROM runs WHERE project_id=? AND status='completed' ORDER BY seq DESC LIMIT 1", (project_id,)).fetchone())
    run = newest
    if run_id:
        run = db.row(conn.execute("SELECT * FROM runs WHERE project_id=? AND id=? AND status='completed'", (project_id, run_id)).fetchone())
        if not run:
            return None
    a: dict[str, Any] = db.loads(run["analysis"], {}) if run else {}
    validation = db.loads(run["validation"], {}) if run else {}
    evidence: dict[str, dict] = {k: e for k, e in a.get("evidence", {}).items() if e["sourceId"] in present}
    passage_text: dict[str, str] = {}
    if evidence:
        pids = list({e["passageId"] for e in evidence.values()})
        for r in conn.execute(f"SELECT id, text FROM passages WHERE project_id=? AND id IN ({','.join('?' * len(pids))})", (project_id, *pids)):
            passage_text[r["id"]] = r["text"]

    stance = {"supports": "supports", "context": "context", "contradicts": "contradicts"}
    excerpts_by_source: dict[str, list[dict]] = {}
    for e in evidence.values():
        text, hl = window(passage_text.get(e["passageId"], e["quote"]), e["quote"])
        excerpts_by_source.setdefault(e["sourceId"], []).append(
            {"id": e["id"], "sourceId": e["sourceId"], "location": e["location"], "text": text, "highlight": hl,
             "passageId": e["passageId"], "match": e["match"]}
        )

    competitors = a.get("competitors", [])
    names = [c["name"] for c in competitors]
    # Entities: competitor names that literally occur in each source's extracted text.
    entities: dict[str, list[str]] = {}
    if names:
        for s in src_rows:
            hits = []
            for n in names:
                if conn.execute(
                    "SELECT 1 FROM passages WHERE project_id=? AND source_id=? AND instr(lower(text), lower(?)) > 0 LIMIT 1",
                    (project_id, s["id"], n),
                ).fetchone():
                    hits.append(n)
            entities[s["id"]] = hits

    sources = []
    for s in src_rows:
        pub = source_public(s, counts.get(s["id"], 0))
        if s["sha256"] in sample_hashes():
            pub["synthetic"] = True
            pub["warnings"] = [SYNTHETIC_NOTE, *pub["warnings"]]
        warn = pub["warnings"]
        summary = f"{pub['passageCount']} passages extracted from {s['filename']} ({s['char_count']:,} characters)."
        if warn:
            summary += " " + " ".join(warn)
        sources.append({**pub, "entities": entities.get(s["id"], []), "summary": summary,
                        "excerpts": sorted(excerpts_by_source.get(s["id"], []), key=lambda x: int(x["id"].split("-E")[1]))})

    def links(ids: list[str]) -> list[dict]:
        return [{"excerptId": i, "stance": stance[evidence[i]["relation"]]} for i in ids if i in evidence]

    contradicted_findings: set[str] = set()
    findings = []
    for f in a.get("findings", []):
        ev = links(f["evidence"])
        supporting = {evidence[x["excerptId"]]["sourceId"] for x in ev if x["stance"] == "supports"}
        contradicted = any(x["stance"] == "contradicts" for x in ev)
        status = f["evidenceStatus"]
        if not supporting:
            status = "insufficient"
        findings.append(
            {"id": f["id"], "title": f["title"], "statement": f["statement"], "category": f["category"],
             "confidence": evidence_basis(len(supporting), contradicted), "impact": f["impact"], "companies": f["companies"],
             "evidence": ev, "rationale": f["interpretation"], "initialStatus": "pending", "evidenceStatus": status,
             "rejectedCitations": f["rejectedCitations"], "fingerprint": f["fingerprint"]}
        )
        if contradicted:
            contradicted_findings.add(f["id"])

    trends = []
    for t in a.get("trends", []):
        sids = sorted({evidence[i]["sourceId"] for i in t["evidence"] if i in evidence})
        if sids:
            trends.append({"id": t["id"], "title": t["title"], "description": t["description"], "direction": t["direction"],
                           "sourceIds": sids, "horizon": t["horizon"], "findingIds": t["findingIds"],
                           "evidence": [i for i in t["evidence"] if i in evidence]})

    def short(q: str, n: int = 14) -> str:
        w = q.split()
        return " ".join(w[:n]) + ("…" if len(w) > n else "")

    connections = []
    for k in a.get("connections", []):
        ea, eb = evidence.get(k["a"]), evidence.get(k["b"])
        if ea and eb:
            connections.append({"id": k["id"], "title": k["title"], "relation": k["kind"].capitalize(), "description": k["description"],
                                "strength": k["strength"], "from": {"label": short(ea["quote"]), "sourceId": ea["sourceId"], "excerptId": ea["id"]},
                                "to": {"label": short(eb["quote"]), "sourceId": eb["sourceId"], "excerptId": eb["id"]}})

    x_reviews: dict[str, dict] = {}
    if run:
        labels = {r["id"]: f"R{r['seq']}" for r in conn.execute("SELECT id, seq FROM runs WHERE project_id=?", (project_id,))}
        for r in conn.execute("SELECT * FROM contradiction_reviews WHERE run_id=?", (run["id"],)):
            x_reviews[r["contradiction_id"]] = {"status": r["status"], "note": r["note"], "by": r["by"], "updatedAt": r["updated_at"],
                                                "carriedFrom": labels.get(r["carried_from"]) if r["carried_from"] else None}
    contradictions = []
    for x in a.get("contradictions", []):
        if x["claimA"]["evidence"] in evidence and x["claimB"]["evidence"] in evidence:
            rv = x_reviews.get(x["id"])
            contradictions.append({"id": x["id"], "title": x["title"],
                                   "claimA": {"text": strip_claim_label(x["claimA"]["text"]), "excerptId": x["claimA"]["evidence"]},
                                   "claimB": {"text": strip_claim_label(x["claimB"]["text"]), "excerptId": x["claimB"]["evidence"]},
                                   "severity": x["severity"], "assessment": x["assessment"], "scopeCheck": x["scopeCheck"],
                                   "comparability": x.get("comparability", "comparable"),
                                   "resolution": rv["status"] if rv else "Unresolved", "review": rv})

    comp_out = []
    for c in competitors:
        ev = [i for i in c["evidence"] if i in evidence]
        if ev:
            comp_out.append({"id": c["id"], "name": c["name"], "hq": c["hq"], "segment": c["segment"], "summary": c["summary"], "evidence": ev})
    live_comp = {c["id"] for c in comp_out}
    matrix: dict[str, dict[str, dict]] = {}
    for cell in a.get("cells", []):
        ev = [i for i in cell["evidence"] if i in evidence]
        if cell["competitorId"] in live_comp and ev:
            matrix.setdefault(cell["competitorId"], {})[cell["dimension"]] = {
                "score": POSITION_SCORE[cell["position"]], "label": cell["label"], "signal": cell["signal"],
                "sourceIds": sorted({evidence[i]["sourceId"] for i in ev}), "evidence": ev,
            }
    themes = [d for d in a.get("dimensions", []) if any(d in row for row in matrix.values())]

    valid_f = {f["id"] for f in findings}
    implications = [
        {**im, "findingIds": [x for x in im["findingIds"] if x in valid_f]}
        for im in a.get("implications", []) if any(x in valid_f for x in im["findingIds"])
    ]

    questions = [dict(r) for r in conn.execute("SELECT * FROM questions WHERE project_id=? ORDER BY seq", (project_id,))]
    answered = {r[0] for r in conn.execute("SELECT DISTINCT question_id FROM runs WHERE project_id=? AND status='completed' AND question_id IS NOT NULL", (project_id,))}
    research_questions = []
    for q in questions:
        qid = q["id"].split(":", 1)[1]
        running = latest and latest["status"] in ("queued", "running") and latest["question_id"] == qid
        research_questions.append(
            {"id": qid, "question": q["question"], "owner": q["owner"],
             "status": "In synthesis" if running else ("Answered" if qid in answered else "Open"),
             "findingIds": [f["id"] for f in findings] if run and run["question_id"] == qid else []}
        )

    analysed = db.loads(run["source_ids"], []) if run else []
    cited = {e["sourceId"] for e in evidence.values()}
    coverage = round(100 * len(cited & set(analysed)) / len(analysed)) if analysed else 0
    stale: list[str] = []
    if run:
        removed = [s for s in analysed if s not in present]
        others = [s for s in src_rows if s["id"] not in analysed and s["status"] != "Unreadable"]
        skipped = [s["id"] for s in others if s["added_at"] <= run["started_at"]]
        added = [s["id"] for s in others if s["added_at"] > run["started_at"]]
        if removed:
            stale.append(f"{len(removed)} analysed source(s) were removed ({', '.join(removed)}); their evidence is no longer shown.")
        if skipped:
            stale.append(f"This analysis covers {len(analysed)} of the project's documents; {len(skipped)} were not selected for it ({', '.join(skipped)}).")
        if added:
            stale.append(f"{len(added)} source(s) were added after this analysis ({', '.join(added)}).")

    run_pub = run_public(run) if run else None
    model_label = run_pub["modelLabel"] if run_pub else ""
    owner = p["owner"] or "Analyst"
    return {
        "id": p["id"], "mode": "live", "code": p["code"], "name": p["name"], "shortName": p["short_name"], "client": p["client"] or "—",
        "objective": p["objective"], "status": p["status"], "updated": fmt_datetime(p["updated_at"]), "owner": owner, "team": [owner],
        "scope": db.loads(p["scope"], []), "dueDate": fmt_date(p["due_date"]) or "—",
        "synthesisRun": {"id": run_pub["label"] if run_pub else "—", "completed": fmt_datetime(run["completed_at"]) if run else "",
                         "duration": fmt_duration(run["duration_ms"]) if run else "", "model": model_label, "coverage": coverage},
        "researchQuestions": research_questions,
        "sources": sources,
        "findings": findings,
        "trends": trends,
        "connections": connections,
        "contradictions": contradictions,
        "implications": implications,
        "openQuestions": a.get("openQuestions", []),
        "competitors": comp_out,
        "themes": themes,
        "matrix": matrix,
        "takeaway": a.get("takeaway", ""),
        "landscapeInsights": a.get("landscapeInsights", []) if comp_out else [],
        "executiveSummary": a.get("executiveSummary", ""),
        "recommendations": a.get("recommendations", []),
        "analysis": {
            "state": "complete" if run else ("none" if not latest else latest["status"]),
            "run": run_pub,
            "historical": bool(run and newest and run["id"] != newest["id"]),
            "latestRun": run_public(latest) if latest else None,
            "question": run["question"] if run else "",
            "stale": stale,
            "syntheticSources": [s["id"] for s in sources if s.get("synthetic")],
            "validation": {
                # occurrences = every citation the model made that matched; uniquePassages = distinct source passages cited.
                "citations": {**validation["citations"], "uniquePassages": len({e["passageId"] for e in evidence.values()}),
                              "uniqueQuotations": len({(e["passageId"], e["quote"]) for e in evidence.values()})}
                if validation.get("citations") else None,
                "rejected": validation.get("rejected", []),
                "dropped": validation.get("dropped", []),
                "insufficientFindings": [f["id"] for f in findings if f["evidenceStatus"] == "insufficient"],
            } if run else None,
        },
    }


def slug_code(name: str, n: int) -> str:
    letters = "".join(w[0] for w in re.findall(r"[A-Za-z]+", name)[:3]).upper() or "PRJ"
    return f"{letters}-{n:02d}"
