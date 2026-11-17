"""Grand Synthesis (Combine analyses): candidates (free), plan (free), start. Same sign-in, ownership and spending rules
as the modular workflow."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app import auth, config
from app.workflow import orchestrator as O, synthesis, workspace
from app.workflow.orchestrator import WorkflowError

router = APIRouter(prefix="/api", tags=["synthesis"])


class SynthesisPlanIn(BaseModel):
    runIds: list[str] = Field(min_length=2, max_length=10)
    model: str | None = None
    # The overall research question of the synthesis (default: built from the combined analyses' questions).
    question: str | None = Field(default=None, max_length=1000)
    # Exactly this many prioritised recommendations (default: the usual 2–5).
    recommendations: int | None = Field(default=None, ge=1, le=5)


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
        return synthesis.make_plan(project_id, body.runIds, body.model or config.settings.default_model, body.question, body.recommendations)
    except WorkflowError as e:
        raise HTTPException(e.status, e.message) from e


@router.post("/projects/{project_id}/synthesis", status_code=202)
def start(project_id: str, body: SynthesisStartIn, request: Request) -> dict:
    try:
        return synthesis.start(project_id, body.runIds, body.model or config.settings.default_model, body.confirmedMaxCostUsd,
                               body.idempotencyKey, auth.current_user_id(request), body.repair, body.question, body.recommendations)
    except WorkflowError as e:
        raise HTTPException(e.status, e.message) from e


class WorkspaceIn(BaseModel):
    runIds: list[str] = Field(min_length=2, max_length=10)
    # Required when the selected analyses' projects have different names: the analyst confirms they study the same subject.
    confirmSubject: bool = False


@router.get("/projects/{project_id}/synthesis/matching")
def matching(project_id: str, request: Request) -> dict:
    """Projects with a matching name (the analyst can open) and their analyses, for combining across projects. Free."""
    try:
        return workspace.matching(project_id, auth.current_user_id(request))
    except WorkflowError as e:
        raise HTTPException(e.status, e.message) from e


@router.post("/projects/{project_id}/synthesis/workspace/preview")
def workspace_preview(project_id: str, body: WorkspaceIn, request: Request) -> dict:
    """Compatibility, document and citation check of analyses from several projects. Read-only and free."""
    try:
        O._guard_mode()
        return workspace.preview(body.runIds, auth.current_user_id(request), body.confirmSubject)
    except WorkflowError as e:
        raise HTTPException(e.status, e.message) from e


@router.post("/projects/{project_id}/synthesis/workspace", status_code=201)
def workspace_create(project_id: str, body: WorkspaceIn, request: Request) -> dict:
    """Consolidated workspace: copies the documents, links the analyses (unchanged). No AI request, no charge."""
    user = getattr(request.state, "user", None)
    try:
        O._guard_mode()
        return workspace.create(body.runIds, auth.current_user_id(request), auth.display_name(user) if user else "", body.confirmSubject)
    except WorkflowError as e:
        raise HTTPException(e.status, e.message) from e
