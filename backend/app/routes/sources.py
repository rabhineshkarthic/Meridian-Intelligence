"""Source upload, inspection, metadata editing and removal."""
from __future__ import annotations

import hashlib
from typing import Literal

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from app import archive, auth, config, db
from app.extraction import ExtractionError, detect_kind, extract, safe_filename
from app.view import count_words, fill_word_counts, source_public

router = APIRouter(prefix="/api/projects/{project_id}/sources", tags=["sources"])

SOURCE_TYPES = ("Document", "Analyst report", "News", "Earnings call", "Regulatory", "Patent digest", "Press release", "Interview",
                "Dataset", "Investor deck")
MAX_FILES_PER_REQUEST = 10


class SourcePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    publisher: str | None = Field(default=None, max_length=120)
    type: Literal[SOURCE_TYPES] | None = None  # type: ignore[valid-type]
    date: str | None = Field(default=None, max_length=40)
    reliability: Literal["High", "Medium", "Low", "Unrated"] | None = None
    region: str | None = Field(default=None, max_length=60)
    # Underlying organisation or dataset, when it differs from the publisher (e.g. a brand of a larger research group).
    origin: str | None = Field(default=None, max_length=120)


def _project(conn, project_id: str) -> dict:
    p = db.row(conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone())
    if not p:
        raise HTTPException(404, "Project not found.")
    return p


@router.get("")
def list_sources(project_id: str) -> list[dict]:
    with db.connect() as conn:
        _project(conn, project_id)
        counts = {r[0]: r[1] for r in conn.execute("SELECT source_id, COUNT(*) FROM passages WHERE project_id=? GROUP BY source_id", (project_id,))}
        rows = fill_word_counts(conn, [dict(r) for r in conn.execute("SELECT * FROM sources WHERE project_id=? ORDER BY CAST(SUBSTR(id,2) AS INTEGER)", (project_id,))])
        return [source_public(r, counts.get(r["id"], 0)) for r in rows]


