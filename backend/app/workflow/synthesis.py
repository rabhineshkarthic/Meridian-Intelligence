"""Grand Synthesis: combine completed analyses of one project into one consolidated assessment, without re-running them.

How it works
- The analyst picks completed analyses of the same project. Each one's verified material (findings with their original
  quotations, trends, competitors and competitor profiles) is brought into a new workflow run as already-completed
  "import" tasks: nothing is sent to the AI for them, and the source analyses are only read, never changed.
- Every imported quotation is checked again against the current documents (the same citation check as any analysis),
  so a conclusion traces to the original passage, and a quotation that no longer matches is reported and excluded.
- Duplicates collapse: the same statement, or the same supporting quotations, from several analyses becomes one finding
  that lists every analysis it came from. Independence is counted from the documents and publishers behind the
  evidence, so five analyses of the same annual report remain one source.
- Three or four bounded synthesis tasks then run with the existing approval, spending, checkpoint and resume rules:
  cross-perspective connections (themes), cross-source agreements and contradictions, strategy and the executive summary.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime

from app import budget, config, db, retrieval
from app.insight_checks import independent_sources
from app.llm.prompt import render_documents
from app.workflow import merge, orchestrator as O, plan as P, workspace as W
from app.workflow import tasks as T
from app.workflow.orchestrator import WorkflowError

SYNTHESIS_VERSION = "synthesis-2026-11-17.1"
CATEGORY_MODULE = {"market": "market", "consumer": "consumers", "pricing": "pricing", "regulation": "regulation", "risk": "regulation",
                   "product": "product", "strategy": "strategyscan", "competition": "market", "competitors": "market"}
MODULE_FOCUS = {m: f.key for f in P.FOCUS_AREAS for m in f.modules if m != "crosssource"} | {"strategyscan": "strategy"}
STALE_DAYS = 180


def _focus_labels(run: dict) -> list[str]:
    scope = ((db.loads(run.get("raw_output"), {}) or {}).get("plan") or {}).get("focus")
    return [f["label"] for f in scope["selected"]] if scope else []


def _is_synthesis(run: dict) -> bool:
    return bool(((db.loads(run.get("raw_output"), {}) or {}).get("plan") or {}).get("synthesis"))


def _module_of(f: dict) -> str:
    if f.get("module") in P.BY_KEY:
        return f["module"]
    return CATEGORY_MODULE.get((f.get("category") or "").strip().lower(), "market")


def _verified(a: dict) -> list[dict]:
    return [f for f in a.get("findings", []) if f.get("evidenceStatus") != "insufficient"]


def eligibility(r: dict) -> tuple[bool, str]:
    """Whether a run can be combined, and why not."""
    a = db.loads(r.get("analysis"), {}) or {}
    if r["status"] != "completed":
        return False, ("Still running." if r["status"] in ("queued", "running") else "Did not complete (failed or stopped).")
    if _is_synthesis(r):
        return False, "A Grand Synthesis itself: combine the original analyses instead."
    if not _verified(a) and not a.get("competitors"):
        return False, "No verified finding to combine."
    return True, ""


def candidates(project_id: str, qualified: bool = False) -> dict:
    """Every analysis of the project (and, in a consolidated workspace, every linked analysis of another project), whether it
    can be combined, and why not. Free and read-only."""
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise WorkflowError(404, "Project not found.")
        linked = W.links(conn, project_id)
        runs = [dict(r) for r in conn.execute(f"SELECT * FROM runs WHERE project_id=? OR id IN ({','.join('?' * len(linked))}) ORDER BY project_id=?, completed_at, seq",
                                              (project_id, *linked, project_id))]
        projects = {r["id"]: dict(r) for r in conn.execute("SELECT id, name, code FROM projects")}
        labels = {r["id"]: W.run_label(conn, r, None if qualified else project_id) for r in runs}
    out = []
    for r in runs:
        a = db.loads(r.get("analysis"), {}) or {}
        wf = a.get("workflow") or {}
        synth = _is_synthesis(r)
        verified = _verified(a)
        eligible, reason = eligibility(r)
        link = linked.get(r["id"])
        if link and hashlib.sha256((r["analysis"] or "").encode()).hexdigest() != link["analysis_sha256"]:
            eligible, reason = False, "Changed since it was linked to this workspace."
        limits = [*(wf.get("incompleteModules") or [])]
        pr = projects.get(r["project_id"], {})
        out.append({"runId": r["id"], "label": labels[r["id"]], "question": r["question"], "completedAt": r.get("completed_at") or r.get("started_at"),
                    "projectId": r["project_id"], "projectCode": pr.get("code", ""), "projectName": pr.get("name", ""), "linked": bool(link),
                    "status": r["status"], "outcome": r.get("outcome"), "kind": "synthesis" if synth else ("workflow" if r.get("raw_format") == T.RAW_FORMAT else "single-pass"),
                    "focus": _focus_labels(r), "legacy": r.get("raw_format") != T.RAW_FORMAT or not _focus_labels(r),
                    "findings": len(verified), "competitors": len(a.get("competitors") or []), "incompleteModules": limits,
                    "aiLimitations": a.get("aiLimitations", ""), "eligible": eligible, "reason": reason,
                    "selectedByDefault": eligible and r.get("outcome") != "incomplete",
                    "note": "Incomplete analysis: its verified part can be combined, with that limitation disclosed." if eligible and r.get("outcome") == "incomplete" else ""})
    return {"projectId": project_id, "analyses": out, "focusAreas": [{"key": f.key, "label": f.label} for f in P.FOCUS_AREAS],
            "workspace": bool(linked)}


def _sources(conn, project_id: str, run_ids: list[str]) -> list[dict]:
    if len(set(run_ids)) != len(run_ids) or len(run_ids) < 2:
        raise WorkflowError(422, "Select at least two different completed analyses to combine.")
    if len(run_ids) > 10:
        raise WorkflowError(422, "Combine at most ten analyses at once.")
    out = []
    linked = W.links(conn, project_id)
    for i, rid in enumerate(run_ids, start=1):
        r = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone())
        link = linked.get(rid)
        if not r or (r["project_id"] != project_id and not link):
            raise WorkflowError(422, "Every analysis must belong to this project or be linked to it; analyses of other projects are never combined.")
        if r["status"] != "completed" or _is_synthesis(r):
            raise WorkflowError(422, f"R{r['seq']} cannot be combined: only completed analyses (not a Grand Synthesis) can be.")
        sha = hashlib.sha256((r["analysis"] or "").encode()).hexdigest()
        label = W.run_label(conn, r, project_id)
        if link and sha != link["analysis_sha256"]:
            raise WorkflowError(422, f"{label} has changed since it was linked to this workspace: it is not combined.")
        a = db.loads(r["analysis"], {}) or {}
        out.append({"alias": f"A{i}", "run": r, "analysis": a, "sha": sha, "label": label, "docMap": link["doc_map"] if link else None})
    return out


def _remap(src: dict, cites: list[dict]) -> list[dict]:
    """A linked analysis's citations in the workspace's document numbering. A citation that cannot be mapped stops the
    synthesis (never silently dropped)."""
    m = src.get("docMap")
    if m is None:
        return cites
    out = []
    for c in cites:
        sid, suffix = c["passageId"].split("-", 1)
        if c["sourceId"] not in m or sid not in m:
            raise WorkflowError(422, f"{src['label']}: citation {c.get('id', c['passageId'])} refers to a document that is not in the workspace.")
        out.append({**c, "sourceId": m[c["sourceId"]], "passageId": f"{m[sid]}-{suffix}", "originalPassageId": c["passageId"]})
    return out


def _retext(src: dict, text: str) -> str:
    """Document IDs mentioned in a linked analysis's AI-written text, in the workspace numbering."""
    m = src.get("docMap")
    return re.sub(r"\bD\d+\b", lambda x: m.get(x.group(0), x.group(0)), text or "") if m else text


