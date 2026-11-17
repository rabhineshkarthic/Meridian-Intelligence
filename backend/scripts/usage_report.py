"""Cost and usage report, read-only, from both spending ledgers (local workspace and team app) and the workflow approvals.
Usage (from backend/): .venv/bin/python scripts/usage_report.py
"""
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
report = {"budgetUsd": 5.0}
total = 0.0
for name, db in (("local", BACKEND / "data" / "meridian.sqlite3"), ("team", BACKEND / "friends_data" / "meridian.sqlite3")):
    if not db.exists():
        continue
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    rows = [dict(r) for r in c.execute("SELECT * FROM spend_ledger")]
    by_month, by_status = defaultdict(float), defaultdict(float)
    for r in rows:
        amt = r["reserved_usd"] if r["status"] in ("reserved", "unverified") else r["amount_usd"]
        by_month[r["created_at"][:7]] += amt
        by_status[r["status"]] += amt
    runs = [dict(r) for r in c.execute("SELECT id, project_id, status, cost_usd, started_at FROM runs ORDER BY started_at")]
    committed = sum(by_status.values())
    total += committed
    report[name] = {"ledgerEntries": len(rows), "committedUsd": round(committed, 6), "byMonth": {k: round(v, 6) for k, v in sorted(by_month.items())},
                    "byStatus": {k: round(v, 6) for k, v in by_status.items()}, "runs": len(runs),
                    "runCostUsd": round(sum(r["cost_usd"] or 0 for r in runs), 6)}
    if "users" in {t[0] for t in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        report[name]["byMember"] = {r[0]: round(r[1], 6) for r in c.execute(
            "SELECT COALESCE(u.name, l.user_id, 'unattributed'), SUM(CASE WHEN l.status IN ('reserved','unverified') THEN l.reserved_usd ELSE l.amount_usd END) "
            "FROM spend_ledger l LEFT JOIN users u ON u.id = l.user_id GROUP BY 1")}
report["committedUsd"] = round(total, 6)
report["remainingUsd"] = round(5.0 - total, 6)
report["note"] = ("Costs are calculated by Meridian Intelligence from Anthropic-reported tokens at list prices (an estimate, not an invoice). "
                  "Requests whose billing was uncertain are counted at their maximum. Team spending is recorded in the team ledger; "
                  "the local app's ledger records the owner's runs.")
print(json.dumps(report, indent=1))
