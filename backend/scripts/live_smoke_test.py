"""Controlled first live test of Meridian with Claude Haiku 5.5.

Uses the three short synthetic sample documents in backend/samples (fictional companies):
  - nordic-heat-pump-review-2025.pdf   (market review)
  - thermira-q4-2024-call-notes.docx   (company call notes)
  - german-homeowner-survey-2025.md    (consumer survey)
They contain a deliberate potential contradiction (Kaldvik priced "about 10% below" Thermira in the review
vs "at parity" in the call notes) and a scope trap that must NOT be reported as a contradiction
(Sweden installations +12% vs Germany -46%: different markets).

Talks to a running backend over HTTP (default http://127.0.0.1:8000).

    .venv/bin/python scripts/live_smoke_test.py            # dry run: creates the project, uploads, prints the estimate. No paid request.
    .venv/bin/python scripts/live_smoke_test.py --exact    # also asks Anthropic's free token count for the exact maximum
    .venv/bin/python scripts/live_smoke_test.py --confirm --max-usd 0.0125
        # sends ONE paid request, only if the exact maximum is at or below the approved --max-usd

The analyst review and the Executive Brief are then completed by a person in the UI.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
DOCS = ("nordic-heat-pump-review-2025.pdf", "thermira-q4-2024-call-notes.docx", "german-homeowner-survey-2025.md")
PROJECT = "Live test · Nordic heat pumps"
QUESTION = "How is competition in Nordic and German heat pumps changing, and what does it mean for Thermira?"


def call(base: str, method: str, path: str, body: dict | None = None, raw: bytes | None = None, ctype: str | None = None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", ctype or "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode()
            return r.status, (json.loads(text) if text else None)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def upload(base: str, pid: str) -> list[str]:
    boundary = uuid.uuid4().hex
    parts = []
    for name in DOCS:
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
            + (SAMPLES / name).read_bytes() + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    status, res = call(base, "POST", f"/api/projects/{pid}/sources", raw=b"".join(parts), ctype=f"multipart/form-data; boundary={boundary}")
    if status != 201 or len(res["accepted"]) != 3:
        sys.exit(f"Upload failed: {status} {res}")
    return [s["id"] for s in res["accepted"]]


def check(label: str, ok: bool, detail: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{(' — ' + detail) if detail else ''}")
    return ok


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--confirm", action="store_true", help="send the paid request")
    ap.add_argument("--exact", action="store_true", help="get the exact maximum from Anthropic's free token count")
    ap.add_argument("--max-usd", type=float, help="approved maximum cost; required with --confirm")
    a = ap.parse_args()
    base = a.base

    status, cfg = call(base, "GET", "/api/config")
    if status != 200:
        sys.exit("Backend not reachable. Start it first.")
    print(f"Model: {cfg['defaultModel']} · AI configured: {cfg['aiConfigured']} · budget ${cfg['budget']['budgetUsd']:.2f}")

    # Reuse the test project from an earlier dry run, so the paid run analyses exactly what was estimated.
    _, existing = call(base, "GET", "/api/projects")
    prev = next((p for p in existing if p["name"] == PROJECT and p["sourceCount"] == 3), None)
    if prev:
        pid = prev["id"]
        _, srcs = call(base, "GET", f"/api/projects/{pid}/sources")
        ids = [s["id"] for s in srcs]
        print(f"Project {pid}: reusing sources {', '.join(ids)}")
    else:
        _, proj = call(base, "POST", "/api/projects", {"name": PROJECT, "owner": "Analyst", "question": QUESTION})
        pid = proj["id"]
        ids = upload(base, pid)
        print(f"Project {pid}: uploaded {', '.join(ids)}")

    if a.confirm and a.max_usd is None:
        sys.exit("--confirm requires --max-usd <approved amount>. No request was sent.")
    exact = a.exact or a.confirm
    status, est = call(base, "POST", f"/api/projects/{pid}/analysis/estimate", {"question": QUESTION, "sourceIds": ids, "exact": exact})
    if status != 200:
        sys.exit(f"Estimate failed: {status} {est.get('detail')}. No paid request was sent.")
    print(f"Local estimate: ~{est['promptTokens']:,} prompt tokens (conservative) · maximum ${est['maxCostUsd']:.6f} · remaining budget ${est['remainingBudgetUsd']:.6f}")
    if exact:
        print(f"Exact (Anthropic token count, free): {est['exactPromptTokens']:,} prompt tokens · maximum ${est['exactMaxCostUsd']:.6f}")
    for w in est["warnings"]:
        print("  warning:", w)
    if not a.confirm:
        print("\nDry run only. No paid request was sent. Re-run with --confirm --max-usd <amount> to send one paid request.")
        return
    if not cfg["aiConfigured"]:
        sys.exit("ANTHROPIC_API_KEY is not configured in backend/.env.")
    if est["exactMaxCostUsd"] > a.max_usd:
        sys.exit(f"Exact maximum ${est['exactMaxCostUsd']:.6f} is above the approved ${a.max_usd:.6f}. No paid request was sent.")

    # The approved amount is sent as the hard ceiling; the backend re-checks the exact maximum before sending.
    status, res = call(base, "POST", f"/api/projects/{pid}/analysis",
                       {"question": QUESTION, "questionId": "RQ1", "sourceIds": ids, "confirmedMaxCostUsd": a.max_usd})
    if status != 202:
        sys.exit(f"Refused: {status} {res.get('detail')}")
    run_id = res["run"]["id"]
    while True:
        _, run = call(base, "GET", f"/api/runs/{run_id}")
        if run["status"] in ("completed", "failed"):
            break
        print(f"  … {run['stage']}")
        time.sleep(3)
    u = run["usage"]
    print(f"\nRun {run['label']} {run['status']} in {(run['durationMs'] or 0) / 1000:.1f}s · counted prompt {u.get('countedInputTokens')} tokens · "
          f"{u['inputTokens']:,} in / {u['outputTokens']:,} out · ≈ ${u['costUsd']:.4f} (from reported tokens)")
    if run["status"] != "completed":
        sys.exit(f"Failed: {run['errorKind']}: {run['error']}")

    _, view = call(base, "GET", f"/api/projects/{pid}")
    v = view["analysis"]["validation"]
    excerpts = {e["id"]: e for s in view["sources"] for e in s["excerpts"]}
    print("\nChecks")
    results = [
        check("1. relevant evidence extracted (verified quotations)", v["citations"]["valid"] >= 5,
              f"{v['citations']['valid']} of {v['citations']['total']} quotations matched, {v['citations']['rejected']} rejected"),
        check("2. cross-document connections", len(view["connections"]) >= 1, f"{len(view['connections'])} connections"),
    ]
    price = [x for x in view["contradictions"] if "kaldvik" in (x["title"] + x["claimA"]["text"] + x["claimB"]["text"]).lower()]
    results.append(check("3. deliberate Kaldvik price contradiction identified", bool(price),
                         f"{price[0]['title']} ({price[0].get('comparability')})" if price else "not found"))
    scope = [x for x in view["contradictions"]
             if ("sweden" in (x["claimA"]["text"] + x["claimB"]["text"]).lower() and "german" in (x["claimA"]["text"] + x["claimB"]["text"]).lower())]
    results.append(check("   Sweden vs Germany NOT reported as a contradiction", not scope))
    supported = [f for f in view["findings"] if f.get("evidenceStatus") in ("validated", "partial")]
    results.append(check("4. source-supported findings", len(supported) >= 3, f"{len(supported)} of {len(view['findings'])} findings have matched supporting quotes"))
    results.append(check("5. canvas data populated", bool(view["findings"]) and all(
        all(link["excerptId"] in excerpts for link in f["evidence"]) for f in view["findings"]), "every evidence link resolves to a source excerpt"))
    print("  [TODO] 6. analyst review + Executive Brief: open http://localhost:5173, select this project, verify findings in Evidence Review, then export the Brief.")
    print(f"\n{sum(results)}/{len(results)} automated checks passed. Quotation matching shows the words appear in the source; it does not prove the claims are true.")


if __name__ == "__main__":
    main()
