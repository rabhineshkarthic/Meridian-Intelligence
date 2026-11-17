"""Backups of Meridian Intelligence's data, local only: databases (online backup), uploads and archives, with a checksum manifest.

  backup   [--dest DIR] [--keep N]   both apps' data (local workspace and team app) into DIR/marketradar-<UTC time>/
  verify   DIR                       checksums and SQLite integrity of one backup
  restore-test DIR                   restore into a temporary folder and read every project with Meridian Intelligence's code

Default destination: backend/backups/auto (on this machine). For a copy on another device, pass --dest to a mounted
external or network drive; see docs/OPERATIONS.md. Nothing is uploaded anywhere by this script.
Usage (from backend/): .venv/bin/python scripts/backup.py backup | verify <dir> | restore-test <dir>
"""
import argparse
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("MERIDIAN_DATA_DIR", str(BACKEND / "data"))
os.environ["MERIDIAN_PEER_LEDGER"] = ""

from app import ops  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("cmd", choices=("backup", "verify", "restore-test"))
ap.add_argument("dir", nargs="?")
ap.add_argument("--dest", default=str(BACKEND / "backups" / "auto"))
ap.add_argument("--keep", type=int, default=14)
a = ap.parse_args()
if a.cmd == "backup":
    out = ops.backup({"local": BACKEND / "data", "team": BACKEND / "friends_data"}, Path(a.dest), a.keep)
    v = ops.verify(out)
    print(json.dumps({"backup": str(out), **v}, indent=1))
    sys.exit(0 if v["ok"] else 1)
r = ops.verify(Path(a.dir)) if a.cmd == "verify" else ops.restore_test(Path(a.dir))
print(json.dumps(r, indent=1))
sys.exit(0 if r["ok"] else 1)
