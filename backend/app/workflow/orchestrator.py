"""Runs a workflow plan task by task, with a checkpoint after every task.

Cost safety
- The analyst approves one amount for the workflow (at most the per-analysis cap); it is reserved in the spending ledger
  once, with the overall safeguard checked atomically. A resume is a separate approval, and the run's total (everything
  recorded, reserved or counted at a maximum for it) plus the new approval must stay within the per-analysis cap.
- Before each task Anthropic's free token count gives its exact maximum; it is sent only if what this approval has already
  cost (with uncertain tasks at their maximum) plus that maximum stays within the approval. Otherwise it is "not started
  (budget)" and can be resumed later.
- No retries: SDK retries must be 0 and a failed task is never re-sent automatically. A task whose billing is uncertain
  (timeout, dropped connection, server error, or a restart while it was in flight) is counted at its exact maximum and is
  re-sent only when the analyst explicitly includes it in a resume.
- Optional repair (opt-in, disclosed before approval): a task whose response arrived but fell short of its contract (too few
  records, or no usable record) may be sent once more within the same approval, so the analysis can finish without a
  resume. Never for timeouts, API errors, cut-off responses or uncertain billing; a completed task is never repeated; the
  repair is sent only if it fits within what was approved.

Checkpoints
- A task's state is saved before it is sent ("sending") and after it returns, so a restart never loses a result and never
  resends a request that may have been billed. Each completed task is a checkpoint: a resume re-sends only tasks that
  failed, were skipped, were cut short or never started, and never charges again for a completed task.
- An idempotency key per approval, and an atomic claim on the run, stop repeated or concurrent requests from triggering
  duplicate paid work.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid

from app import budget, config, db, retrieval
from app.llm import anthropic_client
from app.llm.anthropic_client import LLMError, Usage
from app.llm.prompt import PromptDocument, render_documents
from app.workflow import checks as C
from app.workflow import merge, plan as P
from app.workflow import tasks as T

RUNNABLE = ("planned", "failed", "uncertain", "partial", "skipped", "budget")
NOT_BILLED = {"not_configured", "auth", "permission", "model", "bad_request", "too_large", "rate_limit", "count_failed", "budget"}


class WorkflowError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# ── Inputs and planning ───────────────────────────────────────────────────────


def load_inputs(conn, project_id: str, source_ids: list[str]) -> tuple[list[PromptDocument], list[str], dict[str, str | None]]:
    from app.pipeline import PipelineError, load_documents
    from app.insight_checks import independence_group

    try:
        docs = load_documents(conn, project_id, source_ids)
    except PipelineError as e:
        raise WorkflowError(e.status, e.message) from e
    meta = {r["id"]: dict(r) for r in conn.execute("SELECT id, region, publisher, origin FROM sources WHERE project_id=?", (project_id,))}
    groups: dict[str, str | None] = {}
    for d in docs:
        m = meta.get(d.id, {})
        d.scope = (m.get("region") or "").strip() if (m.get("region") or "").strip() not in ("—", "-") else ""
        if (m.get("origin") or "").strip():
            d.publisher = f"{d.publisher}; underlying source: {m['origin'].strip()}"
        groups[d.id] = independence_group(m.get("publisher"), m.get("origin"))
    p = db.row(conn.execute("SELECT scope FROM projects WHERE id=?", (project_id,)).fetchone()) or {}
    geography = [x for x in db.loads(p.get("scope"), []) if not any(ch.isdigit() for ch in x)]
    return docs, geography, groups


def _clean(question: str, source_ids: list[str]) -> tuple[str, list[str]]:
    from app.pipeline import PipelineError, _clean_inputs

    try:
        return _clean_inputs(question, source_ids)
    except PipelineError as e:
        raise WorkflowError(e.status, e.message) from e


def _guard_mode() -> None:
    s = config.settings
    if s.demo_mode or (s.friends_mode and not s.team_workflow):
        raise WorkflowError(403, "The modular workflow is not available in the shared team or demo app.")
    if s.max_retries != 0:
        raise WorkflowError(422, "The workflow never retries a paid request: set MERIDIAN_MAX_RETRIES=0.")


_PLAN_CACHE: dict[str, tuple[float, dict]] = {}
PLAN_CACHE_SECONDS = 900


def _plan_key(conn, project_id: str, question: str, source_ids: list[str], model: str, modules: list[str] | None,
              focus: list[str] | None = None) -> str:
    """Everything the plan depends on: question, model, modules, each document's content hash and metadata, the project's
    geography, and the planner version. Any change produces a new plan."""
    import hashlib, json as _json

    q = ",".join("?" * len(source_ids))
    rows = [tuple(r) for r in conn.execute(f"SELECT id, sha256, publisher, origin, region, status FROM sources WHERE project_id=? AND id IN ({q}) ORDER BY id",
                                           (project_id, *source_ids))]
    scope = conn.execute("SELECT scope FROM projects WHERE id=?", (project_id,)).fetchone()
    blob = _json.dumps([T.WORKFLOW_VERSION, project_id, question, sorted(source_ids), model, sorted(modules) if modules is not None else None,
                        rows, scope[0] if scope else None, sorted(focus) if focus is not None else None])
    return hashlib.sha256(blob.encode()).hexdigest()


def make_plan(project_id: str, question: str, source_ids: list[str], model: str, modules: list[str] | None = None,
              focus: list[str] | None = None) -> dict:
    """The plan shown to the analyst before approval. Local only: nothing is sent to Anthropic. A plan for identical inputs
    is reused for a few minutes, so approving it does not repeat the (free but slow) planning of a large collection."""
    import copy

    _guard_mode()
    question, source_ids = _clean(question, source_ids)
    if focus is not None:
        focus = [f for f in P.FOCUS_KEYS if f in set(focus)]
        if not focus:
            raise WorkflowError(422, "Select at least one focus area.")
    if model not in config.settings.allowed_models:
        raise WorkflowError(422, f"Model '{model}' is not enabled.")
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise WorkflowError(404, "Project not found.")
        key = _plan_key(conn, project_id, question, source_ids, model, modules, focus)
        cached = _PLAN_CACHE.get(key)
        docs = geography = groups = None
        if not cached or time.monotonic() - cached[0] > PLAN_CACHE_SECONDS:
            docs, geography, groups = load_inputs(conn, project_id, source_ids)
        try:
            left = budget.remaining_usd(conn)
        except budget.BudgetError:
            left = 0.0
    if docs is None:
        pl = copy.deepcopy(cached[1])
    else:
        pl = P.plan(docs, question, geography, groups, model, modules, focus)
        if len(_PLAN_CACHE) > 32:
            _PLAN_CACHE.clear()
        _PLAN_CACHE[key] = (time.monotonic(), copy.deepcopy(pl))
    s = config.settings
    warnings = []
    if pl["maxCostUsd"] > s.max_cost_per_analysis_usd:
        warnings.append(f"The maximum cost exceeds the per-analysis cap of ${s.max_cost_per_analysis_usd:.2f}. Remove a module or some documents.")
    pl["repairMaxCostUsd"] = round(min(pl.get("repairMaxCostUsd") or pl["maxCostUsd"], s.max_cost_per_analysis_usd), 6)
    pl["repairAvailable"] = pl["repairMaxCostUsd"] > pl["maxCostUsd"] + 1e-9
    pl["repairNote"] = ("Optional: if a step's response arrives but falls short of its requirements (for example, no recommendations), send that "
                        "step once more within this approval instead of stopping. Never for timeouts, API errors or uncertain billing; "
                        "completed steps are never repeated. Approving the repair raises the maximum to "
                        f"${pl['repairMaxCostUsd']:.4f}; you are charged only for requests actually sent.")
    if pl["maxCostUsd"] > left:
        warnings.append(f"The maximum cost exceeds the remaining overall budget of ${max(left, 0):.4f}.")
    if pl["longContext"]:
        warnings.append("A task is estimated above the long-context price threshold; such a task is never sent.")
    pl.update({"model": model, "modelLabel": config.MODEL_CATALOG[model].label, "perAnalysisCapUsd": s.max_cost_per_analysis_usd,
               "remainingBudgetUsd": round(left, 6), "withinCap": pl["maxCostUsd"] <= s.max_cost_per_analysis_usd,
               "withinBudget": pl["maxCostUsd"] <= left, "warnings": warnings, "sourceIds": source_ids, "retries": 0,
               "method": ("Each task is estimated locally at 2 characters per token (an overestimate) with its full output limit; tasks that "
                          "depend on earlier results use a fixed allowance. Before each request Anthropic's free token count gives the exact "
                          "maximum, and the task is sent only if it fits within what you approved.")})
    return pl


# ── Starting and resuming ─────────────────────────────────────────────────────


def _claim_key(conn, key: str | None, run_id: str, kind: str, approved: float, ledger_id: str) -> str | None:
    """Insert the approval row; returns the existing run ID when this idempotency key was already used."""
    if key:
        row = conn.execute("SELECT run_id FROM workflow_auth WHERE idempotency_key=?", (key,)).fetchone()
        if row:
            return row["run_id"]
    auth_id = f"wa_{uuid.uuid4().hex[:12]}"
    try:
        conn.execute("INSERT INTO workflow_auth (id, run_id, ledger_id, kind, approved_usd, idempotency_key, status, created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (auth_id, run_id, ledger_id, kind, approved, key, "active", db.now_iso()))
    except sqlite3.IntegrityError:
        return conn.execute("SELECT run_id FROM workflow_auth WHERE idempotency_key=?", (key,)).fetchone()["run_id"]
    return None


def start(project_id: str, question: str, question_id: str | None, source_ids: list[str], model: str, modules: list[str] | None,
          confirmed: float | None, idempotency_key: str | None, user_id: str | None = None, focus: list[str] | None = None,
          repair: bool = False) -> dict:
    from app.pipeline import _running, _running_lock, get_run, input_fingerprint

    pl = make_plan(project_id, question, source_ids, model, modules, focus)
    s = config.settings
    if confirmed is None:
        raise WorkflowError(428, f"Approve the maximum cost of ${pl['maxCostUsd']:.4f} before starting. No request was sent.")
    if confirmed > s.max_cost_per_analysis_usd + 1e-12:
        raise WorkflowError(422, f"The approved amount ${confirmed:.4f} is above the per-analysis cap of ${s.max_cost_per_analysis_usd:.2f}. No request was sent.")
    if not any(t for t in pl["tasks"]):
        raise WorkflowError(422, "No module has enough evidence to analyse. No request was sent.")
    if not s.ai_configured:
        raise WorkflowError(503, "No Anthropic API key is configured.")
    question, source_ids = pl["question"], pl["sourceIds"]
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    ledger_id = f"sp_{uuid.uuid4().hex[:12]}"
    with db.connect() as conn:
        existing = _claim_key(conn, idempotency_key, run_id, "start", float(confirmed), ledger_id)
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
        docs, _, _ = load_inputs(conn, project_id, source_ids)
        chosen = {d.id: set() for d in docs}
        for t in pl["tasks"]:
            for pid in t["params"].get("passageIds") or []:
                chosen.setdefault(pid.split("-")[0], set()).add(pid)
        cov = retrieval.coverage(docs, chosen, "focused")
        cov.update({"analysisMode": "workflow"})
        fp = input_fingerprint(conn, project_id, "anthropic", model, question, source_ids, f"workflow:{T.WORKFLOW_VERSION}:{run_id}")
        seq = (conn.execute("SELECT COALESCE(MAX(seq),0) FROM runs WHERE project_id=?", (project_id,)).fetchone()[0]) + 1
        raw = {"format": T.RAW_FORMAT, "version": T.WORKFLOW_VERSION, "plan": {k: v for k, v in pl.items() if k != "tasks"}, "repair": bool(repair)}
        cov["focus"] = pl.get("focus")
        conn.execute(
            """INSERT INTO runs (id, project_id, seq, status, stage, provider, model, effort, prompt_version, question, question_id,
               source_ids, input_fingerprint, started_at, max_cost_usd, estimated_input_tokens, long_context, selection, raw_output, raw_format, outcome)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, project_id, seq, "queued", "Queued", "anthropic", model, s.effort, T.WORKFLOW_VERSION, question, question_id,
             db.dumps(source_ids), fp, db.now_iso(), float(confirmed), sum(t["estPromptTokens"] for t in pl["tasks"]), 0, db.dumps(cov),
             db.dumps(raw), T.RAW_FORMAT, "incomplete"),
        )
        now = db.now_iso()
        for t in pl["tasks"]:
            conn.execute(
                """INSERT INTO run_tasks (run_id, key, module, kind, label, seq, params, status, note, estimated_max_usd, max_output_tokens, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, t["key"], t["module"], t["kind"], t["label"], t["seq"], db.dumps({**t["params"], "dynamic": t["dynamic"]}), "queued",
                 "", t["estMaxCostUsd"], t["maxOutputTokens"], now))
        auth_id = conn.execute("SELECT id FROM workflow_auth WHERE run_id=? AND ledger_id=?", (run_id, ledger_id)).fetchone()["id"]
        conn.execute("UPDATE run_tasks SET auth_id=? WHERE run_id=?", (auth_id, run_id))
    _spawn(run_id, auth_id, project_id)
    with db.connect() as conn:
        return {"run": get_run(conn, run_id), "duplicate": False}


def run_spent(conn, run_id: str) -> float:
    """Everything committed against this run: recorded amounts, open reservations and unverified maxima."""
    r = conn.execute(
        """SELECT COALESCE(SUM(CASE WHEN status='recorded' THEN amount_usd WHEN status IN ('reserved','unverified') THEN reserved_usd ELSE 0 END), 0)
           FROM spend_ledger WHERE run_id=?""", (run_id,)).fetchone()
    return float(r[0] or 0)


def _tasks(conn, run_id: str) -> list[dict]:
    out = []
    for r in conn.execute("SELECT * FROM run_tasks WHERE run_id=? ORDER BY seq", (run_id,)):
        t = dict(r)
        t["params"] = db.loads(t["params"], {})
        t["output"] = db.loads(t["output"], None)
        t["checks"] = db.loads(t["checks"], {})
        t["history"] = db.loads(t["history"], [])
        out.append(t)
    return out


def resume_plan(run_id: str, include_uncertain: bool = False, refresh: bool = True) -> dict:
    """Which tasks a resume would send, their maxima, and the spending room left under the per-analysis cap. Free."""
    _guard_mode()
    with db.connect() as conn:
        run = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
        if not run or run.get("raw_format") != T.RAW_FORMAT:
            raise WorkflowError(404, "Workflow run not found.")
        ts = _tasks(conn, run_id)
        spent = run_spent(conn, run_id)
        try:
            left = budget.remaining_usd(conn)
        except budget.BudgetError:
            left = 0.0
    picked = _resume_selection(ts, include_uncertain, refresh)
    model = run["model"]
    rows = []
    for t in ts:
        if t["key"] not in picked:
            continue
        kind = T.KINDS[t["kind"]]
        prompt = t["prompt_tokens"] or 0
        current = budget.max_cost_usd(model, prompt, kind.max_tokens)["maxCostUsd"] if prompt else 0.0
        if not prompt:  # never counted: the planning estimate, re-priced at the current output limit
            ratio = kind.max_tokens / max(t["max_output_tokens"] or kind.max_tokens, 1)
            current = (t["estimated_max_usd"] or 0) * max(ratio, 1.0)
        rows.append({"key": t["key"], "label": t["label"], "module": t["module"], "status": t["status"], "reason": picked[t["key"]],
                     "maxCostUsd": round(max(current, t["max_cost_usd"] or 0, t["estimated_max_usd"] or 0) * 1.1, 6)})
    cap = config.settings.max_cost_per_analysis_usd
    total = round(sum(r["maxCostUsd"] for r in rows), 6)
    room = round(max(cap - spent, 0.0), 6)
    uncertain = [t["key"] for t in ts if t["status"] == "uncertain"]
    waiting = [{"key": t["key"], "label": t["label"], "reason": "waits for a task whose billing is uncertain; include those tasks to continue"}
               for t in ts if t["status"] in RUNNABLE and t["status"] != "uncertain" and t["key"] not in picked]
    return {"runId": run_id, "model": model, "tasks": rows, "requests": len(rows), "maxCostUsd": total, "runSpentUsd": round(spent, 6),
            "perAnalysisCapUsd": cap, "capRoomUsd": room, "remainingBudgetUsd": round(left, 6), "withinCap": total <= room + 1e-12,
            "uncertainTasks": uncertain, "uncertainLabels": [t["label"] for t in ts if t["status"] == "uncertain"], "waiting": waiting,
            "includeUncertain": include_uncertain, "refresh": refresh,
            "note": ("Completed tasks are not sent again. Tasks marked uncertain may already have been billed; they are re-sent only if you "
                     "include them." if uncertain else "Completed tasks are not sent again.")}


def _resume_selection(ts: list[dict], include_uncertain: bool, refresh: bool) -> dict[str, str]:
    picked: dict[str, str] = {}
    for t in ts:
        if t["status"] == "uncertain" and not include_uncertain:
            continue
        if t["status"] in RUNNABLE:
            if t["kind"] == "facts" and (t["params"].get("batch") or 1) > T.MAX_FACT_BATCHES:
                continue  # beyond the companies the current roster contract can return: never needed
            probs = (t.get("checks") or {}).get("problems", [])
            partial = ("returned no usable records" if any("could be used" in p for p in probs) else
                       "returned fewer records than its contract requires" if any("minimum of" in p for p in probs) else "completed with a cut-off response")
            picked[t["key"]] = {"failed": "failed", "uncertain": "billing uncertain (included by you)", "partial": partial,
                                "skipped": "waited for a task that did not complete", "budget": "did not fit within the earlier approval",
                                "planned": "not started"}[t["status"]]
    # A benchmark task judged "insufficient" before it was ever sent is offered again when the tasks it depends on are resumed.
    if any(x["kind"] in ("roster", "facts") and x["key"] in picked for x in ts):
        for t in ts:
            if t["kind"] in ("facts", "profiles", "insights") and t["status"] == "insufficient" and t["attempts"] == 0 and t["key"] not in picked:
                picked[t["key"]] = "judged before its inputs were complete"
    # A dependent task is offered only if what it needs will exist: otherwise it would be "resumed" only to wait again.
    # (Its requirements are checked again before anything is sent, so this never sends work; it keeps approvals honest.)
    kinds = {t["key"]: t["kind"] for t in ts}
    avail = lambda pred: any(pred(t) and (t["status"] in merge.DONE or t["key"] in picked) for t in ts)  # noqa: E731
    changed = True
    while changed:  # removing one task can strand the tasks that depend on it
        evidence = avail(lambda t: t["kind"] in ("topic", "import"))
        roster = avail(lambda t: t["kind"] == "roster")
        facts = avail(lambda t: t["kind"] == "facts")
        stranded = [k for k in picked if (kinds[k] in ("cross", "strategy", "executive") and not evidence)
                    or (kinds[k] in ("facts", "profiles") and not roster) or (kinds[k] == "insights" and not facts)]
        for k in stranded:
            del picked[k]
        changed = bool(stranded)
    if refresh and picked:
        # Synthesis that already completed is refreshed when its inputs will change (you can opt out).
        order = ["competitors.insights", "crosssource", "strategy", "executive"]
        for k in order:
            t = next((x for x in ts if x["key"] == k), None)
            if t and t["status"] in merge.DONE and k not in picked and any(p != k for p in picked):
                upstream = [p for p in picked if (p.startswith("competitors.") if k == "competitors.insights"
                                                  else kinds[p] == "topic" if k == "crosssource" else True)]
                if upstream:
                    picked[k] = "refresh: its inputs change when the tasks above complete"
    return picked


def resume(run_id: str, confirmed: float | None, include_uncertain: bool, refresh: bool, idempotency_key: str | None, user_id: str | None = None) -> dict:
    from app.pipeline import _running, _running_lock, get_run

    if idempotency_key:  # a repeated request for an approval already given: report it, never start more work
        with db.connect() as conn:
            row = conn.execute("SELECT run_id FROM workflow_auth WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if row:
                return {"run": get_run(conn, row["run_id"]), "duplicate": True}
    rp = resume_plan(run_id, include_uncertain, refresh)
    if not rp["tasks"]:
        raise WorkflowError(409, "Nothing to resume: every task has completed (or is uncertain and not included).")
    if confirmed is None:
        raise WorkflowError(428, f"Approve the maximum cost of ${rp['maxCostUsd']:.4f} before resuming. No request was sent.")
    if confirmed > rp["capRoomUsd"] + 1e-12:
        raise WorkflowError(422, f"This run has already committed ${rp['runSpentUsd']:.4f}; approving ${confirmed:.4f} more would exceed the "
                                 f"${rp['perAnalysisCapUsd']:.2f} per-analysis cap. No request was sent.")
    ledger_id = f"sp_{uuid.uuid4().hex[:12]}"
    with db.connect() as conn:
        run = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
        existing = _claim_key(conn, idempotency_key, run_id, "resume", float(confirmed), ledger_id)
        if existing:
            return {"run": get_run(conn, existing), "duplicate": True}
        project_id = run["project_id"]
        with _running_lock:
            claimed = conn.execute("UPDATE runs SET status='running', stage='Resuming' WHERE id=? AND status IN ('completed','failed')", (run_id,)).rowcount
            if not claimed or project_id in _running or conn.execute(
                    "SELECT 1 FROM runs WHERE project_id=? AND id!=? AND status IN ('queued','running')", (project_id, run_id)).fetchone():
                conn.execute("DELETE FROM workflow_auth WHERE ledger_id=?", (ledger_id,))
                if claimed:
                    conn.execute("UPDATE runs SET status=? WHERE id=?", (run["status"], run_id))
                raise WorkflowError(409, "This analysis, or another in the project, is already running. No request was sent.")
            _running.add(project_id)
        auth_id = conn.execute("SELECT id FROM workflow_auth WHERE ledger_id=?", (ledger_id,)).fetchone()["id"]
    try:
        budget.reserve(run_id, project_id, run["model"], float(confirmed), False, user_id=user_id, ledger_id=ledger_id, allowance=False)
    except budget.BudgetError as e:
        with db.connect() as conn:
            conn.execute("DELETE FROM workflow_auth WHERE id=?", (auth_id,))
            conn.execute("UPDATE runs SET status=?, stage=? WHERE id=?", (run["status"], run["stage"], run_id))
        with _running_lock:
            _running.discard(project_id)
        raise WorkflowError(e.status, e.message) from e
    picked = {t["key"]: t["reason"] for t in rp["tasks"]}
    with db.connect() as conn:
        for k, reason in picked.items():
            conn.execute("UPDATE run_tasks SET status=CASE WHEN status IN ('completed','partial') AND ?=1 THEN status ELSE 'queued' END, "
                         "auth_id=?, note=?, updated_at=? WHERE run_id=? AND key=?",
                         (int(reason.startswith("refresh")), auth_id, "queued for resume" if not reason.startswith("refresh") else "queued to refresh",
                          db.now_iso(), run_id, k))
        conn.execute("UPDATE runs SET max_cost_usd=COALESCE(max_cost_usd,0)+? WHERE id=?", (float(confirmed), run_id))
    _spawn(run_id, auth_id, project_id, refresh_keys=[k for k, r in picked.items() if r.startswith("refresh")])
    with db.connect() as conn:
        return {"run": get_run(conn, run_id), "duplicate": False}


def _spawn(run_id: str, auth_id: str, project_id: str, refresh_keys: list[str] | None = None) -> None:
    threading.Thread(target=execute, args=(run_id, auth_id, refresh_keys or []), daemon=True).start()


# ── Execution ─────────────────────────────────────────────────────────────────


def _call(xml: str, task: str, model: str, kind: T.Kind) -> tuple[str, Usage, bool]:
    """One paid request. Returns (text, usage, cut_off). Raises LLMError for anything else (no retry)."""
    params = anthropic_client.request_params(xml, task, model, kind.system, kind.schema)
    try:
        msg, usage, _ = anthropic_client._send(params, model, kind.max_tokens)
    except LLMError as e:
        if e.kind == "truncated" and e.usage is not None:
            return getattr(e, "partial_text", ""), e.usage, True
        raise
    text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
    return text, usage, False


def _count(xml: str, task: str, model: str, kind: T.Kind) -> int:
    return anthropic_client.count_prompt_tokens(xml, task, model, kind.system, kind.schema)


def _save(run_id: str, key: str, **fields) -> None:
    sets = ", ".join(f"{k}=?" for k in fields) + ", updated_at=?"
    vals = [db.dumps(v) if k in ("params", "output", "checks", "history") else v for k, v in fields.items()]
    with db.connect() as conn:
        conn.execute(f"UPDATE run_tasks SET {sets} WHERE run_id=? AND key=?", (*vals, db.now_iso(), run_id, key))


def _state(run: dict) -> tuple[list[dict], dict, list[PromptDocument], dict]:
    with db.connect() as conn:
        ts = _tasks(conn, run["id"])
        docs, geography, groups = load_inputs(conn, run["project_id"], db.loads(run["source_ids"], []))
    from app.pipeline import validate

    plan = db.loads(run["raw_output"], {}).get("plan", {})
    res = merge.assemble(run["question"], ts, docs, groups, plan.get("modules", []), validate)
    n = (plan.get("synthesis") or {}).get("recommendationCount")
    if n:  # a Grand Synthesis asked for exactly n prioritised recommendations: the first n, in the model's priority order
        a = res["analysis"]
        if len(a["recommendationDetails"]) > n:
            a["recommendationDetails"] = a["recommendationDetails"][:n]
            a["recommendations"] = a["recommendations"][:n]
        elif any(t["kind"] == "strategy" and t["status"] in merge.DONE for t in ts) and len(a["recommendationDetails"]) < n:
            a.setdefault("evidenceGaps", []).append({"module": "strategy", "text": f"{len(a['recommendationDetails'])} of the {n} requested recommendations could be linked to verified findings."})
    return ts, res, docs, {"geography": geography, "groups": groups, "scope": plan.get("focus"), "synthesis": plan.get("synthesis")}


def _readiness(t: dict, ts: list[dict], a: dict) -> tuple[bool, str, str]:
    """(ready, status if not ready, note). Required inputs must exist; optional ones are used when available."""
    by = {x["key"]: x for x in ts}
    done = lambda k: by.get(k, {}).get("status") in merge.DONE  # noqa: E731
    blocked = lambda keys: any(by[k]["status"] in ("failed", "uncertain", "skipped", "budget", "planned", "queued") for k in keys if k in by)  # noqa: E731
    verified = [f for f in a["findings"] if f["evidenceStatus"] != "insufficient"]
    topic_keys = [x["key"] for x in ts if x["kind"] in ("topic", "import")]
    if t["kind"] == "facts":
        if (t["params"].get("batch") or 1) > T.MAX_FACT_BATCHES:
            return False, "not_applicable", "Not needed: the company list holds at most six companies (two batches)."
        roster = by.get("competitors.roster")
        if not roster or not done("competitors.roster"):
            return False, "skipped", "Waits for company identification, which did not complete."
        if roster["status"] == "partial":
            return False, "skipped", "Waits for company identification, whose response was incomplete; resume it to continue."
        need = (t["params"]["batch"] - 1) * T.COMPANIES_PER_FACT_BATCH + 1
        n = len(a["competitors"])
        if n < need:
            return False, "not_applicable", f"{n} verified compan{'y' if n == 1 else 'ies'} identified; this batch is not needed."
        if not (a.get("benchmark") or {}).get("metrics"):
            return False, "insufficient", "No comparison metric was identified."
    elif t["kind"] == "profiles":
        roster = by.get("competitors.roster")
        if not roster or not done("competitors.roster"):
            return False, "skipped", "Waits for company identification, which did not complete."
        if roster["status"] == "partial":
            return False, "skipped", "Waits for company identification, whose response was incomplete; resume it to continue."
        if not [c for c in a["competitors"] if c.get("role") != "Supplier"]:
            return False, "insufficient", "No competitor was identified."
    elif t["kind"] == "insights":
        facts = [x for x in ts if x["kind"] == "facts"]
        if any(x["status"] == "skipped" for x in facts) and not any(x["status"] in merge.DONE for x in facts):
            return False, "skipped", "Waits for benchmark facts, which did not complete."
        if not any(x["status"] in merge.DONE for x in facts):
            if blocked([x["key"] for x in facts]) or blocked(["competitors.roster"]):
                return False, "skipped", "Waits for benchmark facts, which did not complete."
            return False, "insufficient", "No benchmark facts were available."
        if not (a.get("benchmark") or {}).get("groups"):
            return False, "insufficient", "No like-for-like comparison could be verified (different metrics, periods or geographies)."
    elif t["kind"] == "cross":
        docs = {e["sourceId"] for f in verified for e in (a["evidence"][x] for x in f["evidence"] if x in a["evidence"])}
        if len(verified) < 2 or len(docs) < 2:
            if blocked(topic_keys):
                return False, "skipped", "Waits for findings from tasks that did not complete."
            return False, "insufficient", "Fewer than two verified findings from different documents."
    elif t["kind"] == "strategy":
        modules = {f.get("module") for f in verified}
        # Evidence from at least two modules when two or more were planned; a focused analysis with one evidence area (or the
        # strategic evidence scan) builds on that area alone. Verified competitor profiles count as material.
        need_modules = min(2, len({x["module"] for x in ts if x["kind"] in ("topic", "import") and x["module"] != "competitors"}))
        material = len(verified) + _competitor_material(a)
        if material < 3 or len(modules) < need_modules:
            if blocked(topic_keys) or blocked([x["key"] for x in ts if x["module"] == "competitors"]):
                return False, "skipped", "Waits for findings from tasks that did not complete."
            return False, "insufficient", ("Needs at least 3 verified findings from at least 2 modules." if need_modules >= 2
                                           else "Needs at least 3 verified findings or competitor statements.")
    elif t["kind"] == "themes":
        origins = {o["alias"] for f in verified for o in f.get("origins") or []}
        if len(verified) < 2 or (len({f.get("module") for f in verified}) < 2 and len(origins) < 2):
            return False, "insufficient", "Needs at least two verified findings from different perspectives or analyses."
    elif t["kind"] == "executive":
        if not verified and not _competitor_material(a):
            if blocked(topic_keys) or blocked([x["key"] for x in ts if x["module"] == "competitors"]):
                return False, "skipped", "Waits for findings from tasks that did not complete."
            return False, "insufficient", "No verified finding to summarise."
    return True, "", ""


def _inputs(t: dict, run: dict, a: dict, docs: list[PromptDocument], extra: dict) -> tuple[str, str, dict]:
    """(documents block, task text, params to record) for a task, built from the saved plan or from verified results. A
    focused analysis gives every task its scope (selected areas, and those not assessed)."""
    xml, text, params = _inputs_unscoped(t, run, a, docs, extra)
    return xml, T.with_scope(text, extra.get("scope")), params


def _competitor_material(a: dict) -> int:
    """Verified competitor statements (profiles and like-for-like benchmark cells) a synthesis task can build on."""
    return sum(len(c.get("profile") or []) for c in a.get("competitors", [])) + sum(len(g["cells"]) for g in (a.get("benchmark") or {}).get("groups", []))


def _inputs_unscoped(t: dict, run: dict, a: dict, docs: list[PromptDocument], extra: dict) -> tuple[str, str, dict]:
    q = run["question"]
    kind = t["kind"]
    if kind in ("topic", "roster"):
        sel = retrieval.restrict(docs, t["params"].get("passageIds")) if t["params"].get("passageIds") else []
        _keep_scope(sel, docs)
        if kind == "topic":
            pr = t["params"]
            text = T.topic_task(q, pr["focus"], pr["category"], T.KINDS["topic"].max_records, pr["trends"], tuple(pr["batch"]), [d.id for d in sel])
        else:
            text = T.roster_task(q, [d.id for d in sel])
        return render_documents(sel), text, t["params"]
    if kind == "facts":
        b = t["params"]["batch"]
        names = [c["name"] for c in a["competitors"]][(b - 1) * T.COMPANIES_PER_FACT_BATCH: b * T.COMPANIES_PER_FACT_BATCH]
        metrics = a["benchmark"]["metrics"]
        sel = merge.fact_docs(docs, q, names, metrics, extra["geography"], T.KINDS["facts"].passage_tokens)
        _keep_scope(sel, docs)
        text = T.facts_task(q, names, [f"{m['name']} | {m['unit']} | {m['direction']}" for m in metrics], [d.id for d in sel])
        return render_documents(sel), text, {**t["params"], "companies": names, "passageIds": sorted(p.id for d in sel for p in d.passages),
                                              "documentIds": [d.id for d in sel]}
    if kind == "profiles":
        names = [c["name"] for c in a["competitors"] if c.get("role") != "Supplier"][:6]
        sel = merge.fact_docs(docs, q, names, [], extra["geography"], T.KINDS["profiles"].passage_tokens, vocab=merge.PROFILE_VOCAB)
        _keep_scope(sel, docs)
        text = T.profiles_task(q, names, [d.id for d in sel])
        return render_documents(sel), text, {**t["params"], "companies": names, "passageIds": sorted(p.id for d in sel for p in d.passages),
                                              "documentIds": [d.id for d in sel]}
    syn = extra.get("synthesis")
    if kind == "themes":
        return (merge.themes_context(a) + "\n\n" + _synthesis_blocks(syn, conclusions=True),
                T.context_task(q, "Connect the perspectives of the verified findings above."), {**t["params"], "findingIds": a["priorityFindings"]})
    if kind == "cross":
        sel, ctx = merge.cross_inputs(a, docs)
        _keep_scope(sel, docs)
        text = T.context_task(q, ctx + "\n\nCompare the sources behind these findings. Cite the passages in the documents above."
                              + (" The findings come from several earlier analyses: a difference of definition, period or geography between "
                                 "them is not a contradiction; classify it as such." if syn else ""))
        return render_documents(sel), text, {**t["params"], "passageIds": sorted(p.id for d in sel for p in d.passages),
                                              "findingIds": a["priorityFindings"][:16]}
    if kind == "insights":
        return merge.insights_context(a), T.context_task(q, "Write landscape insights from the verified benchmark above."), t["params"]
    if kind == "strategy":
        if syn:
            return (merge.strategy_context(a) + "\n\n" + _synthesis_blocks(syn, conclusions=True),
                    T.context_task(q, "Derive implications and recommendations from the verified material above. It combines several earlier "
                                      "analyses: prefer recommendations that connect perspectives (link findings from each perspective they rest "
                                      "on), and say where evidence is shared between analyses rather than independent."
                                      + (f" Return exactly {syn['recommendationCount']} recommendations, ranked by priority: R1 is the most important."
                                         if syn.get("recommendationCount") else "")),
                    {**t["params"], "findingIds": a["priorityFindings"]})
        return merge.strategy_context(a), T.context_task(q, "Derive implications and recommendations from the verified material above."), \
            {**t["params"], "findingIds": a["priorityFindings"]}
    if syn:
        return (merge.executive_context(a) + "\n\n" + _synthesis_blocks(syn),
                T.context_task(q, "Write the executive synthesis of the combined analyses above: the most important findings across "
                                  "perspectives, how they connect, contradictions and evidence gaps, and the recommended response."),
                {**t["params"], "findingIds": a["priorityFindings"]})
    return merge.executive_context(a), T.context_task(q, "Write the executive synthesis from the verified material above."), \
        {**t["params"], "findingIds": a["priorityFindings"]}


def _synthesis_blocks(syn: dict | None, conclusions: bool = False) -> str:
    """The earlier analyses a Grand Synthesis combines (dates, focus, limitations) and, for interpretation tasks, their
    conclusions and verified benchmarks, labelled as earlier AI interpretation, never as evidence."""
    if not syn:
        return ""
    lines = [f"- {x['alias']} = {x['runLabel']} (completed {x['completedAt'][:10]}; focus: {', '.join(x['focus']) or 'full analysis'}; "
             f"question: {x['question']}" + (f"; limitations: {x['limitations']}" if x.get("limitations") else "") + ")" for x in syn["sources"]]
    out = merge._block("source_analyses", lines)
    if conclusions:
        concl = [f"- {x['alias']}: {r}" for x in syn["sources"] for r in x.get("recommendations", [])]
        bench = [f"- {x['alias']}: {b}" for x in syn["sources"] for b in x.get("benchmark", [])]
        out += "\n\n" + merge._block("earlier_conclusions_ai_interpretation_not_evidence", concl or ["None."])
        if bench:
            out += "\n\n" + merge._block("earlier_verified_benchmarks", bench)
    return out


def _substance(kind: T.Kind, xml: str, text: str) -> str:
    """Fingerprint of what a task's answer depends on: its instructions, documents and verified material, but not the module
    status lines (a status change alone does not justify a paid refresh)."""
    body = re.sub(r"<module_status>.*?</module_status>", "", xml + "\n" + text, flags=re.S)
    return hashlib.sha256((kind.system + json.dumps(kind.schema) + body).encode()).hexdigest()[:16]


def _keep_scope(sel: list[PromptDocument], docs: list[PromptDocument]) -> None:
    by = {d.id: d for d in docs}
    for d in sel:
        d.scope, d.publisher = by[d.id].scope, by[d.id].publisher


def _next_label(ts: list[dict]) -> int:
    n = 0
    for t in ts:
        for lab in list((t.get("checks") or {}).get("labels", {}).values()) + [x for h in t.get("history", []) for x in (h.get("labels") or {}).values()]:
            n = max(n, merge._num(lab))
    return n


def execute(run_id: str, auth_id: str, refresh_keys: list[str]) -> None:
    t0 = time.monotonic()
    with db.connect() as conn:
        run = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
        auth = db.row(conn.execute("SELECT * FROM workflow_auth WHERE id=?", (auth_id,)).fetchone())
    model, approved = run["model"], float(auth["approved_usd"])
    repair = bool(db.loads(run["raw_output"], {}).get("repair"))
    repaired: set[str] = set()
    spent = 0.0
    try:
        with db.connect() as conn:
            conn.execute("UPDATE runs SET status='running' WHERE id=?", (run_id,))
        ts, res, docs, extra = _state(run)
        # The verified material as it stood before this resume: a synthesis refresh is sent only if what it summarises changed.
        material_before = {k: merge.material_signature(res["analysis"], k) for k in ("strategy", "executive", "insights", "cross")}
        # Synthesis already out of date when this approval began can never be "confirmed current" by an unchanged comparison.
        stale_before = {m["key"] for m in res["analysis"]["workflow"]["modules"] if any("Out of date" in n for n in m.get("notes", []))}
        queue = [t["key"] for t in ts if t["status"] == "queued" or t["key"] in refresh_keys]
        total = len(queue)
        for n, key in enumerate(queue, start=1):
            ts, res, docs, extra = _state(run)
            t = next(x for x in ts if x["key"] == key)
            a = res["analysis"]
            if key in refresh_keys and t["status"] in merge.DONE and t["module"] not in stale_before \
                    and merge.material_signature(a, t["kind"]) == material_before.get(t["kind"]) and not (t.get("checks") or {}).get("substanceHash"):
                latest = max([x.get("completed_order") or 0 for x in ts] + [0])
                _save(run_id, key, note="Not refreshed: the verified material it summarises is unchanged.",
                      checks={**(t.get("checks") or {}), "confirmedOrder": latest})
                continue
            if key in refresh_keys:
                # Completed synthesis is refreshed only after every task resumed in this approval completed.
                unfinished = [x["label"] for x in ts if x["key"] in queue and x["key"] not in refresh_keys
                              and x["status"] not in merge.DONE + ("not_applicable", "insufficient")]
                if unfinished or any(x["key"] in queue and x["status"] == "partial" and x["key"] not in refresh_keys for x in ts):
                    _save(run_id, key, note=f"Not refreshed: {', '.join(unfinished) or 'a resumed task'} did not complete; the earlier result is kept.")
                    continue
            ok, st, note = _readiness(t, ts, a)
            if not ok:
                if key in refresh_keys:
                    _save(run_id, key, note=f"Not refreshed: {note}")
                else:
                    _save(run_id, key, status=st, note=note)
                continue
            kind = T.KINDS[t["kind"]]
            _stage(run_id, (f"Repairing {t['label']} (one further request, within your approval)" if key in repaired
                            else f"Step {min(n, total)} of {total}: {t['label']}"))
            xml, text, params = _inputs(t, run, a, docs, extra)
            substance = _substance(kind, xml, text)
            unchanged = t["module"] not in stale_before and ((substance == (t.get("checks") or {}).get("substanceHash"))
                                                              if (t.get("checks") or {}).get("substanceHash")
                                                              else merge.material_signature(a, t["kind"]) == material_before.get(t["kind"]))
            if key in refresh_keys and t["status"] in merge.DONE and unchanged:
                    # Still current: record that it was confirmed against the latest results (so it is not reported as out of date).
                    latest = max([x.get("completed_order") or 0 for x in ts] + [0])
                    _save(run_id, key, note="Not refreshed: its inputs are unchanged since it last completed.",
                          checks={**(t.get("checks") or {}), "confirmedOrder": latest})
                    continue
            if t["kind"] in ("topic", "roster", "facts", "profiles", "cross") and "<passage " not in xml:
                _save(run_id, key, status="insufficient", params=params, note="No passage of the selected documents matches this task; nothing was sent.")
                continue
            input_hash = hashlib.sha256((kind.system + json.dumps(kind.schema) + xml + text).encode()).hexdigest()[:16]
            entry = {"auth": auth_id, "at": db.now_iso(), "inputHash": input_hash}
            prev = {k: t[k] for k in ("status", "output", "checks", "completed_order", "note")}
            # A refresh, or the repair of a partial result: if it fails, the earlier (partial) result is kept.
            refreshing = (key in refresh_keys or key in repaired) and t["status"] in merge.DONE
            try:
                counted = _count(xml, text, model, kind)
            except LLMError as e:
                _finish_unsent(run_id, t, entry, "count_failed", f"Token count failed: {e.message}", prev, refreshing)
                continue
            exact = budget.max_cost_usd(model, counted, kind.max_tokens)
            entry.update({"promptTokens": counted, "maxCostUsd": exact["maxCostUsd"]})
            if exact["longContext"]:
                _finish_unsent(run_id, t, entry, "too_large", f"{counted:,} prompt tokens is above the long-context threshold; not sent.", prev, refreshing)
                continue
            if spent + exact["maxCostUsd"] > approved + 1e-12:
                msg = (f"Its exact maximum (${exact['maxCostUsd']:.6f}) on top of ${spent:.6f} already committed would exceed the "
                       f"${approved:.6f} approved. Not sent.")
                if refreshing:
                    _save(run_id, key, note=f"Not refreshed: {msg}", history=t["history"] + [{**entry, "status": "budget"}])
                else:
                    _save(run_id, key, status="budget", note=msg, params=params, history=t["history"] + [{**entry, "status": "budget"}])
                continue
            # Checkpoint before sending: a restart from here on counts this task at its maximum and never resends it.
            _save(run_id, key, status="sending", params=params, prompt_tokens=counted, max_cost_usd=exact["maxCostUsd"], input_hash=input_hash,
                  attempts=t["attempts"] + 1, auth_id=auth_id, note="")
            try:
                out_text, usage, cut = _call(xml, text, model, kind)
            except LLMError as e:
                u = e.usage or Usage()
                if u.reported:
                    cost, at_max = u.cost_usd(model), False
                elif e.kind in NOT_BILLED:
                    cost, at_max = 0.0, False
                else:
                    cost, at_max = exact["maxCostUsd"], True
                spent += cost
                status = "uncertain" if at_max else "failed"
                note = (f"{e.message} Billing is uncertain: counted at its maximum (${cost:.6f}); not re-sent unless you include it in a resume."
                        if at_max else e.message)
                hist = t["history"] + [{**entry, "status": status, "errorKind": e.kind, "costUsd": cost, "countedAtMax": at_max,
                                        "inputTokens": u.input_tokens, "outputTokens": u.output_tokens}]
                if refreshing:
                    _save(run_id, key, status=prev["status"], note=f"Refresh failed: {note}", history=hist, cost_usd=t["cost_usd"] + cost,
                          counted_at_max=int(at_max or t["counted_at_max"]), input_tokens=t["input_tokens"] + u.input_tokens,
                          output_tokens=t["output_tokens"] + u.output_tokens)
                else:
                    _save(run_id, key, status=status, note=note, error_kind=e.kind, error=e.message, history=hist, cost_usd=t["cost_usd"] + cost,
                          counted_at_max=int(at_max or t["counted_at_max"]), input_tokens=t["input_tokens"] + u.input_tokens,
                          output_tokens=t["output_tokens"] + u.output_tokens)
                continue
            cost = usage.cost_usd(model)
            spent += cost
            parsed = C.parse(t["kind"], out_text, kind.model_cls, cut)
            hist_entry = {**entry, "costUsd": cost, "inputTokens": usage.input_tokens, "outputTokens": usage.output_tokens, "cutOff": cut,
                          "rawText": out_text[:60_000]}  # the response as received, for audit (records set aside stay inspectable)
            common = dict(cost_usd=t["cost_usd"] + cost, input_tokens=t["input_tokens"] + usage.input_tokens,
                          output_tokens=t["output_tokens"] + usage.output_tokens)
            if not parsed["usable"]:
                hist = t["history"] + [{**hist_entry, "status": "failed", "problems": parsed["problems"]}]
                if refreshing:
                    _save(run_id, key, status=prev["status"], note="Refresh failed: " + " ".join(parsed["problems"]), history=hist, **common)
                else:
                    _save(run_id, key, status="failed", note=" ".join(parsed["problems"]), error_kind="invalid_output", error=" ".join(parsed["problems"]),
                          history=hist, output=None, checks={"problems": parsed["problems"]}, **common)
                    if repair and key not in repaired and not cut:
                        repaired.add(key)
                        queue.insert(n, key)  # the repair is sent next, before any task that depends on it
                        _requeue(run_id, key, "Response unusable: one repair request follows within your approval.")
                continue
            data = parsed["data"]
            labels = {}
            if t["kind"] == "topic":
                nxt = _next_label(ts)
                for r in data.get("records", []):
                    if r["kind"] == "finding" and r["key"] not in labels:
                        nxt += 1
                        labels[r["key"]] = f"F{nxt}"
            no_evidence = t["kind"] == "topic" and str(data.get("status", "")).strip().lower() == "no_evidence" and not labels
            status = "insufficient" if no_evidence else ("partial" if parsed["recovered"] or parsed.get("short") else "completed")
            order = max([x.get("completed_order") or 0 for x in ts] + [0]) + 1
            checks = {"problems": parsed["problems"], "counts": parsed.get("counts", {}), "labels": labels, "cutOff": cut, "substanceHash": substance}
            if prev["status"] in merge.DONE and prev.get("checks"):
                hist_entry["labels"] = (prev["checks"] or {}).get("labels")
            _save(run_id, key, status=status, note=("The model reported no evidence on this focus." if no_evidence else ""), output=data, checks=checks,
                  completed_order=order, error_kind=None, error=None, history=t["history"] + [{**hist_entry, "status": status}], **common)
            if repair and status == "partial" and parsed.get("short") and not parsed["recovered"] and not cut and not refreshing and key not in repaired:
                repaired.add(key)
                queue.insert(n, key)
                _requeue(run_id, key, "Fell short of its requirements: one repair request follows within your approval.")
        _finalise(run_id, auth_id, t0)
    except Exception as e:  # noqa: BLE001 - never lose the run: record the error, keep every saved task
        from app import ops

        ops.log().exception("workflow %s: internal error", run_id)
        with db.connect() as conn:
            _inflight_uncertain(conn, run_id, "An internal error occurred while this request was in flight.")
            conn.execute("UPDATE run_tasks SET status='planned', note='Not started: an internal error stopped the workflow.' WHERE run_id=? AND status='queued'", (run_id,))
        try:
            _finalise(run_id, auth_id, t0, error=f"{type(e).__name__}: {str(e)[:300]}")
        except Exception:  # noqa: BLE001
            budget.mark_unverified(run_id, "internal error during workflow; counted at the approved maximum")
            with db.connect() as conn:
                conn.execute("UPDATE runs SET status='failed', stage='Failed', error=?, error_kind='internal' WHERE id=?", (str(e)[:300], run_id))
    finally:
        from app.pipeline import _running, _running_lock

        with _running_lock:
            _running.discard(run["project_id"])


def _requeue(run_id: str, key: str, note: str) -> None:
    """Queues a task for its one repair request. Its saved output stays in place until the repair returns."""
    with db.connect() as conn:  # a partial result stays "partial" (and counted) until its repair succeeds; a failed one is queued
        conn.execute("UPDATE run_tasks SET status=CASE WHEN status='failed' THEN 'queued' ELSE status END, note=?, updated_at=? WHERE run_id=? AND key=?",
                     (note, db.now_iso(), run_id, key))


def _finish_unsent(run_id: str, t: dict, entry: dict, kind: str, message: str, prev: dict, refreshing: bool) -> None:
    hist = t["history"] + [{**entry, "status": "failed", "errorKind": kind, "costUsd": 0.0}]
    if refreshing:
        _save(run_id, t["key"], note=f"Not refreshed: {message} Not billed.", history=hist)
    else:
        _save(run_id, t["key"], status="failed", note=f"{message} Not billed.", error_kind=kind, error=message, history=hist)


def _stage(run_id: str, text: str) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE runs SET stage=? WHERE id=?", (text, run_id))


def _auth_cost(ts: list[dict], auth_id: str) -> tuple[float, tuple[int, int, int, int], int]:
    cost, tin, tout, uncertain = 0.0, 0, 0, 0
    for t in ts:
        for h in t.get("history", []):
            if h.get("auth") == auth_id:
                cost += h.get("costUsd") or 0.0
                tin += h.get("inputTokens") or 0
                tout += h.get("outputTokens") or 0
                uncertain += int(bool(h.get("countedAtMax")))
    return cost, (tin, tout, 0, 0), uncertain


def _finalise(run_id: str, auth_id: str, t0: float, error: str | None = None) -> None:
    with db.connect() as conn:
        run = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
        auth = db.row(conn.execute("SELECT * FROM workflow_auth WHERE id=?", (auth_id,)).fetchone())
    ts, res, _, _ = _state(run)
    cost, tokens, uncertain = _auth_cost(ts, auth_id)
    note = f"workflow {auth['kind']}: {sum(1 for t in ts for h in t['history'] if h.get('auth') == auth_id and h.get('promptTokens'))} task request(s)"
    if uncertain:
        note += f"; {uncertain} with uncertain billing counted at the maximum"
    budget.settle_entry(auth["ledger_id"], cost, tokens, note)
    if auth["kind"] == "start":
        budget.settle_allowance(run_id, cost > 0 or bool(uncertain), note)
    a, evidence, report = res["analysis"], res["evidence"], res["report"]
    outcome = a["workflow"]["outcome"]
    produced = any(t["status"] in merge.DONE for t in ts)
    total_cost = sum(t["cost_usd"] for t in ts)
    with db.connect() as conn:
        conn.execute("UPDATE workflow_auth SET status='settled', settled_usd=? WHERE id=?", (round(cost, 6), auth_id))
        conn.execute("DELETE FROM evidence WHERE run_id=?", (run_id,))
        for e in evidence:
            conn.execute(
                """INSERT INTO evidence (id, run_id, project_id, source_id, passage_id, location, quote, claim, relation, owner_kind, owner_id, match)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (e["id"], run_id, run["project_id"], e["sourceId"], e["passageId"], e["location"], e["quote"], e["claim"], e["relation"],
                 e["ownerKind"], e["ownerId"], e["match"]))
        incomplete = a["workflow"]["incompleteModules"]
        stage = "Completed" if outcome == "complete" else f"Incomplete: {', '.join(incomplete)}"
        conn.execute(
            """UPDATE runs SET status=?, stage=?, completed_at=?, duration_ms=COALESCE(duration_ms,0)+?, input_tokens=?, output_tokens=?, cost_usd=?,
               counted_input_tokens=?, analysis=?, validation=?, outcome=?, error=?, error_kind=? WHERE id=?""",
            ("completed" if produced else "failed", stage[:300], db.now_iso(), int((time.monotonic() - t0) * 1000), sum(t["input_tokens"] for t in ts),
             sum(t["output_tokens"] for t in ts), round(total_cost, 6), sum(t["prompt_tokens"] or 0 for t in ts), db.dumps(a), db.dumps(report),
             outcome, error or (None if produced else "No task produced verified output."), "internal" if error else (None if produced else "workflow"),
             run_id))
        if produced:
            from app.pipeline import carry_over_reviews

            carry_over_reviews(conn, run["project_id"], run_id, a)
            conn.execute("UPDATE projects SET updated_at=?, status='In review' WHERE id=?", (db.now_iso(), run["project_id"]))


