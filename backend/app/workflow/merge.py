"""Combine the saved outputs of completed workflow tasks into one verified analysis.

Citation verification is the same as the single-pass analysis (pipeline.validate) over every passage the tasks were sent.
Findings keep the IDs assigned when their task completed, so a resumed task never renumbers findings already reviewed.
Benchmark facts are compared only like for like (same metric, unit, period and geography); everything else is shown as
not comparable, with the reason. The module checklist says, per module, whether it completed and verified, completed
with limitations, had insufficient evidence, failed, did not start or did not apply.
"""
from __future__ import annotations

import re

from app.citations import normalise
from app.insight_checks import independent_sources, unsupported_figures
from app.llm.prompt import PromptDocument, PromptPassage, escape, render_documents
from app.llm.schema import Citation
from app.llm.wire import WireOutput, parse_citation, to_analysis
from app import retrieval
from app.workflow import checks as C
from app.workflow.plan import BY_KEY as MODULE_BY_KEY, MODULES, TOPIC_MODULES

DONE = ("completed", "partial")
UNFINISHED = ("failed", "uncertain", "partial", "skipped", "budget", "planned", "queued")
MODULE_STATUS_LABELS = {
    "verified": "Completed · citations matched", "limited": "Completed with limitations", "incomplete": "Incomplete · resumable", "insufficient": "Insufficient evidence",
    "failed": "Failed", "not_started": "Not started", "not_applicable": "Not applicable", "not_selected": "Not assessed (not selected)",
}
PRIORITY_LIMIT = 12
SYNTHESIS_PRIORITY_LIMIT = 24  # a Grand Synthesis combines several analyses: a larger bounded subset


def _num(label: str) -> int:
    m = re.search(r"\d+", label or "")
    return int(m.group(0)) if m else 0