@router.post("", status_code=201)
async def upload_sources(project_id: str, request: Request, files: list[UploadFile] = File(...)) -> dict:
    s = config.settings
    owner_id = auth.current_user_id(request)
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(413, f"Upload at most {MAX_FILES_PER_REQUEST} files at a time.")
    accepted: list[dict] = []
    rejected: list[dict] = []
    limit = s.max_file_mb * 1024 * 1024
    for f in files:
        name = safe_filename(f.filename or "document")
        try:
            detect_kind(name)
            data = await f.read(limit + 1)
            if len(data) > limit:
                raise ExtractionError(f"File exceeds the {s.max_file_mb} MB limit.")
            if not data:
                raise ExtractionError("File is empty.")
            sha = hashlib.sha256(data).hexdigest()
            with db.connect() as conn:
                _project(conn, project_id)
                n = conn.execute("SELECT COUNT(*) FROM sources WHERE project_id=?", (project_id,)).fetchone()[0]
                if n >= s.max_sources_per_project:
                    raise ExtractionError(f"This project already has the maximum of {s.max_sources_per_project} sources.")
                if s.team_workspace:  # one storage quota for the whole team workspace
                    used = conn.execute("SELECT COALESCE(SUM(size_bytes),0) FROM sources").fetchone()[0]
                    if used + len(data) > s.max_storage_mb_per_user * 1024 * 1024:
                        raise ExtractionError(f"The team's {s.max_storage_mb_per_user} MB document storage is full. Ask the workspace administrator.")
                elif s.friends_mode:  # per-user storage quota across all of the friend's projects
                    used = conn.execute(
                        "SELECT COALESCE(SUM(size_bytes),0) FROM sources WHERE project_id IN (SELECT id FROM projects WHERE owner_id=?)", (owner_id,)
                    ).fetchone()[0]
                    if used + len(data) > s.max_storage_mb_per_user * 1024 * 1024:
                        raise ExtractionError(f"Your {s.max_storage_mb_per_user} MB document storage in the demo is full.")
                dup = conn.execute("SELECT id FROM sources WHERE project_id=? AND sha256=?", (project_id, sha)).fetchone()
                if dup:
                    raise ExtractionError(f"Identical file already uploaded as {dup['id']}.")
            ex = extract(data, name)
            near = _near_duplicates(project_id, [p.text for p in ex.passages])
            if near:
                ex.warnings.append("Near-duplicate of " + ", ".join(f"{sid} ({pct}% of wording shared)" for sid, pct in near)
                                   + ": probably the same report or a republished copy. It counts as one independent source; set its origin if it is.")
            words = sum(count_words(p.text) for p in ex.passages)
            with db.connect() as conn:
                have = sum(r["word_count"] for r in fill_word_counts(conn, [dict(x) for x in conn.execute("SELECT * FROM sources WHERE project_id=?", (project_id,))]))
            if have + words > s.max_project_words:
                raise ExtractionError(
                    f"This document has {words:,} extracted words; the project already holds {have:,} of its {s.max_project_words:,}-word limit. "
                    "Nothing was stored. Start a separate project for more documents."
                )
        except ExtractionError as e:
            rejected.append({"filename": name, "error": str(e)})
            continue
        finally:
            await f.close()

        with db.connect() as conn:
            seq = conn.execute("SELECT source_seq FROM projects WHERE id=?", (project_id,)).fetchone()[0] + 1
            conn.execute("UPDATE projects SET source_seq=?, updated_at=? WHERE id=?", (seq, db.now_iso(), project_id))
            sid = f"D{seq}"
            # Stored under a server-generated name; the uploaded filename is never used as a path.
            stored = f"{sid}.{ex.kind}"
            folder = s.upload_dir / project_id
            folder.mkdir(parents=True, exist_ok=True)
            (folder / stored).write_bytes(data)
            conn.execute(
                """INSERT INTO sources (pk, id, project_id, filename, stored_name, kind, title, publisher, type, date, reliability, region,
                   size_bytes, sha256, pages, char_count, status, warnings, added_at, word_count) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (f"{project_id}:{sid}", sid, project_id, name, stored, ex.kind, ex.title, "", "Document", ex.date, "Unrated", "",
                 len(data), sha, ex.pages, ex.char_count, ex.status, db.dumps(ex.warnings), db.now_iso(), words),
            )
            for i, p in enumerate(ex.passages, start=1):
                conn.execute(
                    "INSERT INTO passages (id, project_id, source_id, seq, page, section, location, text) VALUES (?,?,?,?,?,?,?,?)",
                    (f"{sid}-{i}", project_id, sid, i, p.page, p.section, p.location, p.text),
                )
            row = dict(conn.execute("SELECT * FROM sources WHERE project_id=? AND id=?", (project_id, sid)).fetchone())
            accepted.append(source_public(row, len(ex.passages)))
    return {"accepted": accepted, "rejected": rejected}


NEAR_DUPLICATE_DOC = 0.6


def _near_duplicates(project_id: str, texts: list[str]) -> list[tuple[str, int]]:
    """Existing documents of the project whose wording largely overlaps the new one (estimated from 5-word sequences)."""
    from app import retrieval

    new = retrieval.doc_sketch(texts)
    if len(new) < 20:
        return []
    out = []
    with db.connect() as conn:
        for (sid,) in conn.execute("SELECT id FROM sources WHERE project_id=? ORDER BY CAST(SUBSTR(id,2) AS INTEGER)", (project_id,)).fetchall():
            old = retrieval.doc_sketch([r[0] for r in conn.execute("SELECT text FROM passages WHERE project_id=? AND source_id=?", (project_id, sid))])
            sim = retrieval.sketch_similarity(new, old)
            if sim >= NEAR_DUPLICATE_DOC:
                out.append((sid, round(100 * sim)))
    return out


@router.get("/{source_id}")
def get_source(project_id: str, source_id: str) -> dict:
    with db.connect() as conn:
        r = db.row(conn.execute("SELECT * FROM sources WHERE project_id=? AND id=?", (project_id, source_id)).fetchone())
        if not r:
            raise HTTPException(404, "Source not found.")
        passages = [dict(p) for p in conn.execute(
            "SELECT id, seq, page, section, location, text FROM passages WHERE project_id=? AND source_id=? ORDER BY seq", (project_id, source_id))]
        return {**source_public(fill_word_counts(conn, [r])[0], len(passages)), "passages": passages}


@router.patch("/{source_id}")
def update_source(project_id: str, source_id: str, body: SourcePatch) -> dict:
    with db.connect() as conn:
        data = body.model_dump(exclude_none=True)
        for k, v in data.items():
            conn.execute(f"UPDATE sources SET {k}=? WHERE project_id=? AND id=?", (str(v).strip(), project_id, source_id))
        r = db.row(conn.execute("SELECT * FROM sources WHERE project_id=? AND id=?", (project_id, source_id)).fetchone())
        if not r:
            raise HTTPException(404, "Source not found.")
        n = conn.execute("SELECT COUNT(*) FROM passages WHERE project_id=? AND source_id=?", (project_id, source_id)).fetchone()[0]
        return source_public(fill_word_counts(conn, [r])[0], n)


@router.delete("/{source_id}", status_code=204)
def delete_source(project_id: str, source_id: str, request: Request) -> None:
    with db.connect() as conn:
        r = db.row(conn.execute("SELECT * FROM sources WHERE project_id=? AND id=?", (project_id, source_id)).fetchone())
        if not r:
            raise HTTPException(404, "Source not found.")
        archive.archive_source(conn, project_id, source_id, auth.display_name(getattr(request.state, "user", None)))
        conn.execute("DELETE FROM passages WHERE project_id=? AND source_id=?", (project_id, source_id))
        conn.execute("DELETE FROM sources WHERE project_id=? AND id=?", (project_id, source_id))
        conn.execute("UPDATE projects SET updated_at=? WHERE id=?", (db.now_iso(), project_id))
    path = (config.settings.upload_dir / project_id / r["stored_name"]).resolve()
    if path.is_relative_to(config.settings.upload_dir.resolve()):
        path.unlink(missing_ok=True)