def _inflight_uncertain(conn, run_id: str, why: str) -> None:
    """A task saved as "sending" may have been billed: count it at its exact maximum, mark it uncertain, never resend it."""
    for t in conn.execute("SELECT * FROM run_tasks WHERE run_id=? AND status='sending'", (run_id,)).fetchall():
        hist = db.loads(t["history"], []) + [{"auth": t["auth_id"], "at": db.now_iso(), "status": "uncertain", "errorKind": "interrupted",
                                              "costUsd": t["max_cost_usd"] or 0.0, "countedAtMax": True, "promptTokens": t["prompt_tokens"],
                                              "maxCostUsd": t["max_cost_usd"]}]
        conn.execute("UPDATE run_tasks SET status='uncertain', counted_at_max=1, cost_usd=cost_usd+?, history=?, error_kind='interrupted', error=?, note=? "
                     "WHERE run_id=? AND key=?",
                     (t["max_cost_usd"] or 0.0, db.dumps(hist), why,
                      f"{why} Billing is uncertain: counted at its maximum; not re-sent unless you include it in a resume.", run_id, t["key"]))


def recover() -> None:
    """After a restart: a task that was in flight may have been billed, so it is counted at its exact maximum and marked
    uncertain (never resent automatically); queued tasks return to "not started"; each open approval is settled."""
    with db.connect() as conn:
        runs = [dict(r) for r in conn.execute("SELECT * FROM runs WHERE status IN ('queued','running') AND raw_format=?", (T.RAW_FORMAT,))]
        for r in runs:
            _inflight_uncertain(conn, r["id"], "The backend restarted while this request was in flight.")
            conn.execute("UPDATE run_tasks SET status='planned', note='Not started: the backend restarted.' WHERE run_id=? AND status IN ('queued','counting')", (r["id"],))
    for r in runs:
        with db.connect() as conn:
            auths = [x["id"] for x in conn.execute("SELECT id FROM workflow_auth WHERE run_id=? AND status='active'", (r["id"],))]
        for a in auths:
            _finalise(r["id"], a, time.monotonic(), error="Interrupted: the backend restarted during the workflow.")


