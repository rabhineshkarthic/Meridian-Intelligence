"""Analysis runs, analyst review decisions, timing capture and evaluation records."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app import auth, config, db
from app.pipeline import PipelineError, estimate_run, get_run, revalidate_run, run_public, start_run

router = APIRouter(prefix="/api", tags=["analysis"])


class AnalysisIn(BaseModel):
    question: str = Field(max_length=1000)
    questionId: str | None = Field(default=None, max_length=40)
    sourceIds: list[str] = Field(max_length=50)
    model: str | None = None
    provider: Literal["anthropic", "mock"] = "anthropic"
    force: bool = False
    # The maximum cost the analyst confirmed in the UI. Required for live runs; must cover the server's estimate.
    confirmedMaxCostUsd: float | None = Field(default=None, ge=0, le=1000)
    allowLongContext: bool = False
    analysisMode: str | None = Field(default=None, pattern="^(single|staged)$")


class EstimateIn(BaseModel):
    question: str = Field(max_length=1000)
    sourceIds: list[str] = Field(max_length=50)
    model: str | None = None
    # True also asks Anthropic's free token-counting endpoint for the exact prompt size (sends the documents).
    exact: bool = False
    analysisMode: str | None = Field(default=None, pattern="^(single|staged)$")


class ReviewIn(BaseModel):
    status: Literal["pending", "verified", "flagged", "rejected"]
    note: str | None = Field(default=None, max_length=2000)
    by: str = Field(default="Analyst", max_length=80)
    runId: str | None = None


class ContradictionReviewIn(BaseModel):
    status: Literal["Unresolved", "Under review", "Explained"]
    note: str = Field(default="", max_length=1000)
    by: str = Field(default="Analyst", max_length=80)
    runId: str | None = None


class TimingIn(BaseModel):
    phase: Literal["setup", "verification", "correction"]
    seconds: float = Field(gt=0, le=8 * 3600)
    runId: str | None = None


class EvaluationIn(BaseModel):
    runId: str | None = None
    label: str = Field(default="", max_length=120)
    manualBaselineMin: float | None = Field(default=None, ge=0, le=10000)
    setupMin: float | None = Field(default=None, ge=0, le=10000)
    aiProcessingS: float | None = Field(default=None, ge=0, le=100000)
    verificationMin: float | None = Field(default=None, ge=0, le=10000)
    correctionMin: float | None = Field(default=None, ge=0, le=10000)
    citationsChecked: int | None = Field(default=None, ge=0, le=100000)
    citationsIncorrect: int | None = Field(default=None, ge=0, le=100000)
    notes: str = Field(default="", max_length=4000)


def _err(e: PipelineError) -> HTTPException:
    return HTTPException(e.status, e.message)


def _member(request: Request, sent: str) -> str:
    """Friends/team mode: decisions are credited to the signed-in member, never to a name sent by the browser."""
    user = getattr(request.state, "user", None)
    return auth.display_name(user) if config.settings.friends_mode and user else (sent.strip() or "Analyst")


def _latest_completed(conn, project_id: str) -> dict | None:
    return db.row(conn.execute("SELECT * FROM runs WHERE project_id=? AND status='completed' ORDER BY seq DESC LIMIT 1", (project_id,)).fetchone())


# ── Runs ──────────────────────────────────────────────────────────────────────


@router.post("/projects/{project_id}/analysis", status_code=202)
def run_analysis(project_id: str, body: AnalysisIn, request: Request) -> dict:
    try:
        return start_run(project_id, body.question, body.questionId, body.sourceIds, body.model or config.settings.default_model,
                         body.provider, body.force, body.confirmedMaxCostUsd, body.allowLongContext, user_id=auth.current_user_id(request),
                         analysis_mode=body.analysisMode)
    except PipelineError as e:
        raise _err(e) from e


@router.post("/projects/{project_id}/analysis/estimate")
def estimate_analysis(project_id: str, body: EstimateIn) -> dict:
    """Conservative local cost estimate (sends nothing), plus Anthropic's exact count when exact=true."""
    if body.exact and config.settings.friends_mode:
        # The exact count still happens server-side before every paid request; on-demand counts are owner-only.
        raise HTTPException(403, "On-demand exact token counts are not available in the invite-only demo.")
    try:
        return estimate_run(project_id, body.question, body.sourceIds, body.model or config.settings.default_model, body.exact,
                            analysis_mode=getattr(body, "analysisMode", None))
    except PipelineError as e:
        raise _err(e) from e