def assemble(question: str, tasks: list[dict], all_docs: list[PromptDocument], groups: dict[str, str | None], plan_modules: list[dict],
             validate) -> dict:
    done = sorted((t for t in tasks if t["status"] in DONE and t.get("output")), key=lambda t: t.get("completed_order") or 0)
    sent_ids = {pid for t in done for pid in (t.get("params") or {}).get("passageIds") or []}
    docs = retrieval.restrict(all_docs, sorted(sent_ids)) if sent_ids else []
    scope_of = {d.id: d.scope for d in all_docs}
    for d in docs:
        d.scope = scope_of.get(d.id, "")

    records: list[dict] = []
    recs: list[dict] = []
    finding_meta: dict[str, dict] = {}
    gaps: list[dict] = []
    insight_recs: list[dict] = []
    profile_recs: list[dict] = []
    not_assessed: list[dict] = []
    contradiction_types: dict[str, str] = {}
    fact_recs: list[tuple[dict, dict]] = []
    missing_facts: list[str] = []
    metrics: list[dict] = []
    executive: dict = {}
    theme_recs: list[dict] = []
    origins: dict[str, list[dict]] = {}
    for t in done:
        out = t["output"]
        labels = (t.get("checks") or {}).get("labels") or {}
        if t["kind"] == "import":
            # Grand Synthesis: verified material of an earlier analysis, re-checked below against the documents like any output.
            origins.update((t.get("params") or {}).get("origins") or {})
            for r in out.get("records", []):
                if r["kind"] == "profile":
                    profile_recs.append(r)
                    continue
                if r["kind"] == "finding":
                    tg = C.tags(r)
                    finding_meta[r["key"]] = {"module": t["module"], "taskKey": t["key"], "period": tg.get("period", ""), "metric": tg.get("metric", ""),
                                              "nature": _nature(tg.get("nature", "")), "definition": _stated(tg.get("definition", ""))}
                records.append(r)
            continue
        if t["kind"] == "themes":
            theme_recs += out.get("records", [])
            continue
        if t["kind"] == "topic":
            for r in out.get("records", []):
                if r["kind"] == "finding":
                    lab = labels.get(r["key"])
                    if not lab:
                        continue
                    tg = C.tags(r)
                    finding_meta[lab] = {"module": t["module"], "taskKey": t["key"], "period": tg.get("period", ""), "metric": tg.get("metric", ""),
                                         "nature": _nature(tg.get("nature", "")), "definition": _stated(tg.get("definition", ""))}
                    cat = tg.get("category") or (t.get("params") or {}).get("category") or "Market"
                    r = {**r, "key": lab, "tags": [x for x in r.get("tags", []) if not x.lower().startswith("category=")] + [f"category={cat}"]}
                elif r["kind"] == "trend":
                    r = {**r, "links": [labels.get(x.strip(), "") for x in r.get("links", []) if labels.get(x.strip())]}
                records.append(r)
            gaps += [{"module": t["module"], "text": g} for g in out.get("evidence_gaps") or []]
        elif t["kind"] == "roster":
            for r in out.get("records", []):
                if C.tags(r).get("assessed", "").strip().lower() == "no":  # named, but too little evidence to analyse
                    not_assessed.append({"company": (r.get("title") or r.get("key") or "").strip(), "reason": (r.get("text") or "").strip()
                                         or "too little evidence in the passages"})
                else:
                    records.append(r)
            metrics = [m for m in (C.parse_metric(x) for x in out.get("metrics") or []) if m]
        elif t["kind"] == "profiles":
            profile_recs += out.get("records", [])
        elif t["kind"] == "facts":
            fact_recs += [(r, t) for r in out.get("records", [])]
            missing_facts += out.get("missing") or []
        elif t["kind"] == "insights":
            insight_recs += out.get("records", [])
        elif t["kind"] == "cross":
            records += out.get("records", [])
            for r in out.get("records", []):
                if r.get("kind") == "contradiction":
                    contradiction_types[(r.get("title") or "").strip()] = C.tags(r).get("type", "").strip().lower()
            gaps += [{"module": "crosssource", "text": g} for g in out.get("evidence_gaps") or []]
        elif t["kind"] == "strategy":
            for r in out.get("records", []):
                tg = C.tags(r)
                if r["kind"] == "recommendation":
                    links = [x.strip() for x in r.get("links", [])]
                    recs.append({"title": r.get("title", ""), "text": r.get("text", ""),
                                 "findingKeys": [x for x in links if not re.fullmatch(r"M\d+\.\d+", x)],
                                 "cellKeys": [x for x in links if re.fullmatch(r"M\d+\.\d+", x)],
                                 "priority": tg.get("priority", "Medium"), "horizon": tg.get("horizon", "Not stated"),
                                 "owner": _stated(tg.get("owner", "")), "validate": _stated(tg.get("validate", "")),
                                 "implementation": (r.get("detail") or "").strip(), "risks": (r.get("extra") or "").strip()})
                    continue
                if r["kind"] == "implication" and tg.get("type"):
                    r = {**r, "tags": [x for x in r["tags"] if not x.lower().startswith("area=")] + [f"area={tg['type'].capitalize()} · {tg.get('area') or 'Strategy'}"]}
                if r["kind"] == "open_question" and tg.get("type"):
                    r = {**r, "text": f"{tg['type'].capitalize()}: {r.get('text', '')}"}
                records.append(r)
        elif t["kind"] == "executive":
            executive = out

    # Findings in ID order, so the IDs pipeline.validate keeps are the ones assigned at completion.
    records.sort(key=lambda r: (0, _num(r["key"])) if r.get("kind") == "finding" else (1, 0))
    wire = WireOutput.model_validate({
        "takeaway": executive.get("takeaway", ""), "executive_summary": executive.get("executive_summary", ""),
        "recommendations": [f"{x['title']}. {x['text']}".strip() for x in recs], "landscape_insights": [], "dimensions": [], "records": records,
    })
    output, skipped = to_analysis(wire)
    analysis, evidence, report = validate(output, docs, keep_keys=True, keep_scope_differences=True)
    report["dropped"] = skipped + report["dropped"]


    # Finding extras: module, period, independence, figure check, related claims.
    passage_text = {p.id: p.text for d in docs for p in d.passages}
    ev_by_id = {e["id"]: e for e in evidence}
    for f in analysis["findings"]:
        meta = finding_meta.get(f["id"], {})
        f.update({"module": meta.get("module", ""), "taskKey": meta.get("taskKey", ""), "period": meta.get("period", ""), "metric": meta.get("metric", ""),
                  "nature": meta.get("nature", ""), "definition": meta.get("definition", "")})
        if f["id"] in origins:  # the earlier analyses (and their finding IDs) this finding comes from
            f["origins"] = origins[f["id"]]
        sup = [ev_by_id[e]["sourceId"] for e in f["evidence"] if e in ev_by_id and ev_by_id[e]["relation"] == "supports"]
        ind = independent_sources(sup, groups)
        f["independentSources"] = ind["independent"]
        f["sourceGroups"] = ind["groups"]
        cited = [passage_text.get(ev_by_id[e]["passageId"], ev_by_id[e]["quote"]) for e in f["evidence"] if e in ev_by_id]
        f["checks"] = finding_checks(f, cited)
    _relate(analysis["findings"], ev_by_id)
    analysis["priorityFindings"] = priority(analysis["findings"], SYNTHESIS_PRIORITY_LIMIT if origins else PRIORITY_LIMIT)

    # Benchmark: verified facts, compared like for like.
    roles = {}
    for r in records:
        if r.get("kind") == "competitor":
            roles[C.norm_name(r.get("title") or r.get("key", ""))] = company_role(r)
    for c in analysis["competitors"]:
        c["role"], c["roleBasis"] = roles.get(C.norm_name(c["name"]), ("Not stated", ""))
    for x in analysis["contradictions"]:
        x["category"] = _CONTRA_TYPES.get(contradiction_types.get((x.get("title") or "").strip(), ""),
                                          "definition" if x.get("comparability") == "not_comparable" else "contradiction")
    bench, fact_evidence, fact_report = benchmark(fact_recs, missing_facts, metrics, [c for c in analysis["competitors"] if c["role"] != "Supplier"],
                                                  docs, evidence, passage_text)
    bench["suppliers"] = [{"name": c["name"], "basis": c["roleBasis"]} for c in analysis["competitors"] if c["role"] == "Supplier"]
    evidence += fact_evidence
    analysis["evidence"].update({e["id"]: e for e in fact_evidence})
    report["dropped"] += fact_report["dropped"]
    report["rejected"] += fact_report["rejected"]
    for k in ("total", "exact", "normalised", "relocated"):
        report["citations"][k] = report["citations"].get(k, 0) + fact_report["counts"].get(k, 0)
    report["citations"]["valid"] = len(evidence)
    report["citations"]["rejected"] = len(report["rejected"])
    bench["notAssessed"] = not_assessed
    analysis["benchmark"] = bench
    # Competitor profiles: each statement kept only with a quotation verified in the passages the task received.
    prof_ev, prof_report = profiles(profile_recs, analysis["competitors"], docs, evidence)
    evidence += prof_ev
    analysis["evidence"].update({e["id"]: e for e in prof_ev})
    report["dropped"] += prof_report["dropped"]
    report["rejected"] += prof_report["rejected"]
    for k in ("total", "exact", "normalised", "relocated"):
        report["citations"][k] = report["citations"].get(k, 0) + prof_report["counts"].get(k, 0)
    report["citations"]["valid"] = len(evidence)
    report["citations"]["rejected"] = len(report["rejected"])
    # Recommendations keep only links to verified findings and to existing benchmark cells; one with neither is dropped and
    # reported (a competitor-focused analysis may rest on the like-for-like benchmark alone).
    cell_set = {c["id"] for g in bench["groups"] for c in g["cells"]}
    fids = {f["id"] for f in analysis["findings"]}
    details = []
    for r in recs:
        ids, cells = [k for k in r["findingKeys"] if k in fids], [k for k in r["cellKeys"] if k in cell_set]
        if not ids and not cells:
            report["dropped"].append({"kind": "recommendation", "title": r["title"], "reason": "not linked to any finding"})
            continue
        details.append({"id": f"R{len(details) + 1}", "title": r["title"], "text": r["text"], "priority": r["priority"], "horizon": r["horizon"],
                        "findingIds": ids, **{k: r[k] for k in ("owner", "validate", "implementation", "risks")}, "cellIds": cells})
    analysis["recommendationDetails"] = details
    analysis["recommendations"] = [f"{d['title']}. {d['text']}".strip() for d in details]
    # Legacy comparison cells (Compare views): one column per like-for-like group with a favourable direction.
    analysis["dimensions"] = [g["label"] for g in bench["groups"] if g["direction"] != "neither"]
    analysis["cells"] = [{"competitorId": c["competitorId"], "dimension": g["label"], "position": c["position"], "label": c["display"],
                          "signal": c["text"], "evidence": c["evidence"]}
                         for g in bench["groups"] if g["direction"] != "neither" for c in g["cells"] if c.get("position")]
    cell_ids = {c["id"]: g["id"] for g in bench["groups"] for c in g["cells"]}
    insights = []
    for r in insight_recs:
        ids = [x.strip() for x in r.get("links", []) if x.strip() in cell_ids]
        if len(ids) < 2 or len({cell_ids[i] for i in ids}) != 1:
            report["dropped"].append({"kind": "insight", "title": r.get("title", ""), "reason": "not based on two verified cells of one like-for-like comparison"})
            continue
        insights.append({"title": r.get("title", ""), "text": r.get("text", ""), "cells": ids, "group": cell_ids[ids[0]]})
    analysis["insightDetails"] = insights
    analysis["landscapeInsights"] = [i["text"] for i in insights]
    analysis["evidenceGaps"] = gaps
    analysis["aiLimitations"] = executive.get("limitations", "")

    # Cross-perspective connections (Grand Synthesis): kept only when they rest on at least two existing findings from two
    # perspectives or two earlier analyses.
    fmod = {f["id"]: f.get("module") for f in analysis["findings"] if f["evidenceStatus"] != "insufficient"}
    forig = {f["id"]: {o["alias"] for o in f.get("origins") or []} for f in analysis["findings"]}
    themes = []
    for r in theme_recs:
        ids = list(dict.fromkeys(x.strip() for x in r.get("links", []) if x.strip() in fmod))
        if len(ids) < 2 or (len({fmod[i] for i in ids}) < 2 and len(set().union(*(forig.get(i, set()) for i in ids))) < 2):
            report["dropped"].append({"kind": "theme", "title": r.get("title", ""), "reason": "not based on two verified findings from different perspectives or analyses"})
            continue
        tg = C.tags(r)
        themes.append({"id": f"S{len(themes) + 1}", "title": r.get("title", ""), "text": r.get("text", ""), "detail": r.get("detail", ""),
                       "type": tg.get("type", "reinforcing").lower(), "strength": tg.get("strength", "Medium"), "findingIds": ids,
                       "modules": sorted({fmod[i] for i in ids if fmod[i]}), "analyses": sorted(set().union(*(forig.get(i, set()) for i in ids)))})
    if theme_recs or any(t["kind"] == "themes" for t in tasks):
        analysis["synthesisThemes"] = themes

    modules = module_status(plan_modules, tasks, analysis)
    incomplete = [m for m in modules if m["status"] in ("failed", "not_started", "incomplete")]
    analysis["workflow"] = {"modules": modules, "outcome": "incomplete" if incomplete else "complete",
                            "incompleteModules": [m["label"] for m in incomplete]}
    return {"analysis": analysis, "evidence": evidence, "report": report, "docs": docs}


