"""Modular workflow analysis: plan (free), start, progress, resume. Not available in the shared team or demo app."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app import auth, config
from app.workflow import orchestrator
from app.workflow.orchestrator import WorkflowError

router = APIRouter(prefix="/api", tags=["workflow"])

_MODULE_KEYS = "^(market|competitors|consumers|pricing|regulation|crosssource|strategy|executive)$"
_FOCUS_KEYS = "^(competitors|trends|risks|strategy|consumer|product|pricing)$"


class PlanIn(BaseModel):
    question: str = Field(max_length=1000)
    sourceIds: list[str] = Field(max_length=50)
    model: str | None = None
    # Modules the analyst chose; omitted = the planner's own choice.
    modules: list[str] | None = Field(default=None, max_length=12)
    # Focus areas the analyst selected (Meridian Intelligence); when given they alone decide the modules.
    focus: list[str] | None = Field(default=None, max_length=7)


class StartIn(PlanIn):
    questionId: str | None = Field(default=None, max_length=40)
    confirmedMaxCostUsd: float | None = Field(default=None, ge=0, le=1000)
    # Generated once per approval in the browser: a repeated request with the same key never starts a second paid run.
    idempotencyKey: str | None = Field(default=None, min_length=8, max_length=80)
    # Opt-in: one repair request per task that falls short of its contract, within the approved amount.
    repair: bool = False


class ResumePlanIn(BaseModel):
    includeUncertain: bool = False
    refresh: bool = True


class ResumeIn(ResumePlanIn):
    confirmedMaxCostUsd: float | None = Field(default=None, ge=0, le=1000)
    idempotencyKey: str | None = Field(default=None, min_length=8, max_length=80)


def _err(e: WorkflowError) -> HTTPException:
    return HTTPException(e.status, e.message)


def _modules(m: list[str] | None) -> list[str] | None:
    import re

    if m is None:
        return None
    bad = [x for x in m if not re.match(_MODULE_KEYS, x)]
    if bad:
        raise HTTPException(422, f"Unknown module(s): {', '.join(bad)}.")
    return m


def _focus(f: list[str] | None) -> list[str] | None:
    import re

    if f is None:
        return None
    bad = [x for x in f if not re.match(_FOCUS_KEYS, x)]
    if bad:
        raise HTTPException(422, f"Unknown focus area(s): {', '.join(bad)}.")
    return f


@router.post("/projects/{project_id}/workflow/plan")
def plan(project_id: str, body: PlanIn) -> dict:
    """The proposed modules, why each is relevant, its evidence coverage, the tasks and the maximum cost. Nothing is sent."""
    try:
        return orchestrator.make_plan(project_id, body.question, body.sourceIds, body.model or config.settings.default_model, _modules(body.modules),
                                      _focus(body.focus))
    except WorkflowError as e:
        raise _err(e) from e


@router.post("/projects/{project_id}/workflow", status_code=202)
def start(project_id: str, body: StartIn, request: Request) -> dict:
    try:
        return orchestrator.start(project_id, body.question, body.questionId, body.sourceIds, body.model or config.settings.default_model,
                                  _modules(body.modules), body.confirmedMaxCostUsd, body.idempotencyKey, auth.current_user_id(request),
                                  _focus(body.focus), body.repair)
    except WorkflowError as e:
        raise _err(e) from e


@router.get("/runs/{run_id}/workflow")
def detail(run_id: str) -> dict:
    try:
        return orchestrator.detail(run_id)
    except WorkflowError as e:
        raise _err(e) from e


@router.post("/runs/{run_id}/workflow/resume-plan")
def resume_plan(run_id: str, body: ResumePlanIn) -> dict:
    try:
        return orchestrator.resume_plan(run_id, body.includeUncertain, body.refresh)
    except WorkflowError as e:
        raise _err(e) from e


@router.post("/runs/{run_id}/workflow/resume", status_code=202)
def resume(run_id: str, body: ResumeIn, request: Request) -> dict:
    try:
        return orchestrator.resume(run_id, body.confirmedMaxCostUsd, body.includeUncertain, body.refresh, body.idempotencyKey,
                                   auth.current_user_id(request))
    except WorkflowError as e:
        raise _err(e) from e