def _imports(srcs: list[dict], present: set[str]) -> tuple[list[dict], dict]:
    """Import tasks (one per source analysis and module) holding the verified records as the AI originally returned them,
    re-labelled F1, F2…, with duplicates collapsed and every origin recorded."""
    by_text: dict[str, str] = {}
    by_cites: dict[frozenset, str] = {}
    origins: dict[str, list[dict]] = {}
    tasks: dict[tuple[str, str], dict] = {}
    stats = {"imported": 0, "duplicates": 0, "removedDocuments": 0, "bySource": {}}
    n = 0

    def task(alias: str, module: str) -> dict:
        return tasks.setdefault((alias, module), {"alias": alias, "module": module, "records": [], "passageIds": set(), "origins": {}})

    for src in srcs:
        a, alias, run = src["analysis"], src["alias"], src["run"]
        ev = {k: v for k, v in zip((a.get("evidence") or {}).keys(), _remap(src, list((a.get("evidence") or {}).values())))}
        local: dict[str, str] = {}
        kept = 0
        for f in _verified(a):
            cites = [ev[e] for e in f.get("evidence", []) if e in ev]
            if any(c["sourceId"] not in present for c in cites):
                stats["removedDocuments"] += 1
                cites = [c for c in cites if c["sourceId"] in present]
            if not cites:
                continue
            key_text = re.sub(r"\W+", " ", (f.get("statement") or "").lower()).strip()
            key_cites = frozenset((c["passageId"], c["quote"]) for c in cites if c.get("relation") == "supports")
            origin = {"alias": alias, "runId": run["id"], "runLabel": src["label"], "projectId": run["project_id"], "findingId": f["id"]}
            dup = by_text.get(key_text) or (by_cites.get(key_cites) if key_cites else None)
            if dup:
                origins[dup].append(origin)
                local[f["id"]] = dup
                stats["duplicates"] += 1
                continue
            n += 1
            lab = f"F{n}"
            by_text[key_text] = lab
            if key_cites:
                by_cites[key_cites] = lab
            origins[lab] = [origin]
            local[f["id"]] = lab
            tags = [f"category={f.get('category') or 'Market'}", f"impact={f.get('impact') or 'Medium'}", f"period={f.get('period') or 'Not stated'}",
                    f"scope={f.get('scope') or ''}", f"metric={f.get('metric') or 'none'}", f"nature={f.get('nature') or 'reported'}",
                    f"definition={f.get('definition') or 'Not stated'}"]
            t = task(alias, _module_of(f))
            t["records"].append({"kind": "finding", "key": lab, "title": _retext(src, f.get("title", "")), "text": _retext(src, f.get("statement", "")),
                                 "detail": _retext(src, f.get("interpretation", "")), "extra": "", "tags": tags, "links": list(f.get("companies") or []),
                                 "cites": [f"{c['passageId']} | {c.get('relation') or 'supports'} | {c['quote']}" for c in cites]})
            t["passageIds"] |= {c["passageId"] for c in cites}
            kept += 1
        for tr in a.get("trends") or []:
            links = [local[x] for x in tr.get("findingIds", []) if x in local]
            cites = [ev[e] for e in tr.get("evidence", []) if e in ev and ev[e]["sourceId"] in present]
            if not links or not cites:
                continue
            t = task(alias, "market")
            t["records"].append({"kind": "trend", "key": f"T{len(t['records']) + 1}", "title": _retext(src, tr.get("title", "")), "text": _retext(src, tr.get("description", "")),
                                 "detail": "", "extra": "", "tags": [f"direction={tr.get('direction', 'Emerging')}", f"horizon={tr.get('horizon', 'Not stated')}"],
                                 "links": links, "cites": [f"{c['passageId']} | supports | {c['quote']}" for c in cites[:2]]})
            t["passageIds"] |= {c["passageId"] for c in cites[:2]}
        for c in a.get("competitors") or []:
            cites = [ev[e] for e in c.get("evidence", []) if e in ev and ev[e]["sourceId"] in present]
            if not cites:
                continue
            t = task(alias, "competitors")
            if any(r["kind"] == "competitor" and r["key"].lower() == c["name"].lower() for x in tasks.values() for r in x["records"]):
                pass  # the same company from an earlier analysis: one record; its profile statements are still added below
            else:
                role = {"Competitor": "competitor", "Supplier": "supplier", "Customer": "customer", "Partner": "partner"}.get(c.get("role", ""), "other")
                t["records"].append({"kind": "competitor", "key": c["name"], "title": c["name"], "text": _retext(src, c.get("summary", "")), "detail": "", "extra": "",
                                     "tags": [f"type={role}", f"segment={c.get('segment') or 'Not stated'}", f"hq={c.get('hq') or 'Not stated'}"],
                                     "links": [], "cites": [f"{cites[0]['passageId']} | supports | {cites[0]['quote']}"]})
                t["passageIds"].add(cites[0]["passageId"])
            for pr in c.get("profile") or []:
                pc = [ev[e] for e in pr.get("evidence", []) if e in ev and ev[e]["sourceId"] in present]
                if pc:
                    t["records"].append({"kind": "profile", "key": c["name"], "title": pr.get("dimension", ""), "text": _retext(src, pr.get("text", "")), "detail": "",
                                         "extra": "", "tags": [], "links": [], "cites": [f"{pc[0]['passageId']} | supports | {pc[0]['quote']}"]})
                    t["passageIds"].add(pc[0]["passageId"])
        stats["bySource"][alias] = kept
        stats["imported"] += kept
    out = []
    for (alias, module), t in tasks.items():
        if not t["records"]:
            continue
        labs = {r["key"] for r in t["records"] if r["kind"] == "finding"}
        out.append({"key": f"import.{alias}.{module}", "module": module, "kind": "import", "alias": alias,
                    "label": f"{alias}: verified {P.BY_KEY[module].label.lower()} (imported, not re-analysed)",
                    "output": {"records": t["records"]}, "passageIds": sorted(t["passageIds"]),
                    "origins": {lab: origins[lab] for lab in labs}})
    # A finding imported in one task may gain further origins from later duplicates: refresh every task's origin map.
    for t in out:
        t["origins"] = {lab: origins[lab] for lab in t["origins"]}
    return out, stats