_SUPPLIER = re.compile(r"\b(supplier|supplies|battery (?:maker|manufacturer|producer)|cell (?:maker|manufacturer)|component|parts maker|tier[- ]?1|"
                       r"contract manufacturer|wholesaler|ingredient supplier|vendor to)\b", re.I)


_COMPETITOR = re.compile(r"\b(sold|sells|sellers?|best-selling|deliveries|delivered|vehicles?|line-?up|models?|brand|retailer|launched|"
                         r"market share|customers|products?|services?|platform|subscribers|revenue)\b", re.I)
_ROLE_TAGS = {"competitor": "Competitor", "automaker": "Competitor", "manufacturer": "Competitor", "oem": "Competitor", "brand": "Competitor",
              "vendor": "Competitor", "retailer": "Competitor", "supplier": "Supplier", "customer": "Customer", "partner": "Partner", "other": "Other"}
_CONTRA_TYPES = {"contradiction": "contradiction", "revision": "revision", "definition": "definition", "period": "period", "geography": "geography"}


def company_role(rec: dict) -> tuple[str, str]:
    """The company's role in the market of the question: the role the model tagged, else Meridian Intelligence's reading of the record's
    own wording (disclosed). Industry-neutral: a direct competitor, a supplier, a customer, a partner or other."""
    tg = C.tags(rec).get("type", "").lower().strip()
    if tg in _ROLE_TAGS:
        return _ROLE_TAGS[tg], "tagged by the AI"
    text = f"{C.tags(rec).get('segment', '')} {rec.get('text', '')}"
    if _SUPPLIER.search(text):
        return "Supplier", "classified by Meridian Intelligence from the record's wording (\u201c" + _SUPPLIER.search(text).group(0) + "\u201d)"
    if (m := _COMPETITOR.search(text)):
        return "Competitor", "classified by Meridian Intelligence from the record's wording (\u201c" + m.group(0) + "\u201d)"
    return "Not stated", ""


def _stated(v: str) -> str:
    v = (v or "").strip()
    return "" if v.lower() in ("", "not stated", "n/a", "none", "unknown") else v


def _nature(v: str) -> str:
    v = (v or "").strip().lower()
    return {"reported": "reported", "historical": "reported", "actual": "reported", "forecast": "forecast", "projection": "forecast",
            "outlook": "forecast", "estimate": "estimate", "estimated": "estimate"}.get(v, "")


PROFILE_VOCAB = ("launch launched product products service services price pricing premium discount strategy invest investment acquisition "
                 "partnership expansion plant capacity revenue profit loss margin share strength weakness risk opportunity growth customers")
PROFILE_DIMENSIONS = ("Products and services", "Pricing position", "Strategy and moves", "Financial performance", "Strengths", "Weaknesses",
                      "Risks", "Opportunities")


