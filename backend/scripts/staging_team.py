"""Staging copy of the team app's data, migration rehearsal and rollback checks. Never writes to the live team database.

  prepare   copy the live team database (SQLite online backup from a read-only connection) and its uploads into
            backend/staging_team/, keep an untouched pre-migration copy, and record a fingerprint of every table
  migrate   open the staging copy with the current code in team mode (applies the additive migrations) and verify that
            every pre-existing row is byte-for-byte unchanged and the new tables exist
  rollback  (a) restore the pre-migration copy into a scratch file and check it matches the live fingerprint;
            (b) open the migrated copy with an earlier code version (--old-code <backend dir>) and read every project
  invite    create a staging-only tester invite in the staging copy (prints the code; never touches live data)

Usage (from backend/):  .venv/bin/python scripts/staging_team.py prepare|migrate|rollback [--old-code DIR]|invite
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
LIVE = Path(os.environ.get("MERIDIAN_STAGING_SOURCE", BACKEND / "friends_data"))  # the live team data (read-only)
STAGE = BACKEND / "staging_team"
PRE = STAGE / "pre-migration.sqlite3"
DB = STAGE / "meridian.sqlite3"
FINGERPRINT = STAGE / "live-fingerprint.json"


def fingerprint(path: Path, tables: list[str] | None = None, columns: dict[str, list[str]] | None = None) -> dict:
    """Per table: row count and a hash of every row (given columns, or all), in primary-key/rowid order."""
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    out = {}
    names = tables or [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for t in names:
        cols = (columns or {}).get(t) or [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
        h = hashlib.sha256()
        n = 0
        order = "rowid" if not c.execute(f"SELECT 1 FROM pragma_table_info('{t}') WHERE pk>0").fetchone() else ",".join(
            r[1] for r in c.execute(f"PRAGMA table_info({t})") if r[5]) or "rowid"
        for row in c.execute(f"SELECT {','.join(cols)} FROM {t} ORDER BY {order}"):
            h.update(json.dumps(row, default=str).encode())
            n += 1
        out[t] = {"rows": n, "sha256": h.hexdigest(), "columns": cols}
    c.close()
    return out


def prepare() -> None:
    STAGE.mkdir(exist_ok=True)
    os.chmod(STAGE, 0o700)
    src = sqlite3.connect(f"file:{LIVE / 'meridian.sqlite3'}?mode=ro", uri=True)
    for target in (DB, PRE):
        if target.exists():
            target.unlink()
        dst = sqlite3.connect(target)
        src.backup(dst)
        dst.close()
        os.chmod(target, 0o600)
    src.close()
    if (STAGE / "uploads").exists():
        shutil.rmtree(STAGE / "uploads")
    if (LIVE / "uploads").exists():
        shutil.copytree(LIVE / "uploads", STAGE / "uploads")
    fp = fingerprint(PRE)
    FINGERPRINT.write_text(json.dumps(fp, indent=1))
    print(json.dumps({t: v["rows"] for t, v in fp.items()}, indent=1))
    print(f"Staging copy at {DB} (pre-migration copy at {PRE}). Live database opened read-only.")


def migrate() -> None:
    os.environ.update({"MERIDIAN_FRIENDS_MODE": "true", "MERIDIAN_DATA_DIR": str(STAGE), "MERIDIAN_PEER_LEDGER": "", "MERIDIAN_TEAM_WORKFLOW": "true",
                       "MERIDIAN_SPEND_LOCK": str(STAGE / "spend.lock"), "ANTHROPIC_API_KEY": ""})
    sys.path.insert(0, str(BACKEND))
    from app import config, db

    config.reload_settings()
    assert config.settings.db_path == DB, config.settings.db_path
    with db.connect() as conn:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    before = json.loads(FINGERPRINT.read_text())
    after = fingerprint(DB, list(before), {t: v["columns"] for t, v in before.items()})
    changed = [t for t in before if before[t]["sha256"] != after[t]["sha256"] or before[t]["rows"] != after[t]["rows"]]
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    cols = {t: [r[1] for r in c.execute(f"PRAGMA table_info({t})")] for t in ("runs", "sources")}
    report = {"integrity": integrity, "preexistingTablesChanged": changed, "newTables": sorted(tables - set(before)),
              "runs.outcome": "outcome" in cols["runs"], "sources.origin": "origin" in cols["sources"]}
    print(json.dumps(report, indent=1))
    if integrity != "ok" or changed or not {"run_tasks", "workflow_auth", "corrections"} <= tables:
        raise SystemExit("MIGRATION CHECK FAILED")
    print("Migration check passed: additive only, every pre-existing row unchanged.")


def rollback(old_code: str | None) -> None:
    scratch = STAGE / "rollback-restore.sqlite3"
    shutil.copyfile(PRE, scratch)
    before = json.loads(FINGERPRINT.read_text())
    restored = fingerprint(scratch, list(before), {t: v["columns"] for t, v in before.items()})
    same = all(before[t]["sha256"] == restored[t]["sha256"] for t in before)
    print(f"(a) Restore from the pre-migration copy matches the live fingerprint: {same}")
    scratch.unlink()
    if old_code:
        probe = (
            "import os, json; os.environ.update(MERIDIAN_FRIENDS_MODE='true', MERIDIAN_DATA_DIR=%r, MERIDIAN_PEER_LEDGER='', ANTHROPIC_API_KEY='');"
            "from app import config, db, view; config.reload_settings();"
            "cm = db.connect(); c = cm.__enter__();"
            "ps = [r['id'] for r in c.execute('SELECT id FROM projects')];"
            "out = {p: len((view.build_project(c, p) or {}).get('findings', [])) for p in ps};"
            "print(json.dumps(out))"
        ) % str(STAGE / "rollback-old-code")
        work = STAGE / "rollback-old-code"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir()
        shutil.copyfile(DB, work / "meridian.sqlite3")  # the migrated copy, opened by the earlier code
        r = subprocess.run([str(BACKEND / ".venv/bin/python"), "-c", probe], cwd=old_code, capture_output=True, text=True, timeout=300)
        print(f"(b) Earlier code ({old_code}) reading the migrated copy: exit {r.returncode}; findings per project {r.stdout.strip()[-300:]}")
        if r.returncode != 0:
            print(r.stderr[-1500:])
        shutil.rmtree(work)
        if not same or r.returncode != 0:
            raise SystemExit("ROLLBACK CHECK FAILED")
    elif not same:
        raise SystemExit("ROLLBACK CHECK FAILED")


def invite() -> None:
    os.environ.update({"MERIDIAN_FRIENDS_MODE": "true", "MERIDIAN_DATA_DIR": str(STAGE), "MERIDIAN_PEER_LEDGER": "", "ANTHROPIC_API_KEY": ""})
    sys.path.insert(0, str(BACKEND))
    from app import auth, config

    config.reload_settings()
    assert config.settings.db_path == DB
    print(auth.create_invite("staging-tester@example.invalid", "Staging Tester", days=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("prepare", "migrate", "rollback", "invite"))
    ap.add_argument("--old-code")
    a = ap.parse_args()
    {"prepare": prepare, "migrate": migrate, "invite": invite}.get(a.cmd, lambda: rollback(a.old_code))()