def _synthesis_info(srcs: list[dict], stats: dict, warnings: list[str]) -> dict:
    sources = []
    for s in srcs:
        r, a = s["run"], s["analysis"]
        b = a.get("benchmark") or {}
        sources.append({"alias": s["alias"], "runId": r["id"], "runLabel": s["label"], "projectId": r["project_id"], "linked": s["docMap"] is not None,
                        "question": r["question"],
                        "completedAt": r.get("completed_at") or r.get("started_at") or "", "focus": _focus_labels(r), "outcome": r.get("outcome"),
                        "limitations": "; ".join((a.get("workflow") or {}).get("incompleteModules") or []),
                        "findings": stats["bySource"].get(s["alias"], 0), "analysisSha256": s["sha"],
                        "recommendations": [d.get("title", "") for d in a.get("recommendationDetails") or []][:6],
                        "benchmark": merge.benchmark_lines({"benchmark": b})[:12] if b.get("groups") else []})
    covered = sorted({MODULE_FOCUS[m] for t in stats.get("modules", []) for m in [t] if m in MODULE_FOCUS}
                     | {k for s in srcs for k in [f.key for f in P.FOCUS_AREAS if f.label in _focus_labels(s["run"])]})
    return {"version": SYNTHESIS_VERSION, "sources": sources, "duplicatesMerged": stats["duplicates"], "importedFindings": stats["imported"],
            "coveredFocus": covered, "warnings": warnings}