def profiles(recs: list[dict], competitors: list[dict], docs: list[PromptDocument], evidence: list[dict]):
    """Profile statements attached to identified companies; each is kept only with a verified supporting quotation."""
    from app.pipeline import _Verifier

    v = _Verifier(docs)
    for e in evidence:  # continue evidence numbering after the evidence already assigned
        n = int(e["id"].split("-E")[1])
        v._seq[e["sourceId"]] = max(v._seq.get(e["sourceId"], 0), n)
    by_name = {C.norm_name(c["name"]): c for c in competitors}
    dropped = []
    for c in competitors:
        c["profile"] = []
    for i, r in enumerate(recs, start=1):
        c = by_name.get(C.norm_name(r.get("key") or r.get("title", "")))
        title = (r.get("title") or "").strip()
        dim = next((d for d in PROFILE_DIMENSIONS if d.lower() == title.lower()), title or "Profile")
        if not c:
            dropped.append({"kind": "profile", "title": f"{r.get('key', '')} · {dim}", "reason": "not one of the identified companies"})
            continue
        ev = [e for x in r.get("cites", []) if (e := v.check(parse_citation(x, "supports"), "profile", f"P{i}", f"{c['name']} · {dim}"))]
        if not ev:
            dropped.append({"kind": "profile", "title": f"{c['name']} · {dim}", "reason": "no verifiable citation"})
            continue
        c["profile"].append({"dimension": dim, "text": (r.get("text") or "").strip(), "evidence": [e["id"] for e in ev]})
    return v.evidence, {"dropped": dropped, "rejected": v.rejected, "counts": v.counts}


# ── Finding-level checks ──────────────────────────────────────────────────────


def finding_checks(f: dict, cited_texts: list[str]) -> list[dict]:
    """Deterministic flags. A quotation that matches its source shows the words exist there; it does not show that the
    finding's interpretation is right, so every finding stays subject to analyst review."""
    out = []
    if f["evidenceStatus"] == "insufficient":
        out.append({"kind": "no_support", "text": "No supporting citation survived verification."})
    if f.get("independentSources", 0) == 1 and f["evidenceStatus"] != "insufficient":
        g = f["sourceGroups"][0]["label"] if f.get("sourceGroups") else "one organisation"
        out.append({"kind": "single_source", "text": f"Rests on a single independent source ({g})."})
    period = (f.get("period") or "").strip()
    if not period or period.lower() in ("not stated", "n/a", "unknown"):
        out.append({"kind": "no_period", "text": "The period the claim refers to is not stated."})
    else:
        years = re.findall(r"(?:19|20)\d\d", period)
        if years and not any(y in t for y in years for t in cited_texts):
            out.append({"kind": "period_not_in_evidence", "text": f"The period ({period}) does not appear in the cited passages."})
    figs = unsupported_figures(f["statement"], cited_texts)
    if figs:
        out.append({"kind": "unsupported_figure", "text": f"{', '.join(figs)} not found in the cited passages."})
    if f.get("nature") in ("forecast", "estimate"):
        out.append({"kind": f["nature"], "text": "A forecast or projection, not a reported result." if f["nature"] == "forecast"
                    else "An estimate the source flags as approximate."})
    if len(re.findall(r"[.!?](?:\s|$)", f["statement"].strip())) > 2:
        out.append({"kind": "compound_claim", "text": "The statement may combine several claims."})
    return out


def _relate(findings: list[dict], ev_by_id: dict) -> None:
    """Related claims (same wording, or the same supporting passage and the same figures): grouped, never merged or deleted."""
    def figs(s: str) -> frozenset:
        return frozenset(re.findall(r"\d[\d,.]*", s))
    info = {f["id"]: (normalise(f["statement"]), {ev_by_id[e]["passageId"] for e in f["evidence"] if e in ev_by_id and ev_by_id[e]["relation"] == "supports"}, figs(f["statement"]))
            for f in findings}
    for f in findings:
        a = info[f["id"]]
        f["relatedTo"] = [g["id"] for g in findings if g["id"] != f["id"] and
                          (a[0] == info[g["id"]][0] or (a[1] & info[g["id"]][1] and a[2] and a[2] == info[g["id"]][2]))]


def priority(findings: list[dict], limit: int = PRIORITY_LIMIT) -> list[str]:
    """A bounded subset for synthesis: verified findings ranked by impact, independent corroboration and clean checks,
    with each module's best finding first so no module is crowded out. A ranking rule, not a confidence score."""
    impact = {"High": 3, "Medium": 2, "Low": 1}
    ok = [f for f in findings if f["evidenceStatus"] != "insufficient"]
    seen: set[str] = set()
    ranked = []
    for f in sorted(ok, key=lambda f: -(2 * impact.get(f["impact"], 1) + min(f.get("independentSources", 0), 3)
                                          - 2 * sum(c["kind"] in ("unsupported_figure", "period_not_in_evidence") for c in f.get("checks", [])))):
        if any(r in seen for r in f.get("relatedTo", [])):
            continue  # a related claim is already in the subset
        ranked.append(f)
        seen.add(f["id"])
    first = []
    for m in TOPIC_MODULES:
        top = next((f for f in ranked if f.get("module") == m), None)
        if top:
            first.append(top["id"])
    rest = [f["id"] for f in ranked if f["id"] not in first]
    return (first + rest)[:limit]


# ── Benchmark ─────────────────────────────────────────────────────────────────


