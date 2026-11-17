"""Consolidated workspaces: combine completed analyses that were saved in separate projects (for example several projects
with the same name, each with its own documents).

How it works
- Matching names only help the analyst find related projects. Nothing is grouped automatically: the analyst selects the
  exact analyses, reviews a free compatibility check and confirms. Projects with different names need an explicit
  confirmation that they study the same subject.
- A new workspace project ("<name> · Consolidated workspace") receives a copy of every document the selected analyses read
  or cite, once per identical file (SHA-256), renumbered D1, D2… with its extracted passages copied verbatim.
- The analyses themselves are linked, not copied: they stay in their own projects under their own IDs, unchanged. Each
  link records the original project and run IDs, the SHA-256 of the analysis and the map from the original document IDs
  to the workspace's. A Grand Synthesis in the workspace imports their verified material through that map.
- Every cited passage must exist, contain its quotation and be copied byte-for-byte; any citation that cannot be mapped or
  verified stops the consolidation, which then changes nothing. No AI request is made and nothing is charged.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import unicodedata
import uuid

from app import auth, config, db
from app.view import name_key, slug_code
from app.workflow.orchestrator import WorkflowError

SUFFIX = " · Consolidated workspace"
STALE_DAYS = 180


def base_name(name: str) -> str:
    return name[: -len(SUFFIX)] if name.endswith(SUFFIX) else name


def subject(name: str) -> str:
    """The studied company or subject: the project name before its first separator ("Starbucks — Back to…" → "Starbucks")."""
    return re.split(r"\s+[—–|:-]\s+|\s*\|\s*", base_name(name).strip(), maxsplit=1)[0].strip()


def is_workspace(conn, project_id: str) -> bool:
    return conn.execute("SELECT 1 FROM workspace_links WHERE workspace_id=? LIMIT 1", (project_id,)).fetchone() is not None


def _can(user_id: str | None, project_id: str) -> bool:
    return auth.can_access_project(user_id, project_id) if config.settings.friends_mode else True


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = re.sub(r"[‘’‚‛`´]", "'", s)
    s = re.sub(r"[“”„]", '"', s)
    s = re.sub(r"[‐-―−]", "-", s)
    return re.sub(r"\s+", " ", s).strip()


def quote_in(quote: str, text: str) -> bool:
    """The quotation (parts around an ellipsis) occurs in the passage, ignoring case, spacing and quote/dash style."""
    t = _norm(text)
    parts = [p for p in re.split(r"\s*(?:\.\.\.|…)\s*", _norm(quote)) if p]
    return bool(parts) and all(p in t for p in parts)


def run_label(conn, run: dict, project_id: str | None = None) -> str:
    """"R2" within its own project; "SBT-04 R2" when shown in another project (codes alone may repeat, IDs never do)."""
    if project_id and run["project_id"] == project_id:
        return f"R{run['seq']}"
    code = conn.execute("SELECT code FROM projects WHERE id=?", (run["project_id"],)).fetchone()
    if not code:
        return f"{run['project_id']} R{run['seq']}"
    if conn.execute("SELECT COUNT(*) FROM projects WHERE code=?", (code[0],)).fetchone()[0] > 1:  # a repeated code: add the ID's end
        return f"{code[0]} (…{run['project_id'][-4:]}) R{run['seq']}"
    return f"{code[0]} R{run['seq']}"


def matching(project_id: str, user_id: str | None) -> dict:
    """Projects the analyst can open whose name matches this project's (case, spacing and dashes ignored), with every
    analysis and whether it can be combined, plus existing consolidated workspaces of that name. Free and read-only."""
    from app.workflow import synthesis

    with db.connect() as conn:
        p = db.row(conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone())
        if not p:
            raise WorkflowError(404, "Project not found.")
        key = name_key(base_name(p["name"]))
        rows = [db.row(r) for r in conn.execute("SELECT * FROM projects ORDER BY created_at")]
        same = [r for r in rows if name_key(base_name(r["name"])) == key and _can(user_id, r["id"])]
        spaces = {r["id"] for r in same if is_workspace(conn, r["id"])}
    out = []
    for r in same:
        if r["id"] in spaces:
            continue
        out.append({"projectId": r["id"], "name": r["name"], "code": r["code"], "createdAt": r["created_at"], "createdBy": r["owner"],
                    "analyses": synthesis.candidates(r["id"], qualified=True)["analyses"]})
    return {"name": base_name(p["name"]), "subject": subject(p["name"]), "projects": out,
            "workspaces": [{"projectId": r["id"], "name": r["name"], "code": r["code"], "createdAt": r["created_at"]} for r in same if r["id"] in spaces]}


def inspect(conn, run_ids: list[str], user_id: str | None, confirm_subject: bool = False) -> dict:
    """Compatibility and citation check of the selected analyses: blockers (nothing may be consolidated), warnings (shown
    for the analyst's judgement), the documents to copy and the per-run document map. Read-only."""
    from datetime import datetime

    from app.workflow import synthesis

    if len(set(run_ids)) != len(run_ids) or not 2 <= len(run_ids) <= 10:
        raise WorkflowError(422, "Select between two and ten different completed analyses.")
    blockers: list[str] = []
    warnings: list[str] = []
    runs = []
    for rid in run_ids:
        r = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone())
        if not r:
            raise WorkflowError(404, "An analysis was not found.")
        if not _can(user_id, r["project_id"]):
            raise WorkflowError(403, "You do not have access to every selected project.")
        p = db.row(conn.execute("SELECT * FROM projects WHERE id=?", (r["project_id"],)).fetchone())
        label = run_label(conn, r)
        ok, why = synthesis.eligibility(r)
        if not ok:
            blockers.append(f"{label} cannot be combined: {why}")
        if is_workspace(conn, p["id"]):
            blockers.append(f"{label} belongs to a consolidated workspace: select the original analyses.")
        runs.append({"run": r, "project": p, "label": label, "analysis": db.loads(r["analysis"], {}) or {}})

    # Identity of the subject: names are a hint only. Different names need the analyst's explicit confirmation.
    names = {name_key(base_name(x["project"]["name"])) for x in runs}
    subj = subject(runs[0]["project"]["name"])
    if len(names) > 1:
        (warnings if confirm_subject else blockers).append(
            "The projects have different names (" + "; ".join(sorted({x["project"]["name"] for x in runs})) + ")"
            + (": you confirmed that they study the same subject." if confirm_subject else ": confirm that they study the same company or subject."))
    missing = [x["label"] for x in runs if subj and subj.casefold() not in (x["run"]["question"] + " " + x["project"]["name"]).casefold()]
    if missing:
        warnings.append(f"{', '.join(missing)} do(es) not mention “{subj}” in the research question: check that it studies the same subject.")
    # Geography and period.
    geo = {x["label"]: sorted({g.strip() for g in db.loads(x["project"]["scope"], []) if g.strip()}) for x in runs}
    if len({tuple(v) for v in geo.values() if v}) > 1:
        warnings.append("Different geographies: " + "; ".join(f"{k}: {', '.join(v) or 'not stated'}" for k, v in geo.items()) + ".")
    dates = [datetime.fromisoformat(x["run"]["completed_at"]) for x in runs if x["run"].get("completed_at")]
    if dates and (max(dates) - min(dates)).days > STALE_DAYS:
        warnings.append(f"The analyses were completed {(max(dates) - min(dates)).days} days apart: figures may refer to different periods.")
    years = [set(re.findall(r"\b(?:19|20)\d{2}\b", x["run"]["question"])) for x in runs]
    stated = [y for y in years if y]
    if len(stated) > 1 and not set.intersection(*stated):
        warnings.append("The research questions refer to different periods (" + "; ".join(f"{x['label']}: {', '.join(sorted(y)) or 'none'}" for x, y in zip(runs, years)) + ").")
    if len({x["run"]["question"].strip().casefold() for x in runs}) < len(runs):
        warnings.append("Some analyses ask the same research question: check that each brings a distinct perspective.")

    # Documents and citations: every document read or cited must still exist; every cited passage must contain its quotation.
    docs: dict[str, dict] = {}
    maps: dict[str, dict[str, str]] = {}
    citations = 0
    for x in runs:
        r, a = x["run"], x["analysis"]
        srcs = {s["id"]: db.row(s) for s in conn.execute("SELECT * FROM sources WHERE project_id=?", (r["project_id"],))}
        ev = a.get("evidence") or {}
        cited = {e["sourceId"] for e in ev.values()}
        maps[r["id"]] = {}
        for sid in sorted(set(db.loads(r["source_ids"], [])) | cited, key=lambda v: int(v[1:]) if v[1:].isdigit() else 0):
            s = srcs.get(sid)
            if not s:
                if sid in cited:
                    blockers.append(f"{x['label']}: cited document {sid} is no longer in project {x['project']['code']}.")
                else:
                    warnings.append(f"{x['label']}: document {sid} it read has since been removed from project {x['project']['code']} (not cited).")
                continue
            d = docs.setdefault(s["sha256"], {"sha256": s["sha256"], "title": s["title"], "filename": s["filename"], "row": s, "from": []})
            d["from"].append({"projectId": r["project_id"], "code": x["project"]["code"], "documentId": sid})
            maps[r["id"]][sid] = s["sha256"]
        for eid, e in ev.items():
            citations += 1
            t = conn.execute("SELECT text FROM passages WHERE project_id=? AND id=?", (r["project_id"], e["passageId"])).fetchone()
            if not t:
                blockers.append(f"{x['label']}: citation {eid} points to passage {e['passageId']}, which no longer exists.")
            elif not quote_in(e.get("quote", ""), t[0]):
                blockers.append(f"{x['label']}: the quotation of citation {eid} no longer matches passage {e['passageId']}.")
    if len(docs) > config.settings.max_sources_per_project:
        blockers.append(f"{len(docs)} distinct documents exceed the {config.settings.max_sources_per_project}-document limit of a project.")
    copies = sum(len(d["from"]) for d in docs.values())
    covered = sorted({f for x in runs for f in synthesis._focus_labels(x["run"])})
    return {"runs": runs, "docs": docs, "maps": maps, "blockers": blockers, "warnings": warnings, "subject": subj,
            "summary": {"analyses": [{"runId": x["run"]["id"], "label": x["label"], "projectId": x["project"]["id"], "projectCode": x["project"]["code"],
                                      "projectName": x["project"]["name"], "question": x["run"]["question"], "focus": synthesis._focus_labels(x["run"]),
                                      "completedAt": x["run"].get("completed_at"), "citations": len(x["analysis"].get("evidence") or {})} for x in runs],
                        "documents": [{"title": d["title"], "filename": d["filename"], "sha256": d["sha256"][:12], "from": d["from"]} for d in docs.values()],
                        "documentReferences": copies, "duplicateDocuments": copies - len(docs), "citations": citations, "focusCovered": covered,
                        "subject": subj, "blockers": blockers, "warnings": warnings, "ready": not blockers}}