def _warnings(srcs: list[dict], stats: dict) -> list[str]:
    w = []
    dates = [datetime.fromisoformat(s["run"]["completed_at"]) for s in srcs if s["run"].get("completed_at")]
    if dates and (max(dates) - min(dates)).days > STALE_DAYS:
        w.append(f"The analyses were completed {(max(dates) - min(dates)).days} days apart: figures may refer to different periods.")
    legacy = [s["alias"] for s in srcs if not _focus_labels(s["run"])]
    if legacy:
        w.append(f"{', '.join(legacy)} predate focus areas: their areas are inferred from their findings.")
    incomplete = [f"{s['alias']} ({s['label']})" for s in srcs if s["run"].get("outcome") == "incomplete"]
    if incomplete:
        w.append(f"{', '.join(incomplete)} did not complete every module: only their verified part is combined.")
    if len({s["run"]["question"].strip().lower() for s in srcs}) > 1:
        w.append("The analyses ask different research questions: the synthesis addresses them together.")
    if stats["removedDocuments"]:
        w.append(f"{stats['removedDocuments']} finding(s) cite documents removed from the project: those citations are excluded.")
    return w


def _build(project_id: str, run_ids: list[str], model: str, question: str | None = None,
           recommendations: int | None = None) -> tuple[dict, list[dict], list[dict], list[str]]:
    """(plan, import tasks, sources, source document IDs). Local only."""
    from app.pipeline import validate

    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise WorkflowError(404, "Project not found.")
        srcs = _sources(conn, project_id, run_ids)
        present = {r["id"] for r in conn.execute("SELECT id FROM sources WHERE project_id=?", (project_id,))}
        for s in srcs:  # a linked analysis needs every document of its map in the workspace
            gone = sorted(set((s["docMap"] or {}).values()) - present)
            if gone:
                raise WorkflowError(422, f"{s['label']}: workspace document(s) {', '.join(gone)} were removed; it cannot be combined here.")
        ids = lambda s: [(s["docMap"] or {}).get(x, x) if s["docMap"] is not None else x for x in db.loads(s["run"]["source_ids"], [])]  # noqa: E731
        source_ids = sorted({x for s in srcs for x in ids(s) if x in present}, key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)
        imports, stats = _imports(srcs, present)
        if not imports:
            raise WorkflowError(422, "The selected analyses hold no verified material that still matches the project's documents.")
        source_ids = sorted(set(source_ids) | {p.split("-")[0] for t in imports for p in t["passageIds"]}, key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)
        docs, geography, groups = O.load_inputs(conn, project_id, source_ids)
    stats["modules"] = sorted({t["module"] for t in imports})
    warnings = _warnings(srcs, stats)
    syn = _synthesis_info(srcs, stats, warnings)
    if recommendations:
        syn["recommendationCount"] = recommendations
    # The analysis as imported (no AI call): re-verifies every quotation and gives exact context sizes for the estimate.
    ts = [{"key": t["key"], "module": t["module"], "kind": "import", "status": "completed", "output": t["output"], "params": {"passageIds": t["passageIds"], "origins": t["origins"]},
           "checks": {}, "completed_order": i, "seq": i} for i, t in enumerate(imports, start=1)]
    covered_modules = sorted({t["module"] for t in imports})
    ind = independent_sources([d.id for d in docs], groups)
    modules = [{"key": "sources", "label": P.BY_KEY["sources"].label, "paid": False, "status": "planned", "reasons": ["Checked locally at no cost."],
                "coverage": {"documents": len(docs), "independentSources": ind["independent"], "sourceGroups": ind["groups"]}, "tasks": []}]
    for m in P.MODULES:
        if m.key in ("sources", "crosssource", "strategy", "executive"):
            continue
        keys = [t["key"] for t in imports if t["module"] == m.key]
        if keys:
            from_ = sorted({t["alias"] for t in imports if t["module"] == m.key})
            modules.append({"key": m.key, "label": m.label, "paid": False, "status": "planned", "tasks": keys, "coverage": None,
                            "reasons": [f"Verified material from {', '.join(from_)} (imported; not re-analysed, no cost)."]})
        elif not m.focus_only or m.key == "product":
            modules.append({"key": m.key, "label": m.label, "paid": False, "status": "not_selected", "tasks": [], "coverage": None,
                            "reasons": ["Not covered by the selected analyses."]})
    res = merge.assemble("", ts, docs, groups, modules, validate)
    a = res["analysis"]
    verified = [f for f in a["findings"] if f["evidenceStatus"] != "insufficient"]
    rejected = len(res["report"].get("rejected") or [])
    if rejected:
        warnings.append(f"{rejected} imported quotation(s) no longer match the current documents and were excluded (re-checked locally).")
    question = (question or "").strip() or _question(srcs)
    task_list = []

    def add(key: str, module: str, kind: str, label: str, xml: str, text: str, dynamic: str):
        k = T.KINDS[kind]
        est = P._task_estimate(model, k, xml, text)
        task_list.append({"key": key, "module": module, "kind": kind, "label": label, "seq": len(imports) + len(task_list) + 1, "params": {},
                          "dynamic": dynamic, **est})
    syn_blocks = O._synthesis_blocks(syn, conclusions=True)
    perspectives = {f.get("module") for f in verified}
    if len(verified) >= 2 and (len(perspectives) >= 2 or len({o["alias"] for f in verified for o in f.get("origins") or []}) >= 2):
        add("themes", "themes", "themes", "Connections across perspectives", merge.themes_context(a) + "\n\n" + syn_blocks,
            T.context_task(question, "Connect the perspectives of the verified findings above."), "Receives every imported verified finding with its origin.")
    sel, ctx = merge.cross_inputs(a, docs)
    if len(verified) >= 2 and sel:
        add("crosssource", "crosssource", "cross", "Agreements, contradictions and gaps across sources", render_documents(sel),
            T.context_task(question, ctx), "Receives the verified findings and the passages they cite.")
    add("strategy", "strategy", "strategy", "Integrated implications, opportunities, threats and recommendations", merge.strategy_context(a) + "\n\n" + syn_blocks,
        T.context_task(question, "Derive implications and recommendations."), "Builds on the verified findings, connections and contradictions.")
    add("executive", "executive", "executive", "Executive synthesis of the combined analyses", merge.executive_context(a) + "\n\n" + O._synthesis_blocks(syn),
        T.context_task(question, "Write the executive synthesis."), "Written last, from the verified results.")
    labels = {"themes": "Cross-perspective connections", "crosssource": P.BY_KEY["crosssource"].label, "strategy": P.BY_KEY["strategy"].label,
              "executive": "Executive synthesis of the combined analyses"}
    for t in task_list:
        modules.append({"key": t["module"], "label": labels[t["module"]], "paid": True, "status": "planned", "tasks": [t["key"]], "coverage": None,
                        "reasons": [t["dynamic"]]})
    covered_focus = sorted({MODULE_FOCUS[m] for m in covered_modules if m in MODULE_FOCUS} | set(syn["coveredFocus"]) | {"strategy"})
    scope = {"selected": [{"key": f.key, "label": f.label, "purpose": f.purpose} for f in P.FOCUS_AREAS if f.key in covered_focus],
             "notSelected": [{"key": f.key, "label": f.label} for f in P.FOCUS_AREAS if f.key not in covered_focus]}
    max_cost = round(sum(t["estMaxCostUsd"] for t in task_list), 6)
    pl = {"version": T.WORKFLOW_VERSION, "question": question, "geography": geography, "modules": modules, "tasks": task_list, "requests": len(task_list),
          "maxCostUsd": max_cost, "repairMaxCostUsd": round(2 * max_cost, 6), "longContext": any(t["longContext"] for t in task_list),
          "documents": len(docs), "independentSources": ind["independent"], "unusedRelevant": [],
          "focus": scope, "synthesis": syn,
          "deliverables": ["One consolidated Intelligence Brief and PDF across the combined perspectives",
                           "Cross-perspective connections, each resting on findings from two or more perspectives or analyses",
                           "Agreements and contradictions across sources (differences of definition, period or geography shown as such)",
                           "Prioritised recommendations linked to the original findings and their source passages",
                           "For every conclusion: the earlier analyses (A1, A2…) and findings it comes from"],
          "importedFindings": len(verified), "rejectedQuotations": rejected}
    return pl, imports, srcs, source_ids