def benchmark(fact_recs: list[tuple[dict, dict]], missing: list[str], metrics: list[dict], competitors: list[dict], docs: list[PromptDocument],
              evidence: list[dict], passage_text: dict[str, str]):
    from app.pipeline import _Verifier

    v = _Verifier(docs)
    for e in evidence:  # continue evidence numbering after the findings' evidence
        n = int(e["id"].split("-E")[1])
        v._seq[e["sourceId"]] = max(v._seq.get(e["sourceId"], 0), n)
    by_name = {C.norm_name(c["name"]): c for c in competitors}
    metric_by = {C.norm_name(m["name"]): m for m in metrics}
    dropped: list[dict] = []
    facts: list[dict] = []
    for i, (r, t) in enumerate(fact_recs, start=1):
        tg = C.tags(r)
        company = by_name.get(C.norm_name(r.get("title", "")))
        title = f"{r.get('title', '')} · {r.get('key', '')}"
        if not company:
            dropped.append({"kind": "fact", "title": title, "reason": "company is not an identified direct competitor (unknown company, or a supplier)"})
            continue
        ev = [e for c in r.get("cites", []) if (e := v.check(parse_citation(c, "supports"), "fact", f"B{i}", title))]
        if not ev:
            dropped.append({"kind": "fact", "title": title, "reason": "no verifiable citation"})
            continue
        m = metric_by.get(C.norm_name(r.get("key", "")))
        value = C.parse_value(tg.get("value", ""))
        cited = [passage_text.get(e["passageId"], e["quote"]) for e in ev]
        reasons = []
        if m is None:
            reasons.append("metric is not one of the benchmark metrics")
        if value is None:
            reasons.append("no numeric value stated")
        elif not any(C.value_in_text(value, x) for x in cited):
            reasons.append("value not found in the cited passage")
        if not C.norm_period(tg.get("period", "")):
            reasons.append("period not stated")
        unit = tg.get("unit") or (m["unit"] if m else "")
        if m and unit and C.norm_name(unit) != C.norm_name(m["unit"]):
            reasons.append(f"unit ({unit}) differs from the metric's unit ({m['unit']})")
        facts.append({"id": f"B{i}", "competitorId": company["id"], "company": company["name"], "metric": m["name"] if m else r.get("key", ""),
                      "unit": unit, "direction": m["direction"] if m else "neither", "value": value, "valueText": tg.get("value", ""),
                      "period": tg.get("period", ""), "geography": tg.get("geography", ""), "basis": tg.get("basis", ""), "text": r.get("text", ""),
                      "level": (tg.get("level") or "").strip().lower(),
                      "evidence": [e["id"] for e in ev], "sourceIds": sorted({e["sourceId"] for e in ev}), "issues": reasons, "taskKey": t["key"]})
    ev_lookup = {e["id"]: e for e in v.evidence}
    # Like-for-like groups: same metric, unit, period and geography, with at least two companies.
    buckets: dict[tuple, list[dict]] = {}
    for f in facts:
        if f["issues"]:
            continue
        # A brand's figure is never compared with a group's or a segment's: the level is part of like-for-like.
        buckets.setdefault((C.norm_name(f["metric"]), C.norm_name(f["unit"]), C.norm_period(f["period"]), C.norm_geo(f["geography"]), f.get("level", "")), []).append(f)
    groups = []
    for key, fs in buckets.items():
        companies = {f["competitorId"] for f in fs}
        if len(companies) < 2:
            for f in fs:
                f["issues"].append(f"no other company has {f['metric']} for {f['period'] or 'this period'} ({f['geography'] or 'geography not stated'}"
                                   + (f", {f['level']} level" if f.get("level") else "") + ")")
            continue
        gid = f"M{len(groups) + 1}"
        cells = []
        for j, cid in enumerate(sorted(companies, key=lambda c: next(x["company"] for x in fs if x["competitorId"] == c)), start=1):
            own = [x for x in fs if x["competitorId"] == cid]
            vals = sorted({x["value"] for x in own})
            cells.append({"id": f"{gid}.{j}", "competitorId": cid, "company": own[0]["company"], "value": vals[0] if len(vals) == 1 else None,
                          "values": vals, "conflict": len(vals) > 1, "display": " / ".join(_fmt(x, own[0]["unit"]) for x in vals),
                          "text": own[0]["text"], "basis": "; ".join(sorted({x["basis"] for x in own if x["basis"]})),
                          "evidence": [e for x in own for e in x["evidence"]], "sourceIds": sorted({s for x in own for s in x["sourceIds"]}),
                          "factIds": [x["id"] for x in own], "position": None})
            for x in own:
                x["groupId"] = gid
        f0 = fs[0]
        direction = f0["direction"]
        clean = [c for c in cells if not c["conflict"]]
        if direction in ("higher", "lower") and len(clean) >= 2:
            best = max(c["value"] for c in clean) if direction == "higher" else min(c["value"] for c in clean)
            for c in clean:
                close = abs(c["value"] - best) <= 0.02 * max(abs(best), 1e-9)
                c["position"] = "advantage" if c["value"] == best else ("parity" if close else "gap")
        bases = {C.norm_name(re.sub(r"\([^)]*\)", "", c["basis"])) for c in cells if c["basis"]}
        tables = {(e["sourceId"], e.get("location", "")) for x in fs for e in [ev_lookup.get(i, {}) for i in x["evidence"]] if e}
        one_table = len({s for s, _ in tables}) == 1 and all("Table" in (passage_text.get(ev_lookup[i]["passageId"], "")[:20]) for x in fs for i in x["evidence"] if i in ev_lookup)
        groups.append({"id": gid, "metric": f0["metric"], "unit": f0["unit"], "period": f0["period"], "geography": f0["geography"], "level": f0.get("level", ""),
                       "direction": direction, "label": f"{f0['metric']} ({f0['unit']}) · {f0['period']} · {f0['geography']}",
                       "cells": cells, "basisDiffers": len(bases) > 1 and not one_table,
                       "notes": ([f"All values come from one table in {next(iter(tables))[0]}: same source, definition and period."] if one_table else
                                 ["The AI describes what is counted differently for some companies; check the basis before comparing."] if len(bases) > 1 else [])
                       + (["A company has conflicting values in this group; it is shown but not positioned."] if len(clean) < len(cells) else [])})
    notcomp = [{"factId": f["id"], "competitorId": f["competitorId"], "company": f["company"], "metric": f["metric"], "period": f["period"], "geography": f["geography"],
                "display": _fmt(f["value"], f["unit"]) if f["value"] is not None else f["valueText"], "reason": "; ".join(f["issues"]),
                "evidence": f["evidence"]} for f in facts if f["issues"]]
    miss = []
    for x in missing:
        parts = [p.strip() for p in x.split("|")]
        if len(parts) >= 2 and parts[0] and parts[1]:
            miss.append({"company": parts[0], "metric": parts[1], "reason": "not stated in the passages provided"})
    bench = {"metrics": metrics, "groups": groups, "facts": facts, "notComparable": notcomp, "missing": miss}
    return bench, v.evidence, {"dropped": dropped, "rejected": v.rejected, "counts": v.counts}