@router.post("/runs/{run_id}/revalidate", status_code=201)
def revalidate(run_id: str) -> dict:
    """Re-checks a saved raw response with the current rules. Local only: no AI call, no cost."""
    try:
        return revalidate_run(run_id)
    except PipelineError as e:
        raise _err(e) from e


@router.get("/projects/{project_id}/runs")
def list_runs(project_id: str) -> list[dict]:
    with db.connect() as conn:
        by: dict[str, str] = {}
        if config.settings.friends_mode:  # who launched each paid run (from the allowance record)
            for r in conn.execute(
                """SELECT a.run_id, u.name, u.email FROM analysis_allowance a JOIN users u ON u.id = a.user_id
                   WHERE a.run_id IN (SELECT id FROM runs WHERE project_id=?)""", (project_id,)):
                by[r["run_id"]] = auth.display_name(dict(r))
        return [{**run_public(dict(r)), "startedBy": by.get(r["id"])}
                for r in conn.execute("SELECT * FROM runs WHERE project_id=? ORDER BY seq DESC", (project_id,))]


@router.get("/runs/{run_id}")
def read_run(run_id: str) -> dict:
    with db.connect() as conn:
        try:
            return get_run(conn, run_id)
        except PipelineError as e:
            raise _err(e) from e


@router.get("/runs/{run_id}/validation")
def read_validation(run_id: str) -> dict:
    with db.connect() as conn:
        r = db.row(conn.execute("SELECT validation FROM runs WHERE id=?", (run_id,)).fetchone())
        if not r:
            raise HTTPException(404, "Run not found.")
        return db.loads(r["validation"], {}) or {}


# ── Reviews ───────────────────────────────────────────────────────────────────


def _reviews(conn, project_id: str, run_id: str) -> dict:
    out = {}
    for r in conn.execute("SELECT * FROM reviews WHERE run_id=?", (run_id,)):
        out[r["finding_id"]] = {
            "status": r["status"], "note": r["note"], "by": r["by"], "updatedAt": r["updated_at"],
            "carriedFrom": r["carried_from"],
        }
    return out


@router.get("/projects/{project_id}/reviews")
def list_reviews(project_id: str, run_id: str | None = Query(default=None, alias="run", max_length=40)) -> dict:
    """Review decisions on the latest completed run, or on an earlier completed run of this project (?run=, read-only)."""
    with db.connect() as conn:
        if run_id:
            run = db.row(conn.execute("SELECT * FROM runs WHERE project_id=? AND id=? AND status='completed'", (project_id, run_id)).fetchone())
            if not run:
                raise HTTPException(404, "Analysis not found in this project.")
        else:
            run = _latest_completed(conn, project_id)
        if not run:
            return {"runId": None, "reviews": {}}
        reviews = _reviews(conn, project_id, run["id"])
        if any(r["carriedFrom"] for r in reviews.values()):
            labels = {r["id"]: f"R{r['seq']}" for r in conn.execute("SELECT id, seq FROM runs WHERE project_id=?", (project_id,))}
            for r in reviews.values():
                if r["carriedFrom"]:
                    r["carriedFrom"] = labels.get(r["carriedFrom"], r["carriedFrom"])
        return {"runId": run["id"], "reviews": reviews}


@router.put("/projects/{project_id}/reviews/{finding_id}")
def set_review(project_id: str, finding_id: str, body: ReviewIn, request: Request) -> dict:
    with db.connect() as conn:
        run = _latest_completed(conn, project_id)
        if not run:
            raise HTTPException(409, "This project has no completed analysis to review.")
        if body.runId and body.runId != run["id"]:
            raise HTTPException(409, "A newer analysis has replaced the one you were reviewing. Reload to review the latest findings.")
        analysis = db.loads(run["analysis"], {})
        f = next((x for x in analysis.get("findings", []) if x["id"] == finding_id), None)
        if not f:
            raise HTTPException(404, "Finding not found in the latest analysis.")
        prev = conn.execute("SELECT note FROM reviews WHERE run_id=? AND finding_id=?", (run["id"], finding_id)).fetchone()
        note = body.note if body.note is not None else (prev["note"] if prev else "")
        now = db.now_iso()
        conn.execute(
            """INSERT OR REPLACE INTO reviews (run_id, project_id, finding_id, fingerprint, status, note, by, updated_at, carried_from)
               VALUES (?,?,?,?,?,?,?,?,NULL)""",
            (run["id"], project_id, finding_id, f["fingerprint"], body.status, note, _member(request, body.by), now),
        )
        return {"runId": run["id"], "findingId": finding_id, "status": body.status, "note": note, "by": _member(request, body.by), "updatedAt": now}