def _question(srcs: list[dict]) -> str:
    qs = list(dict.fromkeys(s["run"]["question"].strip() for s in srcs))
    q = "Grand Synthesis of " + ", ".join(f"{s['alias']} ({s['label']})" for s in srcs) + ": " + (qs[0] if len(qs) == 1 else " | ".join(qs))
    return q[:1000]


def make_plan(project_id: str, run_ids: list[str], model: str, question: str | None = None, recommendations: int | None = None) -> dict:
    """The synthesis plan shown before approval: analyses combined, areas covered and missing, warnings, tasks and maximum
    cost. Local only: nothing is sent to Anthropic."""
    O._guard_mode()
    if model not in config.settings.allowed_models:
        raise WorkflowError(422, f"Model '{model}' is not enabled.")
    pl, _, _, _ = _build(project_id, run_ids, model, question, recommendations)
    s = config.settings
    with db.connect() as conn:
        try:
            left = budget.remaining_usd(conn)
        except budget.BudgetError:
            left = 0.0
    warnings = list(pl["synthesis"]["warnings"])
    if pl["maxCostUsd"] > s.max_cost_per_analysis_usd:
        warnings.append(f"The maximum cost exceeds the per-analysis cap of ${s.max_cost_per_analysis_usd:.2f}. Combine fewer analyses.")
    if pl["maxCostUsd"] > left:
        warnings.append(f"The maximum cost exceeds the remaining budget of ${max(left, 0):.4f}.")
    pl["repairMaxCostUsd"] = round(min(pl["repairMaxCostUsd"], s.max_cost_per_analysis_usd), 6)
    pl.update({"model": model, "modelLabel": config.MODEL_CATALOG[model].label, "perAnalysisCapUsd": s.max_cost_per_analysis_usd,
               "remainingBudgetUsd": round(left, 6), "withinCap": pl["maxCostUsd"] <= s.max_cost_per_analysis_usd,
               "withinBudget": pl["maxCostUsd"] <= left, "warnings": warnings, "retries": 0, "repairAvailable": True,
               "repairNote": ("Optional: if a step's response arrives but falls short of its requirements, send that step once more within this "
                              "approval. Never for timeouts, API errors or uncertain billing; completed steps are never repeated."),
               "runIds": run_ids})
    return pl


