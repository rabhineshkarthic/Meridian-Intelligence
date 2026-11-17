"""Data retention, dry run by default. Lists what a retention policy would remove; --apply removes only operational
records, never research (projects, documents, analyses, reviews, corrections or the spending ledger):
  - automatic backups beyond --keep-backups (backend/backups/auto)
  - expired sessions, used or expired sign-in challenges and sign-in events older than --days (team database)
Usage (from backend/): .venv/bin/python scripts/retention.py [--days 90] [--keep-backups 14] [--apply]
Run --apply against the team database only while its app is stopped, after a backup.
"""
import argparse
import json
import shutil
import sqlite3
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--days", type=int, default=90)
ap.add_argument("--keep-backups", type=int, default=14)
ap.add_argument("--apply", action="store_true")
ap.add_argument("--team-db", default=str(BACKEND / "friends_data" / "meridian.sqlite3"))
a = ap.parse_args()
plan = {}
auto = sorted(p for p in (BACKEND / "backups" / "auto").glob("marketradar-*") if p.is_dir())
old = auto[:-a.keep_backups] if a.keep_backups > 0 else []
plan["backupsToRemove"] = [p.name for p in old]
db = Path(a.team_db)
queries = {
    "expiredSessions": "FROM sessions WHERE expires_at < strftime('%Y-%m-%dT%H:%M:%S+00:00','now')",
    "oldSignInChallenges": f"FROM login_challenges WHERE (consumed_at IS NOT NULL OR expires_at < strftime('%Y-%m-%dT%H:%M:%S+00:00','now')) AND created_at < strftime('%Y-%m-%dT%H:%M:%S+00:00','now','-{a.days} days')",
    "oldAuthEvents": f"FROM auth_events WHERE at < strftime('%Y-%m-%dT%H:%M:%S+00:00','now','-{a.days} days')",
}
if db.exists():
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    plan.update({k: c.execute("SELECT COUNT(*) " + q).fetchone()[0] for k, q in queries.items()})
    c.close()
plan["mode"] = "apply" if a.apply else "dry run (nothing removed)"
if a.apply:
    for p in old:
        shutil.rmtree(p)
    if db.exists():
        c = sqlite3.connect(db)
        for q in queries.values():
            c.execute("DELETE " + q)
        c.commit()
        c.close()
print(json.dumps(plan, indent=1))
