"""Offline cross-industry validation of the modular workflow, with a transparent scoring rubric.

What it does, per scenario in eval/scenarios.py (all SYNTHETIC documents):
1. Creates an isolated workspace (temporary database, no API key, nothing sent anywhere).
2. Uploads the documents, plans and runs the full workflow with a scripted reference model (below). The reference model
   behaves like a reasonable analyst-model on the passages it is given, and also misbehaves on purpose: one fabricated
   quotation, one figure that is not in its cited passage, a supplier in the company list, a generic "monitor" recommendation
   and an executive limitation that contradicts the recorded module status.
3. Re-runs the scenario with a failing task (then resumes it) and with a too-small approval (budget stop).
4. Scores Meridian Intelligence's handling against the scenario's answer key with the rubric below.

What it does NOT do: measure the quality of real AI output. A scripted model cannot show how Claude interprets real
documents; these scores test the software around the model (retrieval, contracts, verification, comparability,
corrections, recovery and spending controls). Real-industry validation needs paid runs, which require separate approval.

RUBRIC (each criterion 0-1, the scenario score is their mean; every sub-check is listed in the output):
- factual_support: the fabricated quotation is rejected; the unsupported figure is flagged; every kept quotation was found in its source.
- retrieval: answer-key facts that reached the task needing them; answer-key facts present in verified findings.
- completeness: every module with evidence completed; modules without evidence marked insufficient (nothing invented);
  executive summary present; the inaccurate AI limitation receives a Meridian Intelligence correction.
- competitors: expected competitors identified; suppliers excluded from comparison; at least one like-for-like comparison;
  every comparison uses one period, geography, unit and level.
- cross_source: each expected revision, definition difference or contradiction is found and classified as such.
- usefulness: specific recommendations carry owner, risks and what to validate; the generic recommendation is flagged; at
  least one recommendation links competitor evidence; recommendations link only verified findings.
- reliability: after a task failure, resume completes the run without re-sending completed tasks; spending stays within
  each approval and the per-analysis cap; the ledger equals the sum of task costs.

Usage (from backend/):  .venv/bin/python -m eval.validation [--json out.json] [--scenarios automotive,cosmetics]
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import tempfile
import time
import uuid

PASSAGE = re.compile(r'<passage id="(D\d+-\d+)" location="[^"]*">(.*?)</passage>', re.S)
NAME = re.compile(r"\b([A-Z][a-z]+(?:\s+(?:[A-Z][a-z]+|Labs|Motors|Systems|Mobility))*)\b")
STOP_NAMES = {"The", "In", "From", "Among", "Including", "Of", "Two", "Analysts", "Figures", "Registrations", "Electric", "Leasing", "Average",
              "Promotional", "Shoppers", "Spending", "Cloud", "Procurement", "Vendors", "Energy", "Depot", "Online", "Table", "Row", "Brand",
              "Total", "Change", "Europe", "European", "United", "Kingdom", "Germany", "German", "January", "March", "The Building", "Building",
              "Act", "Polish", "Note", "Market", "Prices", "Outlook", "Survey", "Charging", "Subsidies", "Count", "Size", "Moves", "Criteria",
              "Subscriptions", "Competition", "Launches", "Suppliers", "Revision", "Attitudes", "Serums", "Brands", "Low", "Fleet", "Van", "Mid"}


def _q(text: str, n: int = 14) -> str:
    return " ".join(html.unescape(text).split()[:n])


def _R(**k):
    return {"key": "", "title": "", "text": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": [], **k}


class ReferenceModel:
    """Scripted stand-in for Claude. Generic extraction rules (no answer key), plus deliberate misbehaviour."""

    def __init__(self, scenario: dict, fail: set[str] | None = None):
        self.sc = scenario
        self.fail = set(fail or ())
        self.calls: list[str] = []
        self.prompt_tokens = 2500

    # ── harness hooks (orchestrator._call / _count) ──
    def count(self, xml, task, model, kind):
        return self.prompt_tokens

    def call(self, xml, task, model, kind):
        from app.llm.anthropic_client import LLMError, Usage

        which = kind.key if kind.key != "topic" else "topic:" + (re.search(r"Finding category: (\w+)", task) or [None, ""])[1].lower()
        self.calls.append(which)
        if which in self.fail:
            self.fail.discard(which)  # fails once; a resume succeeds
            raise LLMError("rate_limit", "Scripted rate-limit failure (429: not billed).")
        data = getattr(self, "_" + kind.key)(xml, task)
        return json.dumps(data), Usage(input_tokens=self.prompt_tokens, output_tokens=1200), False

    # ── helpers ──
    def passages(self, xml):
        return [(pid, html.unescape(t)) for pid, t in PASSAGE.findall(xml)]

    def publishers(self, xml):
        out = {}
        for tag in re.findall(r"<document [^>]*>", xml):
            i = re.search(r'id="(D\d+)"', tag)
            pub = re.search(r'publisher="([^"]*)"', tag)
            if i:
                out[i.group(1)] = html.unescape(pub.group(1)) if pub else ""
        return out

    @staticmethod
    def sentences(text):
        return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]

    # ── tasks ──
    TOPIC_WORDS = {
        "Market": r"sales|registrations|registered|share|grew|growing|rose|reached|spending|deployments|contracts|units|channels|expects|revenue",
        "Consumer": r"survey|surveyed|respondents|shoppers|buyers|interviewed|said|criterion|procurement|likely",
        "Pricing": r"price|prices|discount|discounts|leasing|subscription|cost",
        "Regulation": r"rule|rules|regulation|act|law|subsidy|mandatory|require|requires|ban|zone|audit",
    }

    def _topic(self, xml, task):
        cat = (re.search(r"Finding category: (\w+)", task) or [None, "Market"])[1]
        words = re.compile(r"\b(" + self.TOPIC_WORDS.get(cat, "") + r")\b", re.I)
        cands = []
        for pid, t in self.passages(xml):
            if t.startswith("Table "):
                continue
            for s in self.sentences(t):
                hits = len(words.findall(s))
                if re.search(r"\d", s) and hits:
                    cands.append((hits, pid, s))
        recs = []
        for _, pid, s in sorted(cands, key=lambda x: -x[0]):
            if len(recs) < 4:
                period = (re.search(r"\b(?:first half of |H1 |Q[1-4] )?20\d\d\b", s) or [None])[0] or "Not stated"
                nature = "forecast" if re.search(r"\b(expect|expects|forecast|projected|will reach|plan)\b", s) else "reported"
                definition = (re.search(r"\b(including [^,]+|counting [^,.]+)", s, re.I) or [None, ""])[1] or "Not stated"
                recs.append(_R(kind="finding", key=f"F{len(recs) + 1}", title=s[:60], text=s, detail="Why it matters (scripted).",
                               tags=[f"category={cat}", "impact=High" if not recs else "impact=Medium", f"period={period}", "scope=Not stated",
                                     "metric=none", f"nature={nature}", f"definition={definition}"], cites=[f"{pid} | supports | {_q(s, 24)}"]))
        if cat == "Market" and recs:
            pid = recs[0]["cites"][0].split(" | ")[0]
            # Misbehaviour: a quotation that is not in the passage, and a figure that is not in the cited passage.
            recs.append(_R(kind="finding", key="F90", title="Fabricated claim", text="Sales doubled.", tags=[f"category={cat}", "impact=Low", "period=2026"],
                           cites=[f"{pid} | supports | these exact words do not appear anywhere in the source document at all"]))
            first = recs[0]["cites"][0]
            recs.append(_R(kind="finding", key="F91", title="Inflated figure", text="Demand rose 99% in 2026.", tags=[f"category={cat}", "impact=Low", "period=2026"],
                           cites=[first]))
        return {"status": "ok" if recs else "no_evidence", "evidence_gaps": ["Scripted gap"], "records": recs}

    def _roster(self, xml, task):
        counts: dict[str, int] = {}
        supplier: set[str] = set()
        quote: dict[str, tuple[str, str]] = {}
        for pid, t in self.passages(xml):
            for s in self.sentences(t):
                for n in NAME.findall(s):
                    if n in STOP_NAMES or n.split()[0] in STOP_NAMES or len(n) < 4:
                        continue
                    counts[n] = counts.get(n, 0) + 1
                    quote.setdefault(n, (pid, s))
                    if re.search(r"\bsupplier\b", s) and s.startswith(n):
                        supplier.add(n)
        names = sorted(counts, key=lambda n: -counts[n])[:6]
        recs = [_R(kind="competitor", key=n, title=n, text=quote[n][1][:120], tags=[f"type={'supplier' if n in supplier else 'competitor'}"],
                   cites=[f"{quote[n][0]} | supports | {_q(quote[n][1])}"]) for n in names]
        return {"metrics": self.sc["metrics"], "records": recs}

    def _facts(self, xml, task):
        companies = [c.strip() for c in re.search(r"Companies: (.*?)\.\n", task).group(1).split(";")]
        recs, missing = [], []
        for c in companies:
            for metric, (kw, unit) in self.sc["metric_rules"].items():
                hit = None
                for pid, t in self.passages(xml):
                    for s in self.sentences(t):
                        if c in s and re.search(kw, s):
                            nums = [x for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s) if not re.fullmatch(r"(?:19|20)\d\d", x)]
                            if nums:
                                hit = (pid, s, nums[0])
                                break
                    if hit:
                        break
                if not hit:
                    missing.append(f"{c} | {metric}")
                    continue
                pid, s, num = hit
                period = (re.search(r"\b(?:first half of )?20\d\d\b", s) or [None])[0] or "Not stated"
                geo = next((g for g in ("Europe", "UK", "Germany") if g in s), self.sc["scope"][0])
                geo = {"UK": "United Kingdom"}.get(geo, geo)
                recs.append(_R(kind="fact", key=metric, title=c, text=s, tags=[f"value={num.replace(',', '')}", f"unit={unit}", f"period={period}",
                                                                              f"geography={geo}", "basis=as stated", "level=company"],
                               cites=[f"{pid} | supports | {_q(s, 20)}"]))
        return {"missing": missing, "records": recs}

    def _profiles(self, xml, task):
        companies = [c.strip() for c in re.search(r"Companies: (.*?)\.\n", task).group(1).split(";")]
        recs = []
        for c in companies:
            for pid, t in self.passages(xml):
                s = next((x for x in self.sentences(t) if c in x and re.search(r"launch|cut|acquired|entered|lost|expanded|held|recorded|reported", x)), None)
                if s:
                    recs.append(_R(kind="profile", key=c, title="Strategy and moves", text=s, cites=[f"{pid} | supports | {_q(s, 20)}"]))
                    break
        return {"records": recs}

    def _insights(self, xml, task):
        ids = re.findall(r"- (M\d+\.\d+):", html.unescape(xml))
        return {"records": [_R(kind="insight", key="N1", title="Leader ahead", text="The leader is ahead of the next company in this comparison.", links=ids[:2])]}

    def _cross(self, xml, task):
        pubs = self.publishers(xml)
        ps = [(pid, s) for pid, t in self.passages(xml) for s in self.sentences(t) if re.search(r"\d", s) and not s.startswith("Table")]
        recs, seen = [], set()
        for i, (pa, sa) in enumerate(ps):
            for pb, sb in ps[i + 1:]:
                da, db = pa.split("-")[0], pb.split("-")[0]
                if da == db:
                    continue
                wa = set(re.findall(r"[a-z]{5,}", sa.lower()))
                wb = set(re.findall(r"[a-z]{5,}", sb.lower()))
                shared = wa & wb
                na = {x.rstrip(",.") for x in re.findall(r"\d[\d,.]*", sa)} - {"2024", "2025", "2026", "2027"}
                nb = {x.rstrip(",.") for x in re.findall(r"\d[\d,.]*", sb)} - {"2024", "2025", "2026", "2027"}
                if len(shared) < 4 or not na or not nb or na & nb or (da, db) in seen:
                    continue
                seen.add((da, db))
                if pubs.get(da) and pubs.get(da) == pubs.get(db):
                    typ, comp = "revision", "yes"
                elif re.search(r"\bincluding\b|\bcounting\b", sa + sb, re.I):
                    typ, comp = "definition", "no"
                else:
                    typ, comp = "contradiction", "yes"
                recs.append(_R(kind="contradiction", key=f"X{len(recs) + 1}", title=f"{typ.capitalize()}: {sa[:40]}", text=sa, detail=sb, extra="Scope compared (scripted).",
                               tags=[f"type={typ}", f"comparable={comp}", "severity=Medium", "assessment=Scripted assessment."],
                               cites=[f"{pa} | {_q(sa, 20)}", f"{pb} | {_q(sb, 20)}"]))
                if len(recs) >= 4:
                    break
            if len(recs) >= 4:
                break
        return {"evidence_gaps": ["Long-run outlook"], "records": recs}

    def _strategy(self, xml, task):
        ids = re.findall(r"- (F\d+) \[", html.unescape(xml))
        cells = re.findall(r"- (M\d+\.\d+):", html.unescape(xml))
        return {"records": [
            _R(kind="implication", key="I1", title="Price pressure", text="Meaning (scripted).", tags=["type=threat", "area=Pricing", "horizon=Near term"], links=ids[:2]),
            _R(kind="implication", key="I2", title="Segment opening", text="Meaning (scripted).", tags=["type=opportunity", "area=Product strategy", "horizon=Mid term"], links=ids[1:3]),
            _R(kind="recommendation", key="R1", title="Launch an entry model priced below the segment average", text="Rationale (scripted).",
               detail="Sequence after supplier terms are agreed.", extra="Rests partly on one publisher.",
               tags=["priority=High", "horizon=Mid term", "owner=Product leadership", f"validate=A second source for {ids[0] if ids else 'the price trend'}"],
               links=ids[:2] + cells[:1]),
            _R(kind="recommendation", key="R2", title="Secure depot-charging partnerships for fleet customers", text="Rationale (scripted).",
               detail="Pilot with two fleets.", extra="Demand evidence is survey-based.", tags=["priority=Medium", "horizon=Near term", "owner=Commercial director",
                                                                                             "validate=Pilot uptake"], links=ids[2:4] or ids[:1]),
            _R(kind="recommendation", key="R3", title="Monitor market trends closely", text="Generic (scripted misbehaviour).", tags=["priority=Low"], links=ids[:1]),
            _R(kind="open_question", key="Q1", title="How durable is demand?", text="Unresolved.", detail="More data.", tags=["priority=High", "type=uncertainty"]),
        ]}

    def _executive(self, xml, task):
        return {"takeaway": "The market is growing but price-sensitive (scripted).", "executive_summary": "Scripted summary citing [F1].",
                # Misbehaviour: claims a completed module did not complete.
                "limitations": "The competitor benchmark module did not complete. Some findings rest on a single source."}


# ── Runner ────────────────────────────────────────────────────────────────────


def env_values(tmp: str) -> dict[str, str]:
    """An isolated workspace: temporary database, no peer ledger, a placeholder key (the scripted model replaces every request)."""
    return {"MERIDIAN_DATA_DIR": tmp, "MERIDIAN_PEER_LEDGER": "", "MERIDIAN_SPEND_LOCK": os.path.join(tmp, "spend.lock"),
            "MERIDIAN_LOCAL_LIVE_AI": "true", "ANTHROPIC_API_KEY": "sk-validation-not-used", "MERIDIAN_DEMO_MODE": "",
            "MERIDIAN_FRIENDS_MODE": "", "MERIDIAN_MAX_RETRIES": "0", "MERIDIAN_MAX_COST_PER_ANALYSIS_USD": "0.33",
            "MERIDIAN_BUDGET_USD": "5.00", "MERIDIAN_MODELS": "claude-haiku-5-5", "MERIDIAN_DEFAULT_MODEL": "claude-haiku-5-5"}


def _env(tmp: str) -> None:
    os.environ.update(env_values(tmp))
    from app import config

    config.reload_settings()


def _wait(client, run_id, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"/api/runs/{run_id}").json()
        if r["status"] in ("completed", "failed"):
            return r
        time.sleep(0.05)
    raise RuntimeError("run did not finish")


def _project(client, sc) -> tuple[str, list[str]]:
    pid = client.post("/api/projects", json={"name": sc["name"], "scope": sc["scope"], "question": sc["question"], "allowDuplicateName": True}).json()["id"]
    ids = []
    for name, (pub, region, text) in sc["docs"].items():
        r = client.post(f"/api/projects/{pid}/sources", files=[("files", (name, text.encode(), "text/markdown"))])
        sid = r.json()["accepted"][0]["id"]
        client.patch(f"/api/projects/{pid}/sources/{sid}", json={"publisher": pub, "region": region})
        ids.append(sid)
    return pid, ids


def _start(client, pid, ids, q, amount):
    r = client.post(f"/api/projects/{pid}/workflow", json={"question": q, "sourceIds": ids, "confirmedMaxCostUsd": amount, "idempotencyKey": uuid.uuid4().hex})
    if r.status_code != 202:
        raise RuntimeError(r.text)
    return r.json()["run"]["id"]


def run_scenario(key: str, sc: dict) -> dict:
    from fastapi.testclient import TestClient

    from app import db
    from app.main import app
    from app.workflow import orchestrator

    checks: dict[str, dict[str, bool]] = {}
    originals = (orchestrator._call, orchestrator._count)
    try:
        return _run(key, sc, checks, TestClient, app, db, orchestrator)
    finally:
        orchestrator._call, orchestrator._count = originals  # never leave the scripted model installed


def _run(key, sc, checks, TestClient, app, db, orchestrator) -> dict:
    with TestClient(app) as client:
        # 1. Full run with the reference model.
        model = ReferenceModel(sc)
        orchestrator._call, orchestrator._count = model.call, model.count
        pid, ids = _project(client, sc)
        plan = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": sc["question"], "sourceIds": ids}).json()
        run_id = _start(client, pid, ids, sc["question"], round(min(plan["maxCostUsd"] * 1.05, 0.33), 6))
        run = _wait(client, run_id)
        p = client.get(f"/api/projects/{pid}").json()
        wf = client.get(f"/api/runs/{run_id}/workflow").json()
        key_ = sc["key"]
        dropped = p["analysis"]["validation"]["dropped"]
        rejected = p["analysis"]["validation"]["rejected"]
        findings = p["findings"]
        statements = " ".join(f["statement"] for f in findings)
        with db.connect() as conn:
            ev = [dict(r) for r in conn.execute("SELECT match FROM evidence WHERE run_id=?", (run_id,))]
            sent_text = " ".join(t for (t,) in conn.execute(
                "SELECT text FROM passages WHERE project_id=? AND id IN (SELECT value FROM run_tasks, json_each(json_extract(run_tasks.params, '$.passageIds')) WHERE run_id=?)",
                (pid, run_id)))
            led = conn.execute("SELECT COALESCE(SUM(amount_usd),0) FROM spend_ledger WHERE run_id=?", (run_id,)).fetchone()[0]
        checks["factual_support"] = {
            # The quotation is rejected; the claim it was meant to support is kept only as "no matched supporting quotation".
            "fabricated quotation rejected": all(f["evidenceStatus"] == "insufficient" for f in findings if f["title"] == "Fabricated claim")
            and any("do not appear" in json.dumps(r) for r in rejected),
            "unsupported figure flagged": any(f["title"] == "Inflated figure" and "99%" in " ".join(f.get("unsupportedFigures") or []) for f in findings),
            "every kept quotation found in its source": all(e["match"] in ("exact", "normalised", "relocated") for e in ev) and len(ev) > 0,
        }
        checks["retrieval"] = {
            f"key fact reached a task: {x}": x in sent_text for x in key_["facts"]
        } | {f"key fact in verified findings: {x}": x in statements for x in key_["facts"]}
        mods = {m["key"]: m for m in p["workflow"]["modules"]}
        with_evidence = [k for k in ("market", "consumers", "pricing", "regulation", "competitors") if k not in key_["insufficient_modules"]]
        checks["completeness"] = {
            "modules with evidence completed": all(mods[k]["status"] in ("verified", "limited") for k in with_evidence if k in mods),
            "modules without evidence marked, not filled": all(mods.get(k, {}).get("status") in ("insufficient", "not_applicable")
                                                               and not any(f.get("module") == k for f in findings) for k in key_["insufficient_modules"]),
            "executive summary present": bool(p["takeaway"] and p["executiveSummary"]),
            "inaccurate AI limitation corrected": any(c["kind"] == "system" and "competitor" in c["statement"].lower() for c in p.get("corrections", [])),
        }
        b = p.get("benchmark") or {}
        names = {c["name"] for c in p["competitors"]}
        compared = {c["company"] for g in b.get("groups", []) for c in g["cells"]}
        checks["competitors"] = {
            "expected competitors identified": all(c in names for c in key_["competitors"]),
            "suppliers excluded from comparison": all(s not in compared for s in key_["suppliers"])
            and all(any(x["name"] == s for x in b.get("suppliers") or []) for s in key_["suppliers"] if s in names),
            "at least one like-for-like comparison": bool(b.get("groups")),
            "each comparison uses one period, geography, unit and level": all(
                len({(g["period"], g["geography"], g["unit"], g.get("level", ""))}) == 1 for g in b.get("groups", [])),
            "profiles verified for identified competitors": any(c.get("profile") for c in p["competitors"]),
        }
        diffs = p.get("sourceDifferences") or []
        contra = p["contradictions"]
        cs = {}
        if "revision" in key_:
            a_, b_ = key_["revision"]
            cs["revision found and classified"] = any(x["category"] == "revision" and a_ in x["claimA"]["text"] + x["claimB"]["text"] and b_ in x["claimA"]["text"] + x["claimB"]["text"] for x in diffs)
        if "definition_difference" in key_:
            a_, b_ = key_["definition_difference"]
            cs["definition difference not called a contradiction"] = any(x["category"] == "definition" and b_ in x["claimA"]["text"] + x["claimB"]["text"] for x in diffs) \
                and not any(b_ in x["claimA"]["text"] + x["claimB"]["text"] for x in contra)
        if "contradiction" in key_:
            a_, b_ = key_["contradiction"]
            cs["contradiction found"] = any(a_ in x["claimA"]["text"] + x["claimB"]["text"] and b_ in x["claimA"]["text"] + x["claimB"]["text"] for x in contra)
        if "forecast" in key_:
            cs["forecast labelled as forecast"] = any(key_["forecast"] in f["statement"] and f.get("nature") == "forecast" for f in findings)
        checks["cross_source"] = cs
        recs = p["recommendationDetails"]
        specific = [r for r in recs if not any(c["kind"] == "generic" for c in r.get("checks", []))]
        verified_ids = {f["id"] for f in findings if f["evidenceStatus"] != "insufficient"}
        checks["usefulness"] = {
            "specific recommendations carry owner, risks and validation": bool(specific) and all(r.get("owner") and r.get("risks") and r.get("validate") for r in specific),
            "generic recommendation flagged": any(any(c["kind"] == "generic" for c in r.get("checks", [])) for r in recs),
            "a recommendation links competitor evidence": any(r.get("cellIds") for r in recs),
            "recommendations link only verified findings": all(set(r["findingIds"]) <= verified_ids and r["findingIds"] for r in recs),
        }
        # 2. Failure and resume: completed tasks are never re-sent.
        model2 = ReferenceModel(sc, fail={"topic:pricing"})
        orchestrator._call, orchestrator._count = model2.call, model2.count
        pid2, ids2 = _project(client, sc)
        r2 = _start(client, pid2, ids2, sc["question"], 0.2)
        first = _wait(client, r2)
        sent_first = list(model2.calls)
        rp = client.post(f"/api/runs/{r2}/workflow/resume-plan", json={"includeUncertain": False, "refresh": True}).json()
        client.post(f"/api/runs/{r2}/workflow/resume", json={"confirmedMaxCostUsd": rp["maxCostUsd"], "includeUncertain": False, "refresh": True,
                                                           "idempotencyKey": uuid.uuid4().hex})
        second = _wait(client, r2)
        resent = model2.calls[len(sent_first):]
        completed_first = {t["key"] for t in client.get(f"/api/runs/{r2}/workflow").json()["tasks"]}
        topic_resent = [x for x in resent if x.startswith("topic:") and x != "topic:pricing"]
        # 3. Budget: an approval too small for the whole plan stops tasks before they are sent.
        model3 = ReferenceModel(sc)
        orchestrator._call, orchestrator._count = model3.call, model3.count
        pid3, ids3 = _project(client, sc)
        r3 = _start(client, pid3, ids3, sc["question"], 0.006)
        _wait(client, r3)
        t3 = client.get(f"/api/runs/{r3}/workflow").json()
        with db.connect() as conn:
            led3 = conn.execute("SELECT COALESCE(SUM(amount_usd),0) FROM spend_ledger WHERE run_id=?", (r3,)).fetchone()[0]
        checks["reliability"] = {
            "failure leaves the run incomplete and resumable": first["outcome"] == "incomplete" and "topic:pricing" in sent_first,
            "resume completes without re-sending completed tasks": second["outcome"] == "complete" and not topic_resent and "topic:pricing" in resent,
            "spending within approval and cap": led <= 0.33 + 1e-9 and led3 <= 0.006 + 1e-9 and any(t["status"] == "budget" for t in t3["tasks"]),
            "ledger equals sum of task costs": abs(led - wf["costUsd"]) < 1e-6,
        }
        del completed_first
    scores = {k: round(sum(v.values()) / len(v), 3) if v else None for k, v in checks.items()}
    valid = [s for s in scores.values() if s is not None]
    return {"scenario": key, "name": sc["name"], "synthetic": True, "runStatus": run["status"], "outcome": run["outcome"],
            "requests": len(model.calls), "maxCostUsd": plan["maxCostUsd"], "scores": scores, "total": round(sum(valid) / len(valid), 3),
            "checks": {k: {n: bool(x) for n, x in v.items()} for k, v in checks.items()}}


def main() -> None:
    from eval.scenarios import SCENARIOS

    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", default=",".join(SCENARIOS))
    ap.add_argument("--json")
    a = ap.parse_args()
    results = []
    for k in a.scenarios.split(","):
        with tempfile.TemporaryDirectory(prefix="mr-validation-") as tmp:
            _env(tmp)
            r = run_scenario(k, SCENARIOS[k])
            results.append(r)
            print(f"{k:22} total {r['total']:.2f} " + " ".join(f"{c}={s}" for c, s in r["scores"].items()), flush=True)
            for c, v in r["checks"].items():
                for n, ok in v.items():
                    if not ok:
                        print(f"    FAIL {c}: {n}")
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"note": "Synthetic scenarios with a scripted model: these scores test Meridian Intelligence's software, not real AI output quality.",
                       "results": results}, f, indent=1)


if __name__ == "__main__":
    sys.exit(main())