def start(project_id: str, run_ids: list[str], model: str, confirmed: float | None, idempotency_key: str | None, user_id: str | None = None,
          repair: bool = False, question: str | None = None, recommendations: int | None = None) -> dict:
    from app.pipeline import _running, _running_lock, get_run, input_fingerprint

    pl = make_plan(project_id, run_ids, model, question, recommendations)
    s = config.settings
    if confirmed is None:
        raise WorkflowError(428, f"Approve the maximum cost of ${pl['maxCostUsd']:.4f} before starting. No request was sent.")
    if confirmed > s.max_cost_per_analysis_usd + 1e-12:
        raise WorkflowError(422, f"The approved amount ${confirmed:.4f} is above the per-analysis cap of ${s.max_cost_per_analysis_usd:.2f}. No request was sent.")
    if not s.ai_configured:
        raise WorkflowError(503, "No Anthropic API key is configured.")
    _, imports, srcs, source_ids = _build(project_id, run_ids, model, question, recommendations)
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    ledger_id = f"sp_{uuid.uuid4().hex[:12]}"
    with db.connect() as conn:
        existing = O._claim_key(conn, idempotency_key, run_id, "start", float(confirmed), ledger_id)
        if existing:
            return {"run": get_run(conn, existing), "duplicate": True}
        with _running_lock:
            busy = conn.execute("SELECT id FROM runs WHERE project_id=? AND status IN ('queued','running')", (project_id,)).fetchone()
            if busy or project_id in _running:
                conn.execute("DELETE FROM workflow_auth WHERE run_id=?", (run_id,))
                raise WorkflowError(409, "An analysis is already running for this project.")
            _running.add(project_id)
    try:
        budget.reserve(run_id, project_id, model, float(confirmed), False, user_id=user_id, ledger_id=ledger_id)
    except budget.BudgetError as e:
        with _running_lock:
            _running.discard(project_id)
        with db.connect() as conn:
            conn.execute("DELETE FROM workflow_auth WHERE run_id=?", (run_id,))
        raise WorkflowError(e.status, e.message) from e
    with db.connect() as conn:
        docs, _, _ = O.load_inputs(conn, project_id, source_ids)
        chosen: dict[str, set] = {d.id: set() for d in docs}
        for t in imports:
            for pid in t["passageIds"]:
                chosen.setdefault(pid.split("-")[0], set()).add(pid)
        cov = retrieval.coverage(docs, chosen, "focused")
        cov.update({"analysisMode": "synthesis", "focus": pl["focus"]})
        question = pl["question"]
        fp = input_fingerprint(conn, project_id, "anthropic", model, question, source_ids, f"synthesis:{SYNTHESIS_VERSION}:{run_id}")
        seq = (conn.execute("SELECT COALESCE(MAX(seq),0) FROM runs WHERE project_id=?", (project_id,)).fetchone()[0]) + 1
        raw = {"format": T.RAW_FORMAT, "version": T.WORKFLOW_VERSION, "plan": {k: v for k, v in pl.items() if k != "tasks"}, "repair": bool(repair)}
        conn.execute(
            """INSERT INTO runs (id, project_id, seq, status, stage, provider, model, effort, prompt_version, question, question_id,
               source_ids, input_fingerprint, started_at, max_cost_usd, estimated_input_tokens, long_context, selection, raw_output, raw_format, outcome)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, project_id, seq, "queued", "Queued", "anthropic", model, s.effort, T.WORKFLOW_VERSION, question, None,
             db.dumps(source_ids), fp, db.now_iso(), float(confirmed), sum(t["estPromptTokens"] for t in pl["tasks"]), 0, db.dumps(cov),
             db.dumps(raw), T.RAW_FORMAT, "incomplete"))
        now = db.now_iso()
        for i, t in enumerate(imports, start=1):  # completed on arrival: nothing is sent for them, nothing is charged
            conn.execute(
                """INSERT INTO run_tasks (run_id, key, module, kind, label, seq, params, status, note, estimated_max_usd, max_output_tokens, output,
                   checks, completed_order, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, t["key"], t["module"], "import", t["label"], i, db.dumps({"passageIds": t["passageIds"], "origins": t["origins"],
                                                                                 "documentIds": sorted({p.split('-')[0] for p in t["passageIds"]}), "dynamic": ""}),
                 "completed", "Imported from an earlier analysis: not re-analysed, not charged.", 0.0, 0, db.dumps(t["output"]), db.dumps({"labels": {}}), i, now))
        for t in pl["tasks"]:
            conn.execute(
                """INSERT INTO run_tasks (run_id, key, module, kind, label, seq, params, status, note, estimated_max_usd, max_output_tokens, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, t["key"], t["module"], t["kind"], t["label"], t["seq"], db.dumps({"dynamic": t["dynamic"]}), "queued", "",
                 t["estMaxCostUsd"], t["maxOutputTokens"], now))
        for x in srcs:
            conn.execute("INSERT INTO synthesis_sources (run_id, source_run_id, alias, analysis_sha256, created_at) VALUES (?,?,?,?,?)",
                         (run_id, x["run"]["id"], x["alias"], x["sha"], now))
        auth_id = conn.execute("SELECT id FROM workflow_auth WHERE run_id=? AND ledger_id=?", (run_id, ledger_id)).fetchone()["id"]
        conn.execute("UPDATE run_tasks SET auth_id=? WHERE run_id=? AND kind!='import'", (auth_id, run_id))
    O._spawn(run_id, auth_id, project_id)
    with db.connect() as conn:
        return {"run": get_run(conn, run_id), "duplicate": False}