def _fmt(v: float | None, unit: str) -> str:
    if v is None:
        return "—"
    s = f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}".rstrip("0").rstrip(".")
    u = (unit or "").strip()
    if u in ("%", "percent", "per cent"):
        return f"{s}%"
    return f"{s} {u}".strip()


# ── Module checklist ──────────────────────────────────────────────────────────


def module_status(plan_modules: list[dict], tasks: list[dict], a: dict) -> list[dict]:
    out = []
    by_module: dict[str, list[dict]] = {}
    for t in tasks:
        by_module.setdefault(t["module"], []).append(t)
    findings = a["findings"]
    for pm in plan_modules:
        key = pm["key"]
        ts = sorted(by_module.get(key, []), key=lambda t: t["seq"])
        notes: list[str] = []
        counts: dict[str, int] = {}
        short_rec = False  # strategy only: fewer than two recommendations linked to verified findings
        if key == "sources":
            out.append({"key": key, "label": pm["label"], "status": "verified", "statusLabel": MODULE_STATUS_LABELS["verified"],
                        "notes": [f"{pm['coverage']['documents']} documents from {pm['coverage']['independentSources']} independent sources."],
                        "counts": {}, "tasks": [], "resumable": False})
            continue
        if pm["status"] == "not_selected":  # outside the analyst's focus: never failed or incomplete
            out.append({"key": key, "label": pm["label"], "status": "not_selected", "statusLabel": MODULE_STATUS_LABELS["not_selected"],
                        "notes": [], "counts": {}, "tasks": [], "resumable": False})
            continue
        if pm["status"] in ("not_applicable", "excluded"):
            out.append({"key": key, "label": pm["label"], "status": "not_applicable", "statusLabel": MODULE_STATUS_LABELS["not_applicable"],
                        "notes": pm["reasons"][-1:], "counts": {}, "tasks": [], "resumable": False})
            continue
        if pm["status"] == "insufficient":
            out.append({"key": key, "label": pm["label"], "status": "insufficient", "statusLabel": MODULE_STATUS_LABELS["insufficient"],
                        "notes": pm["reasons"][-1:], "counts": {}, "tasks": [], "resumable": False})
            continue
        if key in TOPIC_MODULES:
            mine = [f for f in findings if f.get("module") == key]
            ok = [f for f in mine if f["evidenceStatus"] != "insufficient"]
            counts = {"findings": len(ok)}
            single = sum(1 for f in ok if f.get("independentSources", 0) == 1)
            if ok and single:
                notes.append(f"{single} of {len(ok)} verified findings rest on a single independent source.")
            if len(mine) > len(ok):
                notes.append(f"{len(mine) - len(ok)} finding(s) had no verifiable supporting citation.")
            if key == "market":
                counts["trends"] = len(a["trends"])
        elif key == "competitors":
            b = a.get("benchmark") or {}
            counts = {"companies": len(a["competitors"]), "comparisons": len(b.get("groups", [])), "facts": len(b.get("facts", [])),
                      "profiles": sum(len(c.get("profile", [])) for c in a["competitors"]), "insights": len(a.get("insightDetails", []))}
            if b.get("notComparable"):
                notes.append(f"{len(b['notComparable'])} fact(s) could not be compared like for like.")
            if b.get("notAssessed"):
                notes.append("Named but not assessed (too little evidence): " + ", ".join(x["company"] for x in b["notAssessed"]) + ".")
        elif key == "crosssource":
            real = [x for x in a["contradictions"] if x.get("category", "contradiction") == "contradiction"]
            counts = {"contradictions": len(real), "revisions": sum(1 for x in a["contradictions"] if x.get("category") == "revision"),
                      "definitionDifferences": len(a["contradictions"]) - len(real) - sum(1 for x in a["contradictions"] if x.get("category") == "revision"),
                      "connections": len(a["connections"])}
        elif key == "strategy":
            counts = {"implications": len(a["implications"]), "recommendations": len(a["recommendationDetails"]), "openQuestions": len(a["openQuestions"])}
            if any(x["status"] in DONE for x in ts) and len(a["recommendationDetails"]) < 2:
                # Returned recommendations count only once linked to verified findings; fewer than two leaves the module unfinished.
                notes.append(f"{len(a['recommendationDetails'])} recommendation(s) linked to verified findings; at least 2 are required.")
                short_rec = True
        elif key == "executive":
            counts = {"summary": int(bool(a.get("takeaway")))}
        elif key == "themes":
            counts = {"themes": len(a.get("synthesisThemes") or [])}
        stale = False
        if key in ("strategy", "executive"):
            upstream_kinds = {"strategy": ("topic", "roster", "facts", "insights", "cross"), "executive": ("topic", "roster", "facts", "insights", "cross", "strategy")}[key]
            newest = max([x.get("completed_order") or 0 for x in tasks if x["kind"] in upstream_kinds and x["status"] in DONE] + [0])
            own = max([max(x.get("completed_order") or 0, (x.get("checks") or {}).get("confirmedOrder") or 0) for x in ts if x["status"] in DONE] + [0])
            if own and newest > own:
                stale = True
                notes.append("Out of date: written before results it depends on were completed or changed. Refresh it to include them.")
        for t in ts:
            notes += [p for p in (t.get("checks") or {}).get("problems", [])]
            if t["status"] in ("failed", "uncertain"):
                notes.append(f"{t['label']}: {t.get('error') or t['status']}")
            elif t["status"] in ("skipped", "budget", "insufficient", "not_applicable") and t.get("note"):
                notes.append(f"{t['label']}: {t['note']}")
        essential = [t for t in ts if t["status"] != "not_applicable"]
        statuses = {t["status"] for t in essential}
        produced = sum(counts.values()) > 0
        failed_like, pending_like = {"failed", "uncertain"}, {"planned", "skipped", "budget"}
        if not essential:
            status = "not_applicable"
        elif produced:
            if statuses & set(UNFINISHED) or short_rec or stale:
                status = "incomplete"
                notes.append("Some tasks of this module did not complete or returned less than their contract requires; "
                             "the verified part is kept. Resume them to complete the module.")
            else:
                status = "limited" if notes else "verified"
        elif statuses & failed_like:
            status = "failed"
        elif statuses & pending_like:
            status = "not_started"
        else:  # every task ran (or found nothing to do) and no verified output resulted
            status = "insufficient"
        resumable = any(t["status"] in ("failed", "uncertain", "partial", "skipped", "budget", "planned") for t in ts)
        out.append({"key": key, "label": pm["label"], "status": status, "statusLabel": MODULE_STATUS_LABELS[status], "notes": notes,
                    "counts": counts, "tasks": [t["key"] for t in ts], "resumable": resumable})
    return out