def recheck(run_id: str, note: str) -> dict:
    """Re-apply the current output contracts and dependency rules to a saved workflow run. Local only: no AI call, no
    cost, the AI output is unchanged. A completed task that returned less than its contract requires becomes "partial"
    (resumable), and a task that was judged against an incomplete upstream result is set to wait for it."""
    with db.connect() as conn:
        run = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
        if not run or run.get("raw_format") != T.RAW_FORMAT:
            raise WorkflowError(404, "Workflow run not found.")
        if run["status"] in ("queued", "running"):
            raise WorkflowError(409, "The run is in progress.")
        ts = _tasks(conn, run_id)
    changes = []
    for t in ts:
        if t["status"] == "completed" and t["output"] is not None:
            counts: dict[str, int] = {}
            for r in t["output"].get("records") or []:  # recount from the saved output itself
                counts[C._kind(r)] = counts.get(C._kind(r), 0) + 1
            short = C.shortfall(t["kind"], t["output"], counts)
            if not counts and any("set aside" in p for p in (t["checks"] or {}).get("problems", [])):
                short.append("None of the returned records could be used (they had a kind this task does not produce); nothing was "
                             "relabelled or repaired. Resume this task to obtain usable records.")
            if short:
                checks = {**(t["checks"] or {}), "problems": (t["checks"] or {}).get("problems", []) + short}
                _save(run_id, t["key"], status="partial", checks=checks)
                changes.append(f"{t['label']}: completed → partial ({short[0]})")
    ts, res, _, _ = _state(run)
    for t in ts:
        if t["attempts"] == 0 and t["kind"] in ("facts", "profiles", "insights", "cross", "strategy", "executive") and t["status"] in ("insufficient", "not_applicable", "skipped", "partial"):
            ok, st, why = _readiness(t, ts, res["analysis"])
            if not ok and (st, why) != (t["status"], t["note"]):
                _save(run_id, t["key"], status=st, note=why)
                changes.append(f"{t['label']}: {t['status']} → {st} ({why})")
                ts, res, _, _ = _state(run)
    raw = db.loads(run["raw_output"], {})
    raw.setdefault("notes", []).append({"at": db.now_iso(), "text": note, "changes": changes})
    a, evidence = res["analysis"], res["evidence"]
    outcome = a["workflow"]["outcome"]
    with db.connect() as conn:
        conn.execute("DELETE FROM evidence WHERE run_id=?", (run_id,))
        for e in evidence:
            conn.execute(
                """INSERT INTO evidence (id, run_id, project_id, source_id, passage_id, location, quote, claim, relation, owner_kind, owner_id, match)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (e["id"], run_id, run["project_id"], e["sourceId"], e["passageId"], e["location"], e["quote"], e["claim"], e["relation"],
                 e["ownerKind"], e["ownerId"], e["match"]))
        incomplete = a["workflow"]["incompleteModules"]
        conn.execute("UPDATE runs SET analysis=?, validation=?, outcome=?, stage=?, raw_output=? WHERE id=?",
                     (db.dumps(a), db.dumps(res["report"]), outcome, "Completed" if outcome == "complete" else f"Incomplete: {', '.join(incomplete)}"[:300],
                      db.dumps(raw), run_id))
    return {"outcome": outcome, "changes": changes, "incompleteModules": a["workflow"]["incompleteModules"]}


# ── Read model ────────────────────────────────────────────────────────────────


def detail(run_id: str) -> dict:
    with db.connect() as conn:
        run = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
        if not run or run.get("raw_format") != T.RAW_FORMAT:
            raise WorkflowError(404, "Workflow run not found.")
        ts = _tasks(conn, run_id)
        auths = [dict(x) for x in conn.execute("SELECT id, kind, approved_usd, status, settled_usd, created_at FROM workflow_auth WHERE run_id=? ORDER BY created_at", (run_id,))]
        spent = run_spent(conn, run_id)
    a = db.loads(run["analysis"], {}) or {}
    plan = db.loads(run["raw_output"], {}).get("plan", {})
    return {
        "runId": run_id, "status": run["status"], "stage": run["stage"], "outcome": run.get("outcome"),
        "modules": (a.get("workflow") or {}).get("modules") or [{"key": m["key"], "label": m["label"], "status": "not_started", "statusLabel": "Not started",
                                                                  "notes": [], "counts": {}, "tasks": m.get("tasks", []), "resumable": False} for m in plan.get("modules", [])],
        "plan": {"modules": plan.get("modules", []), "maxCostUsd": plan.get("maxCostUsd"), "requests": plan.get("requests"),
                 "unusedRelevant": plan.get("unusedRelevant", [])},
        "tasks": [{"key": t["key"], "module": t["module"], "kind": t["kind"], "label": t["label"], "status": t["status"], "note": t["note"],
                   "attempts": t["attempts"], "estimatedMaxUsd": t["estimated_max_usd"], "maxCostUsd": t["max_cost_usd"], "costUsd": round(t["cost_usd"], 6),
                   "countedAtMax": bool(t["counted_at_max"]), "promptTokens": t["prompt_tokens"], "inputTokens": t["input_tokens"],
                   "outputTokens": t["output_tokens"], "problems": (t["checks"] or {}).get("problems", []),
                   "counts": (t["checks"] or {}).get("counts", {}), "dynamic": t["params"].get("dynamic", ""),
                   "documents": t["params"].get("documentIds", []), "companies": t["params"].get("companies", [])} for t in ts],
        "approvals": auths, "runSpentUsd": round(spent, 6), "perAnalysisCapUsd": config.settings.max_cost_per_analysis_usd,
        "costUsd": round(sum(t["cost_usd"] for t in ts), 6),
    }
