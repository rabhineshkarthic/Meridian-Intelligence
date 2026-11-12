"""Copy one research project from another Meridian database into the team workspace, exactly and verifiably.

    .venv/bin/python scripts/migrate_to_team.py --project p_e45fecead8 --owner-email you@example.com            # dry run
    .venv/bin/python scripts/migrate_to_team.py --project p_e45fecead8 --owner-email you@example.com --apply    # copy
    .venv/bin/python scripts/migrate_to_team.py --undo imp_xxxxxxxxxx                                          # reverse

Defaults: from backend/data (the local app) to backend/friends_data (the team workspace); override with --source-dir and
--target-dir. What it does:

- copies the project, its questions, documents, extracted passages, analysis runs (with saved raw responses), evidence,
  review and contradiction decisions, timings and evaluations, with their original IDs; refuses if any ID already exists;
- copies the uploaded files after checking each against its recorded SHA-256;
- never copies spending or allowance records: the analyses keep their historical cost, the original spending stays in
  the source ledger (still counted by the overall safeguard) and nothing counts against the team budget or anyone's
  allowance;
- backs up both databases and the project's files first, writes everything in one transaction, then rebuilds every
  completed dossier from both databases and requires them to be identical. The source database is only read.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

TABLES = ("projects", "questions", "sources", "passages", "runs", "evidence", "reviews", "contradiction_reviews", "timings", "evaluations")
NOT_COPIED = ("spend_ledger", "analysis_allowance")


def _args():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project")
    ap.add_argument("--owner-email")
    ap.add_argument("--source-dir", default=str(BACKEND / "data"))
    ap.add_argument("--target-dir", default=str(BACKEND / "friends_data"))
    ap.add_argument("--backup-dir", default=str(BACKEND / "backups"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--undo")
    ap.add_argument("--force", action="store_true", help="undo even if the team added runs or decisions to the project since")
    return ap.parse_args()


a = _args()
os.environ["MERIDIAN_FRIENDS_MODE"] = "true"
os.environ.pop("MERIDIAN_DEMO_MODE", None)
os.environ["MERIDIAN_DATA_DIR"] = str(Path(a.target_dir).resolve())

from app import archive, config, db  # noqa: E402
from app.view import build_project, count_words  # noqa: E402


def _where(table: str) -> str:
    return "id=?" if table == "projects" else "project_id=?"


def _columns(conn, table: str) -> list[tuple[str, str, int]]:
    return [(r[1], (r[2] or "").upper(), r[5]) for r in conn.execute(f"PRAGMA table_info({table})")]


def _key(conn, table: str) -> list[str]:
    return [n for n, _, pk in _columns(conn, table) if pk]


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _backup_db(src: Path, dst: Path) -> None:
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    s.backup(d)
    d.close()
    s.close()
    if sqlite3.connect(dst).execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise SystemExit(f"Backup of {src} failed its integrity check. Nothing was changed.")


def _comparable(view: dict) -> str:
    return json.dumps(view, sort_keys=True, ensure_ascii=False)


def plan(src_conn, tgt_conn, pid: str) -> dict:
    p = src_conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not p:
        raise SystemExit(f"Project {pid} is not in the source database.")
    rows, problems = {}, []
    for t in TABLES:
        rows[t] = [dict(r) for r in src_conn.execute(f"SELECT * FROM {t} WHERE {_where(t)}", (pid,))]
        key = _key(tgt_conn, t)
        auto = [n for n, typ, pk in _columns(tgt_conn, t) if pk and typ == "INTEGER"]
        if auto:
            continue  # rows get new integer ids; nothing can collide
        for r in rows[t]:
            if tgt_conn.execute(f"SELECT 1 FROM {t} WHERE {' AND '.join(f'{k}=?' for k in key)}", [r[k] for k in key]).fetchone():
                problems.append(f"{t} {[r[k] for k in key]} already exists in the team workspace")
    files = []
    for s in rows["sources"]:
        f = Path(a.source_dir) / "uploads" / pid / s["stored_name"]
        if not f.exists():
            problems.append(f"file missing for {s['id']}: {f}")
            continue
        sha = _sha(f)
        if sha != s["sha256"]:
            problems.append(f"file for {s['id']} does not match its recorded SHA-256")
        files.append({"source": s["id"], "name": s["stored_name"], "bytes": f.stat().st_size, "sha256": sha})
    spend = src_conn.execute("SELECT COUNT(*), COALESCE(SUM(amount_usd),0) FROM spend_ledger WHERE project_id=?", (pid,)).fetchone()
    return {"project": dict(p), "rows": rows, "files": files, "problems": problems, "spendRows": spend[0], "spendUsd": spend[1]}


def report(pl: dict) -> None:
    p = pl["project"]
    print(f"Project {p['id']}: {p['name']}")
    for t in TABLES:
        print(f"  {t:<22} {len(pl['rows'][t]):>6} rows")
    print(f"  files                  {len(pl['files']):>6} ({sum(f['bytes'] for f in pl['files']) / 1e6:.1f} MB, SHA-256 checked)")
    for r in pl["rows"]["runs"]:
        sel = json.loads(r["source_ids"])
        print(f"  run R{r['seq']} {r['status']} {r['provider']} {r['model']}: analysed {len(sel)} documents {sel}, cost ${r['cost_usd']:.4f}")
    print(f"  NOT copied: {pl['spendRows']} spending record(s) (${pl['spendUsd']:.4f}) stay in the source ledger; no allowance is used.")
    for x in pl["problems"]:
        print("  PROBLEM:", x)


def apply(pl: dict, owner: dict, src_conn) -> str:
    pid = pl["project"]["id"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bdir = Path(a.backup_dir) / f"migration-{pid}-{stamp}"
    bdir.mkdir(parents=True)
    _backup_db(Path(a.source_dir) / "meridian.sqlite3", bdir / "source-meridian.sqlite3")
    _backup_db(config.settings.db_path, bdir / "team-meridian.sqlite3")
    print(f"Backups (integrity checked): {bdir}")

    staging = config.settings.upload_dir / f".import-{pid}"
    final = config.settings.upload_dir / pid
    if final.exists():
        raise SystemExit(f"{final} already exists. Nothing was changed.")
    staging.mkdir(parents=True)
    try:
        for f in pl["files"]:
            shutil.copy2(Path(a.source_dir) / "uploads" / pid / f["name"], staging / f["name"])
            if _sha(staging / f["name"]) != f["sha256"]:
                raise RuntimeError(f"copy of {f['name']} does not match")
        import_id = f"imp_{uuid.uuid4().hex[:10]}"
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            manifest = {}
            for t in TABLES:
                cols = _columns(conn, t)
                names = [n for n, typ, pk in cols if not (pk and typ == "INTEGER")]
                manifest[t] = len(pl["rows"][t])
                for r in pl["rows"][t]:
                    row = dict(r)
                    if t == "projects":
                        row["owner_id"] = owner["id"]
                    if t == "sources" and row.get("word_count") is None:
                        row["word_count"] = sum(count_words(x[0]) for x in src_conn.execute(
                            "SELECT text FROM passages WHERE project_id=? AND source_id=?", (pid, row["id"])))
                    use = [n for n in names if n in row]
                    conn.execute(f"INSERT INTO {t} ({', '.join(use)}) VALUES ({', '.join('?' * len(use))})", [row[n] for n in use])
            manifest["files"] = pl["files"]
            conn.execute(
                "INSERT INTO imports (id, project_id, source_db, imported_by, manifest, imported_at) VALUES (?,?,?,?,?,?)",
                (import_id, pid, str(Path(a.source_dir).resolve()), owner["email"], json.dumps(manifest), db.now_iso()),
            )
        staging.rename(final)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return import_id


def verify(src_conn, pid: str) -> list[str]:
    """Every completed dossier (and the latest view) must be identical in both databases."""
    errors = []
    with db.connect() as tgt:
        runs = [r["id"] for r in src_conn.execute("SELECT id FROM runs WHERE project_id=? AND status='completed'", (pid,))]
        for run_id in [None, *runs]:
            a_view, b_view = build_project(src_conn, pid, run_id), build_project(tgt, pid, run_id)
            if _comparable(a_view) != _comparable(b_view):
                errors.append(f"dossier differs for {'latest' if run_id is None else run_id}")
        for t in ("evidence", "reviews", "contradiction_reviews", "passages"):
            n_src = src_conn.execute(f"SELECT COUNT(*) FROM {t} WHERE project_id=?", (pid,)).fetchone()[0]
            n_tgt = tgt.execute(f"SELECT COUNT(*) FROM {t} WHERE project_id=?", (pid,)).fetchone()[0]
            if n_src != n_tgt:
                errors.append(f"{t}: {n_src} rows in the source, {n_tgt} in the team workspace")
        for f in tgt.execute("SELECT stored_name, sha256 FROM sources WHERE project_id=?", (pid,)):
            path = config.settings.upload_dir / pid / f["stored_name"]
            if not path.exists() or _sha(path) != f["sha256"]:
                errors.append(f"file {f['stored_name']} missing or altered")
        if tgt.execute("SELECT COUNT(*) FROM spend_ledger WHERE project_id=?", (pid,)).fetchone()[0]:
            errors.append("spending rows were created for the imported project")
    return errors


def undo(import_id: str) -> None:
    with db.connect() as conn:
        imp = conn.execute("SELECT * FROM imports WHERE id=?", (import_id,)).fetchone()
        if not imp:
            raise SystemExit(f"No import {import_id}.")
        pid = imp["project_id"]
        manifest = json.loads(imp["manifest"])
        grown = [t for t in ("runs", "reviews", "contradiction_reviews", "sources", "evaluations")
                 if conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {_where(t)}", (pid,)).fetchone()[0] > manifest.get(t, 0)]
        if grown and not a.force:
            raise SystemExit(f"The team added {', '.join(grown)} to this project since the import. Undo would remove that work; "
                             "rerun with --force to remove it anyway (an archive copy is kept). Nothing was changed.")
        where = archive.archive_project(conn, pid, f"undo {import_id}")
        conn.execute("BEGIN IMMEDIATE")
        for t in reversed(TABLES):
            conn.execute(f"DELETE FROM {t} WHERE {_where(t)}", (pid,))
        conn.execute("DELETE FROM imports WHERE id=?", (import_id,))
    shutil.rmtree(config.settings.upload_dir / pid, ignore_errors=True)
    print(f"Import {import_id} reversed. Archive copy: {where}")


def main() -> None:
    if a.undo:
        return undo(a.undo)
    if not (a.project and a.owner_email):
        raise SystemExit("Give --project and --owner-email (or --undo IMPORT_ID).")
    src_path = Path(a.source_dir) / "meridian.sqlite3"
    src_conn = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    src_conn.row_factory = sqlite3.Row
    with db.connect() as tgt:
        owner = tgt.execute("SELECT * FROM users WHERE email=?", (a.owner_email.strip().lower(),)).fetchone()
        if not owner:
            raise SystemExit(f"{a.owner_email} is not a member of the team workspace.")
        pl = plan(src_conn, tgt, a.project)
    report(pl)
    if pl["problems"]:
        raise SystemExit("Refused: fix the problems above. Nothing was changed.")
    if not a.apply:
        print("\nDry run only. Rerun with --apply to copy.")
        return
    import_id = apply(pl, dict(owner), src_conn)
    errors = verify(src_conn, a.project)
    if errors:
        print("VERIFICATION FAILED:", *errors, sep="\n  ")
        print(f"Reverse it with: --undo {import_id}")
        raise SystemExit(1)
    print(f"\nImported as {import_id}. Verified: every dossier identical, files intact, no spending or allowance used.")


if __name__ == "__main__":
    main()
