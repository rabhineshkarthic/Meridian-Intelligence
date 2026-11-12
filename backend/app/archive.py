"""Recoverable copies of shared research before it is permanently deleted.

Every row of the project (or one source and its passages) is written as JSON next to a copy of the uploaded files, under
<data dir>/archive/. Nothing here is served over HTTP; restoring is a manual, local operation.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone

from app import config, db

PROJECT_TABLES = ("projects", "questions", "sources", "passages", "evidence", "runs", "reviews", "contradiction_reviews", "timings", "evaluations")


def _folder(label: str):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = config.settings.data_dir / "archive" / f"{stamp}-{label}"
    path.mkdir(parents=True, exist_ok=False)
    try:
        (config.settings.data_dir / "archive").chmod(0o700)
    except OSError:
        pass
    return path


def _rows(conn, table: str, where: str, args: tuple) -> list[dict]:
    try:
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE {where}", args)]
    except Exception:  # noqa: BLE001 - a table missing from an older database simply has nothing to archive
        return []


def archive_project(conn, project_id: str, deleted_by: str = "") -> str:
    folder = _folder(project_id)
    data = {t: _rows(conn, t, f"{'id' if t == 'projects' else 'project_id'}=?", (project_id,)) for t in PROJECT_TABLES}
    data["_meta"] = {"kind": "project", "projectId": project_id, "deletedBy": deleted_by, "deletedAt": db.now_iso()}
    (folder / "rows.json").write_text(json.dumps(data, ensure_ascii=False))
    src = config.settings.upload_dir / project_id
    if src.exists():
        shutil.copytree(src, folder / "uploads")
    return str(folder)


def archive_source(conn, project_id: str, source_id: str, deleted_by: str = "") -> str:
    folder = _folder(f"{project_id}-{source_id}")
    data = {
        "sources": _rows(conn, "sources", "project_id=? AND id=?", (project_id, source_id)),
        "passages": _rows(conn, "passages", "project_id=? AND source_id=?", (project_id, source_id)),
        "_meta": {"kind": "source", "projectId": project_id, "sourceId": source_id, "deletedBy": deleted_by, "deletedAt": db.now_iso()},
    }
    (folder / "rows.json").write_text(json.dumps(data, ensure_ascii=False))
    for s in data["sources"]:
        f = config.settings.upload_dir / project_id / s["stored_name"]
        if f.exists():
            shutil.copy2(f, folder / s["stored_name"])
    return str(folder)