# ── Context passed to downstream tasks (verified material only) ───────────────


def findings_lines(a: dict, ids: list[str]) -> list[str]:
    by = {f["id"]: f for f in a["findings"]}
    ev = a["evidence"]
    lines = []
    for i in ids:
        f = by[i]
        docs = sorted({ev[e]["sourceId"] for e in f["evidence"] if e in ev and ev[e]["relation"] == "supports"})
        flags = "; ".join(c["text"] for c in f.get("checks", []))
        nature = (f"{f['nature']}; " if f.get("nature") in ("forecast", "estimate") else "") + (f"definition: {f['definition']}; " if f.get("definition") else "")
        origin = (f"from {', '.join(o['alias'] + '·' + o['findingId'] for o in f['origins'])}; ") if f.get("origins") else ""
        lines.append(f"- {f['id']} [{MODULE_BY_KEY[f['module']].label if f.get('module') in MODULE_BY_KEY else f['category']}; {origin}period {f.get('period') or 'not stated'}; {nature}"
                     f"scope {f.get('scope') or 'not stated'}; documents {', '.join(docs)}; {f.get('independentSources', 0)} independent source(s)]: "
                     f"{f['title']}. {f['statement']}" + (f" Checks: {flags}" if flags else ""))
    return lines


def material_signature(a: dict, kind: str) -> str:
    """What a synthesis task's answer depends on, independent of wording around it: verified findings it is given, the
    like-for-like benchmark and insights, contradictions, and (for the executive summary) the recommendations and implications."""
    import hashlib, json as _json

    by = {f["id"]: f for f in a["findings"]}
    parts = {"findings": [(i, by[i]["statement"]) for i in a.get("priorityFindings", []) if i in by],
             "benchmark": [(g["label"], [(c["company"], c["display"]) for c in g["cells"]]) for g in (a.get("benchmark") or {}).get("groups", [])],
             "insights": [i["text"] for i in a.get("insightDetails", [])],
             "profiles": [(c["name"], [(x["dimension"], x["text"]) for x in c.get("profile") or []]) for c in a.get("competitors", [])],
             "contradictions": [(x["claimA"]["text"], x["claimB"]["text"]) for x in a["contradictions"]]}
    parts["themes"] = [(x["title"], x["findingIds"]) for x in a.get("synthesisThemes") or []]
    if kind == "executive":
        parts["recommendations"] = [(r["title"], r["findingIds"]) for r in a.get("recommendationDetails", [])]
        parts["implications"] = [(i["title"], i["findingIds"]) for i in a["implications"]]
    return hashlib.sha256(_json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


def module_lines(a: dict, exclude: tuple[str, ...] = ()) -> list[str]:
    """Status of the other modules. A synthesis task never receives its own (pre-refresh) status, which it would otherwise
    report as a limitation of the summary it is writing."""
    return [f"- {m['label']}: {m['statusLabel']}" + (f" ({'; '.join(m['notes'][:2])})" if m["notes"] else "")
            for m in a["workflow"]["modules"] if m["key"] not in exclude and m.get("status") != "not_selected"]


def profile_lines(a: dict) -> list[str]:
    lines = []
    for c in a.get("competitors", []):
        for x in c.get("profile") or []:
            lines.append(f"- {c['name']} ({c.get('role', 'role not stated')}) · {x['dimension']}: {x['text']}")
    na = (a.get("benchmark") or {}).get("notAssessed") or []
    if na:
        lines.append("Named but not assessed (too little evidence): " + "; ".join(f"{x['company']} ({x['reason']})" for x in na))
    return lines or ["No verified competitor profile."]


def benchmark_lines(a: dict, with_ids: bool = False) -> list[str]:
    b = a.get("benchmark") or {}
    lines = []
    for g in b.get("groups", []):
        lines.append(f"Comparison {g['id']}: {g['label']} (favourable: {g['direction']})" + (f" Note: {' '.join(g['notes'])}" if g["notes"] else ""))
        for c in g["cells"]:
            lines.append(f"  - {c['id'] + ': ' if with_ids else ''}{c['company']} = {c['display']}" + (f" (basis: {c['basis']})" if c["basis"] else "")
                         + f" [sources {', '.join(c['sourceIds'])}]")
    if not lines:
        lines.append("No like-for-like comparison could be verified.")
    return lines


def _block(tag: str, lines: list[str]) -> str:
    return f"<{tag}>\n" + escape("\n".join(lines)) + f"\n</{tag}>"


CHALLENGER_TOKENS = 5_000  # passages from other documents that address the same subject as a finding (estimated tokens)


def cross_inputs(a: dict, docs: list[PromptDocument]) -> tuple[list[PromptDocument], str]:
    """The priority findings, every passage they cite, and "challenger" passages: for each finding, the most similar passage
    with figures from a document it does not cite. Without them the comparison could only see sources that already agree
    with the findings, and a revised or conflicting figure in an uncited document would never be compared."""
    ids = a["priorityFindings"][:16]
    by = {f["id"]: f for f in a["findings"]}
    pids = {a["evidence"][e]["passageId"] for i in ids for e in by[i]["evidence"] if e in a["evidence"]}
    used = 0
    for i in ids[:10]:
        f = by[i]
        cited_docs = {a["evidence"][e]["sourceId"] for e in f["evidence"] if e in a["evidence"]}
        scores = retrieval._bm25(docs, retrieval.terms(f"{f['title']} {f['statement']} {f.get('metric', '')}"))
        best = max(scores.values(), default=0.0)
        doc_of = {p.id: d.id for d in docs for p in d.passages}
        text = {p.id: p.text for d in docs for p in d.passages}
        for pid, sc in sorted(scores.items(), key=lambda kv: -kv[1])[:40]:
            if sc < 0.4 * best or sc <= 0:
                break
            if doc_of[pid] in cited_docs or pid in pids or not re.search(r"\d", text[pid]):
                continue
            cost = retrieval.passage_cost(PromptPassage(pid, "", text[pid]))
            if used + cost <= CHALLENGER_TOKENS:
                pids.add(pid)
                used += cost
            break
    sel = retrieval.restrict(docs, sorted(pids)) if pids else []
    scope_of = {d.id: d.scope for d in docs}
    for d in sel:
        d.scope = scope_of.get(d.id, "")
    return sel, _block("verified_findings", findings_lines(a, ids))


def theme_lines(a: dict) -> list[str]:
    return [f"- {x['id']} ({x['type']}, {x['strength']}): {x['title']}. {x['text']} [rests on {', '.join(x['findingIds'])}]" for x in a.get("synthesisThemes") or []]


def themes_context(a: dict) -> str:
    ids = [f["id"] for f in a["findings"] if f["evidenceStatus"] != "insufficient" and f["id"] in set(a["priorityFindings"])]
    return _block("verified_findings", findings_lines(a, ids))


def strategy_context(a: dict, exclude: tuple[str, ...] = ("strategy",)) -> str:
    parts = [_block("verified_findings", findings_lines(a, a["priorityFindings"])),
             _block("competitor_benchmark", benchmark_lines(a, with_ids=True)),
             _block("competitor_profiles", profile_lines(a)),
             _block("contradictions", [f"- {x['id']} ({x.get('category', 'contradiction')}): {x['title']}. A: {x['claimA']['text']} B: {x['claimB']['text']} ({x['comparability']})"
                                       for x in a["contradictions"]] or ["None recorded."]),
             _block("module_status", module_lines(a, exclude))]
    if a.get("synthesisThemes"):
        parts.insert(1, _block("cross_perspective_connections", theme_lines(a)))
    return "\n\n".join(parts)


def executive_context(a: dict) -> str:
    recs = [f"- {r['id']} ({r['priority']} priority, {r['horizon']}): {r['title']} [rests on {', '.join(r['findingIds'])}]" for r in a["recommendationDetails"]]
    imps = [f"- {i['id']}: {i['title']} ({i['label']}) [rests on {', '.join(i['findingIds'])}]" for i in a["implications"]]
    return strategy_context(a, ("executive",)) + "\n\n" + _block("recommendations", recs or ["None: no recommendation was returned or verified (see module status)."]) + "\n\n" + _block("implications", imps or ["None."])


def insights_context(a: dict) -> str:
    return _block("verified_benchmark", benchmark_lines(a, with_ids=True))


def fact_docs(all_docs: list[PromptDocument], question: str, companies: list[str], metrics: list[dict], geography: list[str], budget_tokens: int,
              vocab: str | None = None) -> list[PromptDocument]:
    """Passages that name at least one of the batch's companies, ranked by the metric vocabulary."""
    def variants(n: str) -> list[re.Pattern]:
        legal = re.sub(r"\b(?:inc|incorporated|corp|corporation|company|co|ltd|plc|group|ag|se|sa)\b\.?", "", n, flags=re.I).strip(" ,.")
        short = re.sub(r"\b(?:motors?|motor company|automotive|holdings?|technologies)\b\.?", "", legal, flags=re.I).strip(" ,.")
        out = [re.compile(rf"\b{re.escape(x)}\b", re.I) for x in {n, legal} if len(x) >= 2]
        if short and short != legal and len(short) >= 3:  # "Ford Motor Company" -> "Ford": matched case-sensitively, as a name
            out.append(re.compile(rf"\b{re.escape(short)}\b"))
        return out
    per_company = {c: variants(c) for c in companies}
    pats = [rx for v in per_company.values() for rx in v]
    pool = [PromptDocument(id=d.id, title=d.title, filename=d.filename, type=d.type, date=d.date, publisher=d.publisher,
                           passages=[p for p in d.passages if any(rx.search(p.text) for rx in pats)], scope=d.scope) for d in all_docs]
    pool = [d for d in pool if d.passages]
    if not pool:
        return []
    # Tables that list several of these companies are where like-for-like figures are; they are always included first,
    # together with the whole table they belong to (its other parts carry the remaining companies' rows).
    def named(text: str) -> int:
        return sum(1 for v in per_company.values() if any(rx.search(text) for rx in v))
    first: dict[str, set[str]] = {}
    used = 0
    for d in all_docs:
        tables: dict[str, list] = {}
        for p in d.passages:
            m = re.match(r"(Table \d+) columns: ([^.]*)\.", p.text)
            if m and "Row:" in p.text:
                tables.setdefault(m.group(1) + "|" + m.group(2), []).append(p)
        for parts in tables.values():
            hits = sum(named(p.text) for p in parts)
            if hits >= 2 or (hits >= 1 and len(companies) == 1):
                cost = sum(retrieval.passage_cost(p) for p in parts)
                if used + cost <= budget_tokens // 2:
                    first.setdefault(d.id, set()).update(p.id for p in parts)
                    used += cost
    vocab = vocab or (" ".join(m["name"] + " " + m["unit"] for m in metrics) + " " + MODULE_BY_KEY["competitors"].vocab)
    rest = [PromptDocument(id=d.id, title=d.title, filename=d.filename, type=d.type, date=d.date, publisher=d.publisher,
                           passages=[p for p in d.passages if p.id not in first.get(d.id, set())], scope=d.scope) for d in pool]
    rest = [d for d in rest if d.passages]
    sel, _ = (retrieval.select_facets(rest, question, budget_tokens - used, {"facts": 1.0}, geography, facets={"facts": vocab},
                                      company_terms=" ".join(companies)) if rest and budget_tokens - used > 0 else ([], {}))
    keep = {pid for ids in first.values() for pid in ids} | {p.id for d in sel for p in d.passages}
    out = [PromptDocument(id=d.id, title=d.title, filename=d.filename, type=d.type, date=d.date, publisher=d.publisher,
                          passages=[p for p in d.passages if p.id in keep], scope=d.scope) for d in all_docs]
    return [d for d in out if d.passages]


__all__ = ["assemble", "cross_inputs", "strategy_context", "executive_context", "insights_context", "fact_docs", "MODULES", "render_documents", "Citation"]
