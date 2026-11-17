"""Projects and research questions."""
from __future__ import annotations

import shutil
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app import archive, auth, config, db
from app.view import build_project, name_key, project_summary, slug_code

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    shortName: str | None = Field(default=None, max_length=40)
    code: str | None = Field(default=None, max_length=16)
    client: str = Field(default="", max_length=120)
    objective: str = Field(default="", max_length=2000)
    owner: str = Field(default="", max_length=80)
    scope: list[str] = Field(default_factory=list, max_length=12)
    dueDate: str = Field(default="", max_length=20)
    question: str | None = Field(default=None, max_length=1000)
    # A name already used by another project is refused unless the analyst confirms a separate project is intended.
    allowDuplicateName: bool = False


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    shortName: str | None = Field(default=None, max_length=40)
    client: str | None = Field(default=None, max_length=120)
    objective: str | None = Field(default=None, max_length=2000)
    owner: str | None = Field(default=None, max_length=80)
    scope: list[str] | None = Field(default=None, max_length=12)
    dueDate: str | None = Field(default=None, max_length=20)
    status: Literal["Active", "In review", "Draft"] | None = None


class QuestionIn(BaseModel):
    question: str = Field(min_length=8, max_length=1000)
    owner: str = Field(default="", max_length=80)


def _member(request: Request, fallback: str) -> str:
    """Friends/team mode: credit the signed-in member (never a name sent by the browser). Local app: as sent."""
    user = getattr(request.state, "user", None)
    return auth.display_name(user) if config.settings.friends_mode and user else fallback


def _require(conn, project_id: str) -> dict:
    p = db.row(conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone())
    if not p:
        raise HTTPException(404, "Project not found.")
    return p


def _add_question(conn, project_id: str, question: str, owner: str) -> str:
    seq = conn.execute("SELECT COALESCE(MAX(seq),0) FROM questions WHERE project_id=?", (project_id,)).fetchone()[0] + 1
    qid = f"RQ{seq}"
    now = db.now_iso()
    conn.execute(
        "INSERT INTO questions (id, project_id, seq, question, owner, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        (f"{project_id}:{qid}", project_id, seq, question.strip(), owner, now, now),
    )
    return qid


def _qid(project_id: str, qid: str) -> str:
    return f"{project_id}:{qid}"


@router.get("")
def list_projects(request: Request) -> list[dict]:
    with db.connect() as conn:
        if config.settings.team_workspace:  # one shared team workspace: every member sees every project
            rows = [dict(r) for r in conn.execute("SELECT * FROM projects ORDER BY updated_at DESC")]
        elif config.settings.friends_mode:  # each friend sees only their own projects
            rows = [dict(r) for r in conn.execute("SELECT * FROM projects WHERE owner_id=? ORDER BY updated_at DESC", (auth.current_user_id(request),))]
        else:
            rows = [dict(r) for r in conn.execute("SELECT * FROM projects ORDER BY updated_at DESC")]
        return [project_summary(conn, r) for r in rows]


