"""Operational health summary, read-only: services answering, database integrity, stuck runs, uncertain billing,
budget headroom, disk space, last backup age and configuration warnings. Exit code 1 when something needs attention.
Usage (from backend/): .venv/bin/python scripts/healthcheck.py [--ports 8788,8001]
"""
import argparse
import json
import shutil
import sqlite3
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

ap = argparse.ArgumentParser()
ap.add_argument("--ports", default="8788,8001")
a = ap.parse_args()
out, attention = {}, []
for port in a.ports.split(","):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as r:
            out[f"port {port}"] = json.loads(r.read()).get("ok", False)
    except Exception as e:  # noqa: BLE001
        out[f"port {port}"] = f"not answering ({type(e).__name__})"
        attention.append(f"service on {port} not answering")
now = datetime.now(timezone.utc)
spent = 0.0
for name, db in (("local", BACKEND / "data" / "meridian.sqlite3"), ("team", BACKEND / "friends_data" / "meridian.sqlite3")):
    if not db.exists():
        continue
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    info = {"quick_check": c.execute("PRAGMA quick_check").fetchone()[0]}
    info["stuckRuns"] = [r[0] for r in c.execute("SELECT id FROM runs WHERE status IN ('queued','running') AND started_at < strftime('%Y-%m-%dT%H:%M:%S+00:00','now','-2 hours')")]
    info["uncertainTasks"] = c.execute("SELECT COUNT(*) FROM run_tasks WHERE status='uncertain'").fetchone()[0] if "run_tasks" in tables else 0
    info["unverifiedLedger"] = c.execute("SELECT COUNT(*) FROM spend_ledger WHERE status IN ('unverified','reserved')").fetchone()[0]
    s = c.execute("SELECT COALESCE(SUM(CASE WHEN status IN ('reserved','unverified') THEN reserved_usd ELSE amount_usd END),0) FROM spend_ledger").fetchone()[0]
    info["committedUsd"] = round(s, 6)
    spent += s
    out[name] = info
    if info["quick_check"] != "ok" or info["stuckRuns"]:
        attention.append(f"{name}: database or stuck runs need attention")
out["overallBudget"] = {"limitUsd": 5.0, "committedUsd": round(spent, 6), "remainingUsd": round(5.0 - spent, 6)}
if 5.0 - spent < 0.5:
    attention.append("less than $0.50 of the overall budget remains")
free = shutil.disk_usage(BACKEND).free / 1e9
out["diskFreeGB"] = round(free, 1)
if free < 5:
    attention.append("less than 5 GB free disk")
auto = sorted((BACKEND / "backups" / "auto").glob("marketradar-*"))
age = (now - datetime.strptime(auto[-1].name.split("-", 1)[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)).total_seconds() / 3600 if auto else None
out["lastAutomaticBackupHoursAgo"] = round(age, 1) if age is not None else None
if age is None or age > 26:
    attention.append("no automatic backup in the last 26 hours")
from app import ops  # noqa: E402

out["configuration"] = ops.validate_config()
out["attention"] = attention
print(json.dumps(out, indent=1))
sys.exit(1 if attention else 0)
