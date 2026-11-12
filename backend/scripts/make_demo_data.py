"""Create the isolated database for the shared demo.

    .venv/bin/python scripts/make_demo_data.py            # creates backend/demo_data/meridian.sqlite3
    .venv/bin/python scripts/make_demo_data.py --reset    # rebuilds it (discards visitors' review decisions)

The original database is opened read-only and never written. Only projects whose documents are ALL Meridian's
bundled synthetic samples (matched by SHA-256 against backend/samples) are copied, with their documents' extracted
text and their previously generated AI runs. Nothing else is copied: no other project, no uploaded files, no
spending ledger, no analyst reviews, timings or evaluation notes. The demo database is created fresh rather than
copied, so no deleted data from the original can linger in it.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sqlite3
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

TABLES = ("projects", "questions", "sources", "passages", "runs", "evidence")
DEMO_NAME = "Nordic heat pumps · fictional demo"
DEMO_SHORT = "Nordic heat pumps (demo)"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(source: Path, dest_dir: Path) -> list[str]:
    """Writes dest_dir/meridian.sqlite3 and returns the copied project IDs."""
    source, dest_dir = source.resolve(), dest_dir.resolve()
    dest = dest_dir / "meridian.sqlite3"
    if dest == source or dest_dir == source.parent:
        raise SystemExit("The demo database must be in its own directory, not next to the original.")
    # Demo mode: this process never reads backend/.env.
    os.environ["MERIDIAN_DEMO_MODE"] = "true"
    os.environ["MERIDIAN_DATA_DIR"] = str(dest_dir)
    from app import config, db
    from app.view import sample_hashes

    config.reload_settings()
    with db.connect():  # creates the schema (with migrations) in the new, empty database
        pass

    samples = sample_hashes()
    ro = source.as_uri() + "?mode=ro"
    src = sqlite3.connect(ro, uri=True)
    keep = []
    for (pid,) in src.execute("SELECT id FROM projects ORDER BY created_at"):
        hashes = [h for (h,) in src.execute("SELECT sha256 FROM sources WHERE project_id=?", (pid,))]
        completed = src.execute("SELECT COUNT(*) FROM runs WHERE project_id=? AND status='completed'", (pid,)).fetchone()[0]
        if hashes and all(h in samples for h in hashes) and completed:
            keep.append(pid)
    src.close()
    if not keep:
        raise SystemExit("No project built only from the bundled synthetic samples was found. Nothing was copied.")

    conn = sqlite3.connect(dest.as_uri(), uri=True)
    conn.execute("ATTACH DATABASE ? AS src", (ro,))
    marks = ",".join("?" * len(keep))
    for t in TABLES:
        cols_src = {r[1] for r in conn.execute(f"PRAGMA src.table_info({t})")}
        cols = [r[1] for r in conn.execute(f"PRAGMA main.table_info({t})") if r[1] in cols_src]
        key = "id" if t == "projects" else "project_id"
        names = ",".join(cols)
        conn.execute(f"INSERT INTO main.{t} ({names}) SELECT {names} FROM src.{t} WHERE {key} IN ({marks})", keep)
    conn.execute("UPDATE projects SET name=?, short_name=? WHERE id=?", (DEMO_NAME, DEMO_SHORT, keep[0]))
    conn.commit()
    conn.execute("DETACH DATABASE src")
    conn.close()
    return keep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(BACKEND / "data" / "meridian.sqlite3"))
    ap.add_argument("--dest-dir", default=str(BACKEND / "demo_data"))
    ap.add_argument("--reset", action="store_true", help="replace an existing demo database")
    a = ap.parse_args()
    source, dest_dir = Path(a.source), Path(a.dest_dir)
    dest = dest_dir / "meridian.sqlite3"
    if dest.exists():
        if not a.reset:
            raise SystemExit(f"{dest} already exists. Use --reset to rebuild it.")
        for p in (dest, dest.with_name(dest.name + "-wal"), dest.with_name(dest.name + "-shm")):
            p.unlink(missing_ok=True)
    before = sha256(source)
    kept = build(source, dest_dir)
    after = sha256(source)
    if before != after:
        raise SystemExit("The original database changed while copying (it is in use). Run again.")
    print(f"Demo database: {dest}")
    print(f"Copied project(s): {', '.join(kept)} (synthetic samples only)")
    print(f"Original database unchanged: sha256 {after[:16]}…")


if __name__ == "__main__":
    main()
