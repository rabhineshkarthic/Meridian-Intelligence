"""Grand Synthesis (Combine analyses): candidates (free), plan (free), start. Same sign-in, ownership and spending rules
as the modular workflow."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app import auth, config
from app.workflow import synthesis
from app.workflow.orchestrator import WorkflowError

router = APIRouter(prefix="/api", tags=["synthesis"])


class SynthesisPlanIn(BaseModel):
    runIds: list[str] = Field(min_length=2, max_length=10)
    model: str | None = None


class SynthesisStartIn(SynthesisPlanIn):
    confirmedMaxCostUsd: float | None = Field(default=None, ge=0, le=1000)
    idempotencyKey: str | None = Field(default=None, min_length=8, max_length=80)
    repair: bool = False


@router.get("/projects/{project_id}/synthesis/candidates")
def candidates(project_id: str) -> dict:
    try:
        return synthesis.candidates(project_id)
    except WorkflowError as e:
        raise HTTPException(e.status, e.message) from e


@router.post("/projects/{project_id}/synthesis/plan")
def plan(project_id: str, body: SynthesisPlanIn) -> dict:
    """The analyses combined, areas covered and missing, warnings, tasks and maximum cost. Nothing is sent."""
    try:
        return synthesis.make_plan(project_id, body.runIds, body.model or config.settings.default_model)
    except WorkflowError as e:
        raise HTTPException(e.status, e.message) from e


@router.post("/projects/{project_id}/synthesis", status_code=202)
def start(project_id: str, body: SynthesisStartIn, request: Request) -> dict:
    try:
        return synthesis.start(project_id, body.runIds, body.model or config.settings.default_model, body.confirmedMaxCostUsd,
                               body.idempotencyKey, auth.current_user_id(request), body.repair)
    except WorkflowError as e:
        raise HTTPException(e.status, e.message) from e