@router.post("", status_code=201)
def create_project(body: ProjectIn, request: Request) -> dict:
    s = config.settings
    owner_id = auth.current_user_id(request)
    if s.friends_mode and not owner_id:
        raise HTTPException(401, "Sign in to create a project.")
    pid = f"p_{uuid.uuid4().hex[:10]}"
    now = db.now_iso()
    with db.connect() as conn:
        if s.friends_mode:
            owned = conn.execute("SELECT COUNT(*) FROM projects WHERE owner_id=?", (owner_id,)).fetchone()[0]
            if owned >= s.max_projects_per_user:
                raise HTTPException(429, f"You can have at most {s.max_projects_per_user} projects in the demo. Delete one to create another.")
        same = [db.row(r) for r in conn.execute("SELECT * FROM projects ORDER BY created_at") if name_key(r["name"]) == name_key(body.name)
                and (s.team_workspace or not s.friends_mode or r["owner_id"] == owner_id)]
        if same and not body.allowDuplicateName:
            where = ", ".join(f"{p['code']}, created {p['created_at'][:10]}" for p in same)
            raise HTTPException(409, f"A project named “{body.name.strip()}” already exists ({where}). "
                                     "Select it to add this analysis to it, or confirm that you want a separate project.")
        codes = {r[0] for r in conn.execute("SELECT code FROM projects")}
        n = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] + 1
        while not body.code and slug_code(body.name, n) in codes:  # deleted projects free a count, never a code still in use
            n += 1
        conn.execute(
            """INSERT INTO projects (id, name, short_name, code, client, objective, owner, scope, due_date, status, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (pid, body.name.strip(), (body.shortName or body.name).strip()[:40], (body.code or slug_code(body.name, n)).strip().upper(),
             body.client.strip(), body.objective.strip(), _member(request, body.owner.strip()), db.dumps([s.strip() for s in body.scope if s.strip()]),
             body.dueDate, "Draft", now, now),
        )
        if s.friends_mode:
            conn.execute("UPDATE projects SET owner_id=? WHERE id=?", (owner_id, pid))
        if body.question and body.question.strip():
            _add_question(conn, pid, body.question, _member(request, body.owner.strip()))
        return build_project(conn, pid)  # type: ignore[return-value]


@router.get("/{project_id}")
def get_project(project_id: str, run_id: str | None = Query(default=None, alias="run", max_length=40)) -> dict:
    """?run=<run id> opens an earlier completed analysis of this project (read-only history)."""
    with db.connect() as conn:
        view = build_project(conn, project_id, run_id)
        if not view:
            raise HTTPException(404, "Analysis not found in this project." if run_id else "Project not found.")
        return view


@router.patch("/{project_id}")
def update_project(project_id: str, body: ProjectPatch) -> dict:
    cols = {"name": "name", "shortName": "short_name", "client": "client", "objective": "objective", "owner": "owner",
            "dueDate": "due_date", "status": "status"}
    with db.connect() as conn:
        _require(conn, project_id)
        data = body.model_dump(exclude_none=True)
        for k, col in cols.items():
            if k in data:
                conn.execute(f"UPDATE projects SET {col}=? WHERE id=?", (str(data[k]).strip(), project_id))
        if "scope" in data:
            conn.execute("UPDATE projects SET scope=? WHERE id=?", (db.dumps([s.strip() for s in data["scope"] if s.strip()]), project_id))
        conn.execute("UPDATE projects SET updated_at=? WHERE id=?", (db.now_iso(), project_id))
        return build_project(conn, project_id)  # type: ignore[return-value]


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: str, request: Request) -> None:
    with db.connect() as conn:
        _require(conn, project_id)
        archive.archive_project(conn, project_id, _member(request, "local"))
        # Grand Synthesis links of this project's runs (the runs themselves go with the project). The spending ledger and
        # usage records are kept, so the budgets still count what was spent.
        conn.execute("DELETE FROM synthesis_sources WHERE run_id IN (SELECT id FROM runs WHERE project_id=?)", (project_id,))
        conn.execute("DELETE FROM workspace_links WHERE workspace_id=? OR source_run_id IN (SELECT id FROM runs WHERE project_id=?)", (project_id, project_id))
        for t in ("passages", "evidence", "reviews"):
            conn.execute(f"DELETE FROM {t} WHERE project_id=?", (project_id,))
        conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
    shutil.rmtree(config.settings.upload_dir / project_id, ignore_errors=True)


@router.post("/{project_id}/questions", status_code=201)
def add_question(project_id: str, body: QuestionIn, request: Request) -> dict:
    with db.connect() as conn:
        _require(conn, project_id)
        _add_question(conn, project_id, body.question, _member(request, body.owner.strip()))
        conn.execute("UPDATE projects SET updated_at=? WHERE id=?", (db.now_iso(), project_id))
        return build_project(conn, project_id)  # type: ignore[return-value]


@router.patch("/{project_id}/questions/{qid}")
def edit_question(project_id: str, qid: str, body: QuestionIn) -> dict:
    with db.connect() as conn:
        _require(conn, project_id)
        cur = conn.execute(
            "UPDATE questions SET question=?, updated_at=? WHERE id=? AND project_id=?",
            (body.question.strip(), db.now_iso(), _qid(project_id, qid), project_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "Question not found.")
        return build_project(conn, project_id)  # type: ignore[return-value]


@router.delete("/{project_id}/questions/{qid}")
def delete_question(project_id: str, qid: str) -> dict:
    with db.connect() as conn:
        _require(conn, project_id)
        conn.execute("DELETE FROM questions WHERE id=? AND project_id=?", (_qid(project_id, qid), project_id))
        return build_project(conn, project_id)  # type: ignore[return-value]