@router.put("/projects/{project_id}/contradiction-reviews/{contradiction_id}")
def set_contradiction_review(project_id: str, contradiction_id: str, body: ContradictionReviewIn, request: Request) -> dict:
    """Analyst decision on a potential contradiction. Stored separately from the AI assessment and scope check."""
    from app.pipeline import contradiction_fingerprint

    note = body.note.strip()
    if body.status == "Explained" and len(note) < 3:
        raise HTTPException(422, "Add a short justification before marking a contradiction as explained.")
    with db.connect() as conn:
        run = _latest_completed(conn, project_id)
        if not run:
            raise HTTPException(409, "This project has no completed analysis to review.")
        if body.runId and body.runId != run["id"]:
            raise HTTPException(409, "A newer analysis has replaced the one you were reviewing. Reload to review the latest contradictions.")
        analysis = db.loads(run["analysis"], {})
        x = next((c for c in analysis.get("contradictions", []) if c["id"] == contradiction_id), None)
        if not x:
            raise HTTPException(404, "Contradiction not found in the latest analysis.")
        now = db.now_iso()
        by = _member(request, body.by)
        conn.execute(
            """INSERT OR REPLACE INTO contradiction_reviews (run_id, project_id, contradiction_id, fingerprint, status, note, by, updated_at, carried_from)
               VALUES (?,?,?,?,?,?,?,?,NULL)""",
            (run["id"], project_id, contradiction_id, contradiction_fingerprint(x, analysis.get("evidence", {})), body.status, note, by, now),
        )
        return {"runId": run["id"], "contradictionId": contradiction_id, "status": body.status, "note": note, "by": by, "updatedAt": now}


@router.delete("/projects/{project_id}/reviews")
def reset_reviews(project_id: str) -> dict:
    with db.connect() as conn:
        run = _latest_completed(conn, project_id)
        if run:
            conn.execute("DELETE FROM reviews WHERE run_id=?", (run["id"],))
        return {"runId": run["id"] if run else None, "reviews": {}}


# ── Timing and evaluation ─────────────────────────────────────────────────────


@router.post("/projects/{project_id}/timings", status_code=201)
def record_timing(project_id: str, body: TimingIn) -> dict:
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise HTTPException(404, "Project not found.")
        run_id = body.runId or ((_latest_completed(conn, project_id) or {}).get("id"))
        conn.execute("INSERT INTO timings (project_id, run_id, phase, seconds, recorded_at) VALUES (?,?,?,?,?)",
                     (project_id, run_id, body.phase, body.seconds, db.now_iso()))
        return {"ok": True}


def _measured(conn, project_id: str) -> dict:
    """Values measured by the system for the latest completed run."""
    run = _latest_completed(conn, project_id)
    if not run:
        return {"runId": None}
    t = {r["phase"]: r["s"] for r in conn.execute(
        "SELECT phase, SUM(seconds) AS s FROM timings WHERE project_id=? AND run_id=? GROUP BY phase", (project_id, run["id"]))}
    setup = conn.execute("SELECT SUM(seconds) FROM timings WHERE project_id=? AND phase='setup'", (project_id,)).fetchone()[0]
    reviews = {r["status"]: r["n"] for r in conn.execute(
        "SELECT status, COUNT(*) AS n FROM reviews WHERE run_id=? GROUP BY status", (run["id"],))}
    validation = db.loads(run["validation"], {}) or {}
    findings = len((db.loads(run["analysis"], {}) or {}).get("findings", []))
    return {
        "runId": run["id"], "runLabel": f"R{run['seq']}", "provider": run["provider"], "model": run["model"],
        "aiProcessingS": round((run["duration_ms"] or 0) / 1000, 1),
        "verificationS": round(t.get("verification", 0), 1),
        "correctionS": round(t.get("correction", 0), 1),
        "setupS": round(setup or 0, 1),
        "costUsd": run["cost_usd"], "inputTokens": run["input_tokens"], "outputTokens": run["output_tokens"],
        "findings": findings,
        "reviews": {k: reviews.get(k, 0) for k in ("verified", "flagged", "rejected")},
        "citations": validation.get("citations"),
    }