def preview(run_ids: list[str], user_id: str | None, confirm_subject: bool = False) -> dict:
    with db.connect() as conn:
        return inspect(conn, run_ids, user_id, confirm_subject)["summary"]


def create(run_ids: list[str], user_id: str | None, member: str, confirm_subject: bool = False) -> dict:
    """Create the workspace: copy the documents, link the analyses. All or nothing; no AI request, no charge."""
    s = config.settings
    with db.connect() as conn:
        info = inspect(conn, run_ids, user_id, confirm_subject)
    if info["blockers"]:
        raise WorkflowError(422, "Nothing was consolidated: " + " ".join(info["blockers"]))
    first = info["runs"][0]["project"]
    name = base_name(first["name"])[: 120 - len(SUFFIX)] + SUFFIX
    pid = f"p_{uuid.uuid4().hex[:10]}"
    new_id = {sha: f"D{i}" for i, sha in enumerate(info["docs"], start=1)}  # in order of first use by the selected analyses
    folder = s.upload_dir / pid
    folder.mkdir(parents=True, exist_ok=False)
    try:
        for sha, d in info["docs"].items():  # stored files: copied and checked against their fingerprint
            src = d["row"]
            data = (s.upload_dir / src["project_id"] / src["stored_name"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != sha:
                raise WorkflowError(422, f"Nothing was consolidated: the stored file of {src['project_id']} {src['id']} does not match its fingerprint.")
            (folder / f"{new_id[sha]}.{src['kind']}").write_bytes(data)
        now = db.now_iso()
        with db.connect() as conn:
            codes = {r[0] for r in conn.execute("SELECT code FROM projects")}
            n = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] + 1
            while slug_code(name, n) in codes:
                n += 1
            scope = sorted({g for x in info["runs"] for g in db.loads(x["project"]["scope"], [])})
            linked = ", ".join(f"{x['label']} ({x['project']['id']})" for x in info["runs"])
            conn.execute(
                """INSERT INTO projects (id, name, short_name, code, client, objective, owner, scope, due_date, status, source_seq, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pid, name, base_name(first["name"])[:40], slug_code(name, n), first.get("client") or "",
                 f"Consolidated workspace for a Grand Synthesis of {len(info['runs'])} analyses: {linked}. The analyses stay in their own projects, unchanged; "
                 f"their {len(info['docs'])} distinct documents are copied here.", member, db.dumps(scope), "", "In review", len(info["docs"]), now, now))
            if s.friends_mode:
                conn.execute("UPDATE projects SET owner_id=? WHERE id=?", (user_id, pid))
            for sha, d in info["docs"].items():
                src, nid = d["row"], new_id[sha]
                cols = {k: v for k, v in src.items() if k not in ("pk", "id", "project_id", "stored_name", "added_at")}
                cols.update({"pk": f"{pid}:{nid}", "id": nid, "project_id": pid, "stored_name": f"{nid}.{src['kind']}", "added_at": now})
                conn.execute(f"INSERT INTO sources ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))
                rows = conn.execute("SELECT * FROM passages WHERE project_id=? AND source_id=?", (src["project_id"], src["id"])).fetchall()
                for p in rows:
                    suffix = p["id"].split("-", 1)[1]
                    conn.execute("INSERT INTO passages (id, project_id, source_id, seq, page, section, location, text) VALUES (?,?,?,?,?,?,?,?)",
                                 (f"{nid}-{suffix}", pid, nid, p["seq"], p["page"], p["section"], p["location"], p["text"]))
            # Verification inside the same transaction: every cited passage reaches identical text through the document map.
            for x in info["runs"]:
                r, dmap = x["run"], {old: new_id[sha] for old, sha in info["maps"][x["run"]["id"]].items()}
                for eid, e in (x["analysis"].get("evidence") or {}).items():
                    old = conn.execute("SELECT text FROM passages WHERE project_id=? AND id=?", (r["project_id"], e["passageId"])).fetchone()
                    sid, suffix = e["passageId"].split("-", 1)
                    new = conn.execute("SELECT text FROM passages WHERE project_id=? AND id=?", (pid, f"{dmap.get(sid)}-{suffix}")).fetchone()
                    if not old or not new or old[0] != new[0] or not quote_in(e["quote"], new[0]):
                        raise WorkflowError(422, f"Nothing was consolidated: citation {eid} of {x['label']} could not be mapped to an identical passage.")
                conn.execute("INSERT INTO workspace_links (workspace_id, source_run_id, source_project_id, analysis_sha256, doc_map, created_by, created_at) "
                             "VALUES (?,?,?,?,?,?,?)", (pid, r["id"], r["project_id"], hashlib.sha256((r["analysis"] or "").encode()).hexdigest(),
                                                        db.dumps(dmap), member, now))
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return {"projectId": pid, "name": name, "documents": len(info["docs"]), "analyses": [x["run"]["id"] for x in info["runs"]],
            "citations": info["summary"]["citations"], "warnings": info["warnings"]}


def links(conn, workspace_id: str) -> dict[str, dict]:
    """source run ID → link (with its document map) for a workspace."""
    return {r["source_run_id"]: {**db.row(r), "doc_map": db.loads(r["doc_map"], {})}
            for r in conn.execute("SELECT * FROM workspace_links WHERE workspace_id=?", (workspace_id,))}
