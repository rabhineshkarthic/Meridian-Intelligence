"""Owner administration for the invite-only friends app. Runs locally only; none of this is reachable over HTTP.

    .venv/bin/python scripts/friends_admin.py init
    .venv/bin/python scripts/friends_admin.py invite friend@example.com --name "Alex" --url https://….trycloudflare.com   # prints a one-time-shown personal link
    .venv/bin/python scripts/friends_admin.py invite friend@example.com --until "2026-12-25 23:59:59"                    # exact expiry (Europe/Berlin unless --timezone)
    .venv/bin/python scripts/friends_admin.py list
    .venv/bin/python scripts/friends_admin.py revoke friend@example.com
    .venv/bin/python scripts/friends_admin.py status

Data lives in backend/friends_data (override with MERIDIAN_DATA_DIR), never in backend/data.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ["MERIDIAN_FRIENDS_MODE"] = "true"
os.environ.pop("MERIDIAN_DEMO_MODE", None)
os.environ.setdefault("MERIDIAN_DATA_DIR", str(BACKEND / "friends_data"))

from app import auth, budget, config, db  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    inv = sub.add_parser("invite")
    inv.add_argument("email")
    inv.add_argument("--name", default="")
    inv.add_argument("--days", type=int, default=14)
    inv.add_argument("--until", default="", help='exact expiry, e.g. "2026-12-25 23:59:59" (replaces --days)')
    inv.add_argument("--timezone", default="Europe/Berlin", help="time zone of --until")
    inv.add_argument("--url", default="", help="the tunnel URL, to print the complete personal link")
    sub.add_parser("list")
    rv = sub.add_parser("revoke")
    rv.add_argument("email")
    sub.add_parser("status")
    a = ap.parse_args()
    s = config.settings

    with db.connect():  # creates the friends database and schema if needed
        pass
    if a.cmd == "init":
        print(f"Friends database ready: {s.db_path}")
    elif a.cmd == "invite":
        until = datetime.fromisoformat(a.until).replace(tzinfo=ZoneInfo(a.timezone)) if a.until else None
        code = auth.create_invite(a.email, a.name, a.days, until)
        valid = f"valid until {until:%Y-%m-%d %H:%M:%S} {a.timezone} = {until.astimezone(ZoneInfo('UTC')):%Y-%m-%d %H:%M:%S} UTC" if until else f"valid {a.days} days"
        print(f"Invite for {auth.normalise_email(a.email)} ({valid}). Shown once; only its hash is stored.\n")
        print(f"  Code: {code}")
        print(f"  Link: {a.url.rstrip('/') if a.url else '<tunnel URL>'}/i/{code}\n")
        print("Send it privately to that person only, and add the same address to the tunnel's --allowed-mail list.")
    elif a.cmd == "revoke":
        print("Revoked: invites and sessions ended." if auth.revoke_user(a.email) else "No such user.")
    elif a.cmd == "list":
        with db.connect() as conn:
            users = conn.execute("SELECT * FROM users ORDER BY created_at").fetchall()
            for u in users:
                c = budget.allowance_counts(conn, u["id"])
                spent = conn.execute(
                    "SELECT COALESCE(SUM(CASE WHEN status='recorded' THEN amount_usd WHEN status IN ('reserved','unverified') THEN reserved_usd END),0) "
                    "FROM spend_ledger WHERE user_id=?", (u["id"],)).fetchone()[0]
                sessions = conn.execute("SELECT COUNT(*) FROM sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at > ?",
                                        (u["id"], db.now_iso())).fetchone()[0]
                projects = conn.execute("SELECT COUNT(*) FROM projects WHERE owner_id=?", (u["id"],)).fetchone()[0]
                state = "DISABLED" if u["disabled_at"] else "active"
                print(f"{u['email']:<36} {state:<8} analyses {c['limit'] - c['remaining']}/{c['limit']} used "
                      f"(refunded {c['refunded']})  ${spent:.4f}  projects {projects}  sessions {sessions}")
            if not users:
                print("No invited users yet.")
    elif a.cmd == "status":
        with db.connect() as conn:
            c = budget._committed(conn)
            own = budget._total(c)
            peer = budget.peer_committed_usd()
        print(f"Friends app spending: ${own:.6f} of the ${s.shared_budget_usd:.2f} shared budget "
              f"(recorded ${c['recorded']:.6f}, reserved ${c['reserved']:.6f}, unverified ${c['unverified']:.6f})")
        print(f"Your local app spending: ${peer:.6f}. Overall: ${own + peer:.6f} of ${s.budget_usd:.2f}")
        print(f"Limits: {s.analyses_per_user} analyses per person, ${s.max_cost_per_analysis_usd:.2f} per analysis, {s.default_model}, retries {s.max_retries}")


if __name__ == "__main__":
    main()