def _evaluation_public(r: dict) -> dict:
    parts = [r["setup_min"], (r["ai_processing_s"] or 0) / 60 if r["ai_processing_s"] is not None else None,
             r["verification_min"], r["correction_min"]]
    assisted = sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None
    baseline = r["manual_baseline_min"]
    complete = baseline is not None and baseline > 0 and r["verification_min"] is not None and r["ai_processing_s"] is not None
    reduction = round(100 * (baseline - assisted) / baseline, 1) if complete and assisted is not None else None
    return {
        "id": r["id"], "runId": r["run_id"], "label": r["label"], "createdAt": r["created_at"],
        "manualBaselineMin": baseline, "setupMin": r["setup_min"], "aiProcessingS": r["ai_processing_s"],
        "verificationMin": r["verification_min"], "correctionMin": r["correction_min"],
        "citationsChecked": r["citations_checked"], "citationsIncorrect": r["citations_incorrect"], "notes": r["notes"],
        "assistedTotalMin": round(assisted, 1) if assisted is not None else None,
        "reductionPct": reduction, "complete": complete,
    }


@router.get("/projects/{project_id}/evaluation")
def evaluation(project_id: str) -> dict:
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM evaluations WHERE project_id=? ORDER BY created_at DESC", (project_id,))]
        return {"measured": _measured(conn, project_id), "records": [_evaluation_public(r) for r in rows], "hypothesisPct": 30}


@router.post("/projects/{project_id}/evaluation", status_code=201)
def add_evaluation(project_id: str, body: EvaluationIn) -> dict:
    if body.citationsChecked is not None and body.citationsIncorrect is not None and body.citationsIncorrect > body.citationsChecked:
        raise HTTPException(422, "Incorrect citations cannot exceed citations checked.")
    eid = f"ev_{uuid.uuid4().hex[:10]}"
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise HTTPException(404, "Project not found.")
        conn.execute(
            """INSERT INTO evaluations (id, project_id, run_id, label, manual_baseline_min, setup_min, ai_processing_s, verification_min,
               correction_min, citations_checked, citations_incorrect, notes, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (eid, project_id, body.runId, body.label.strip(), body.manualBaselineMin, body.setupMin, body.aiProcessingS, body.verificationMin,
             body.correctionMin, body.citationsChecked, body.citationsIncorrect, body.notes.strip(), db.now_iso()),
        )
        return _evaluation_public(dict(conn.execute("SELECT * FROM evaluations WHERE id=?", (eid,)).fetchone()))


@router.delete("/projects/{project_id}/evaluation/{eval_id}", status_code=204)
def delete_evaluation(project_id: str, eval_id: str) -> None:
    with db.connect() as conn:
        conn.execute("DELETE FROM evaluations WHERE id=? AND project_id=?", (eval_id, project_id))


# ── Corrections: shown beside the statement they correct; the saved AI output is never edited ──


class CorrectionIn(BaseModel):
    runId: str = Field(min_length=3, max_length=40)
    target: Literal["finding", "executiveSummary", "takeaway", "aiLimitations", "recommendation", "implication", "benchmark", "contradiction", "other"]
    targetId: str | None = Field(default=None, max_length=40)
    statement: str = Field(default="", max_length=2000)
    correction: str = Field(min_length=3, max_length=2000)
    by: str = Field(default="Analyst", max_length=80)


class CorrectionResolveIn(BaseModel):
    resolution: str = Field(default="", max_length=1000)
    by: str = Field(default="Analyst", max_length=80)


@router.post("/projects/{project_id}/corrections", status_code=201)
def add_correction(project_id: str, body: CorrectionIn, request: Request) -> dict:
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM runs WHERE id=? AND project_id=?", (body.runId, project_id)).fetchone():
            raise HTTPException(404, "Run not found in this project.")
        cid = f"C-{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO corrections (id, run_id, project_id, kind, target, target_id, statement, correction, author, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (cid, body.runId, project_id, "analyst", body.target, body.targetId, body.statement.strip(), body.correction.strip(),
             _member(request, body.by), "active", db.now_iso()))
    return {"id": cid}


@router.post("/projects/{project_id}/corrections/{correction_id}/resolve")
def resolve_correction(project_id: str, correction_id: str, body: CorrectionResolveIn, request: Request) -> dict:
    with db.connect() as conn:
        n = conn.execute("UPDATE corrections SET status='resolved', resolution=?, resolved_at=? WHERE id=? AND project_id=? AND status='active'",
                         (f"{body.resolution.strip()} ({_member(request, body.by)})".strip(), db.now_iso(), correction_id, project_id)).rowcount
    if not n:
        raise HTTPException(404, "Active correction not found.")
    return {"id": correction_id, "status": "resolved"}
