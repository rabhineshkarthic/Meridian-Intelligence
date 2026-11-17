"""Local spending safeguard and cost estimation.

This is an application-level safeguard, not an Anthropic billing cap: it only
counts requests made by this Meridian Intelligence backend, using list prices and the token
counts Anthropic reports. Set a spend limit in the Anthropic Console as well.

Rules (fail closed):
- Before a paid request, the maximum possible cost is reserved against the budget.
  A request whose maximum would exceed the remaining budget is refused.
- After a response, the reservation is replaced by the cost calculated from the
  token usage Anthropic reported.
- If the request may have been processed but no usage was returned (timeout,
  dropped connection, server error), the full reservation stays counted.
- A reservation is released only when the request was certainly not processed
  (rejected key, invalid request, rate limit, or Meridian Intelligence stopped before sending it).
- The overall budget covers every Meridian Intelligence process on this machine: the local app and the invite-only friends app
  each count the other's ledger (read-only) and take the same lock file before reserving.
- Friends mode also enforces the shared friends budget and each user's analysis allowance in the same transaction.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import math
import sqlite3
import threading
import uuid

from app import config, db

# Conservative local token estimate: about 2 characters per token. Anthropic's current tokenizer averages
# roughly 2.5 characters per token on English prose (1M tokens ≈ 2.5M characters), so this overestimates
# typical text. The exact count is taken from Anthropic's free token-counting endpoint before any paid request.
CHARS_PER_TOKEN = 2.0
# Allowance for the structured-output instructions the API adds around the JSON schema.
FORMAT_OVERHEAD_TOKENS = 1500

_lock = threading.Lock()


class BudgetError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def estimate_prompt_tokens(system: str, documents_xml: str, task: str, schema: dict) -> int:
    return estimate_tokens(system) + estimate_tokens(documents_xml) + estimate_tokens(task) + estimate_tokens(json.dumps(schema)) + FORMAT_OVERHEAD_TOKENS


def max_cost_usd(model_id: str, prompt_tokens: int, max_output_tokens: int | None = None) -> dict:
    """Worst case for one analysis: every prompt token billed (as a cache write when caching is on) and the
    response running to the output limit, multiplied by the number of attempts allowed."""
    s = config.settings
    m = config.MODEL_CATALOG[model_id]
    out = max_output_tokens if max_output_tokens is not None else s.max_output_tokens
    r = m.rates(prompt_tokens)
    input_rate = r["cache_write"] if s.prompt_cache else r["input"]
    attempts = 1 + s.max_retries
    input_cost = prompt_tokens * input_rate / 1_000_000
    output_cost = out * r["output"] / 1_000_000
    return {
        "promptTokens": prompt_tokens,
        "maxOutputTokens": out,
        "longContext": r["long"],
        "inputRate": input_rate,
        "outputRate": r["output"],
        "attempts": attempts,
        "inputCostUsd": round(input_cost * attempts, 6),
        "maxCostUsd": round((input_cost + output_cost) * attempts, 6),
    }


def usage_cost_usd(model_id: str, input_tokens: int, output_tokens: int, cache_read: int, cache_write: int) -> float:
    m = config.MODEL_CATALOG.get(model_id)
    if not m:
        return 0.0
    r = m.rates(input_tokens + cache_read + cache_write)
    return round(
        (input_tokens * r["input"] + output_tokens * r["output"] + cache_read * r["cache_read"] + cache_write * r["cache_write"]) / 1_000_000,
        6,
    )


# ── Ledger ────────────────────────────────────────────────────────────────────


def _committed(conn) -> dict:
    row = conn.execute(
        """SELECT
             COALESCE(SUM(CASE WHEN status='recorded' THEN amount_usd END), 0) AS recorded,
             COALESCE(SUM(CASE WHEN status='reserved' THEN reserved_usd END), 0) AS reserved,
             COALESCE(SUM(CASE WHEN status='unverified' THEN reserved_usd END), 0) AS unverified
           FROM spend_ledger"""
    ).fetchone()
    return {"recorded": row["recorded"], "reserved": row["reserved"], "unverified": row["unverified"]}


def _total(c: dict) -> float:
    return c["recorded"] + c["reserved"] + c["unverified"]


@contextlib.contextmanager
def _spend_guard():
    """Serialises reservations within this process and across processes sharing the overall budget."""
    path = config.settings.spend_lock
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, open(path, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def peer_committed_usd() -> float:
    """Spending recorded or reserved by the other Meridian Intelligence process (read-only). Fails closed if unreadable."""
    p = config.settings.peer_ledger
    if p is None or not p.exists():
        return 0.0
    try:
        c = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True, timeout=10)
        try:
            row = c.execute(
                "SELECT COALESCE(SUM(CASE WHEN status='recorded' THEN amount_usd WHEN status IN ('reserved','unverified') THEN reserved_usd END), 0) FROM spend_ledger"
            ).fetchone()
        finally:
            c.close()
    except sqlite3.Error as e:
        raise BudgetError(503, "Meridian Intelligence could not read the other spending ledger, so no request was sent.") from e
    return float(row[0] or 0)


def remaining_usd(conn) -> float:
    """What may still be reserved: the overall budget less both ledgers, and in friends mode also the shared budget."""
    s = config.settings
    own = _total(_committed(conn))
    left = s.budget_usd - own - peer_committed_usd()
    if s.friends_mode:
        left = min(left, s.shared_budget_usd - own)
    return left


def remaining_pools(conn) -> dict:
    """Both limits separately, for display: the team's shared budget (friends mode) and the overall safeguard."""
    s = config.settings
    own = _total(_committed(conn))
    overall = s.budget_usd - own - peer_committed_usd()
    team = s.shared_budget_usd - own if s.friends_mode else None
    return {"overallRemainingUsd": round(max(overall, 0.0), 6), "teamRemainingUsd": round(max(team, 0.0), 6) if team is not None else None}


def allowance_counts(conn, user_id: str) -> dict:
    rows = dict(conn.execute("SELECT status, COUNT(*) FROM analysis_allowance WHERE user_id=? GROUP BY status", (user_id,)).fetchall())
    limit = config.settings.analyses_per_user or None  # None: no limit on the number of analyses
    used = rows.get("consumed", 0) + rows.get("reserved", 0)
    return {"limit": limit, "consumed": rows.get("consumed", 0), "inProgress": rows.get("reserved", 0),
            "refunded": rows.get("refunded", 0), "remaining": max(limit - used, 0) if limit else None, "unlimited": limit is None}


def reserve(run_id: str, project_id: str | None, model: str, amount: float, long_context: bool, user_id: str | None = None,
            ledger_id: str | None = None, allowance: bool = True) -> str:
    """Atomically check every limit and reserve `amount` (and, in friends mode, one of the user's analyses).
    `allowance=False`: a further approval for an analysis that already counted against the user's allowance (a workflow
    resume): every spending limit is still checked, but no second analysis is taken from the allowance.
    Raises BudgetError if anything does not fit; nothing is reserved in that case."""
    s = config.settings
    ledger_id = ledger_id or f"sp_{uuid.uuid4().hex[:12]}"
    with _spend_guard(), db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        own = _total(_committed(conn))
        overall_left = s.budget_usd - own - peer_committed_usd()
        if amount > overall_left + 1e-12:
            if s.friends_mode:
                raise BudgetError(402, "Refused: the overall spending limit for this Meridian Intelligence installation has been reached. No request was sent.")
            raise BudgetError(
                402,
                f"Refused: this analysis could cost up to ${amount:.4f}, but only ${max(overall_left, 0):.4f} of the "
                f"${s.budget_usd:.2f} Meridian Intelligence budget remains. No request was sent. "
                "Select fewer sources, or raise MERIDIAN_BUDGET_USD in backend/.env if you choose to spend more.",
            )
        if s.friends_mode:
            if not user_id:
                raise BudgetError(401, "Sign in to run an analysis.")
            if amount > s.max_cost_per_analysis_usd + 1e-12:
                raise BudgetError(422, f"Refused: the maximum cost ${amount:.4f} is above the ${s.max_cost_per_analysis_usd:.2f} limit per analysis. No request was sent.")
            shared_left = s.shared_budget_usd - own
            if amount > shared_left + 1e-12:
                raise BudgetError(
                    402,
                    f"Refused: this analysis could cost up to ${amount:.4f}, but only ${max(shared_left, 0):.4f} of the shared "
                    f"${s.shared_budget_usd:.2f} demo budget remains. No request was sent.",
                )
            if allowance and s.analyses_per_user and allowance_counts(conn, user_id)["remaining"] <= 0:
                raise BudgetError(429, f"You have used all {s.analyses_per_user} of your AI analyses. Opening and reviewing existing analyses stays free.")
        now = db.now_iso()
        if s.friends_mode:
            if allowance:
                conn.execute(
                    "INSERT INTO analysis_allowance (id, user_id, run_id, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                    (f"al_{uuid.uuid4().hex[:12]}", user_id, run_id, "reserved", now, now),
                )
            conn.execute(
                "INSERT INTO spend_ledger (id, run_id, project_id, model, status, reserved_usd, long_context, created_at, updated_at, user_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (ledger_id, run_id, project_id, model, "reserved", amount, int(long_context), now, now, user_id),
            )
        else:
            conn.execute(
                "INSERT INTO spend_ledger (id, run_id, project_id, model, status, reserved_usd, long_context, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (ledger_id, run_id, project_id, model, "reserved", amount, int(long_context), now, now),
            )
    return ledger_id


def _settle_allowance(conn, run_id: str, status: str, note: str) -> None:
    if config.settings.friends_mode:
        conn.execute("UPDATE analysis_allowance SET status=?, note=?, updated_at=? WHERE run_id=? AND status='reserved'", (status, note, db.now_iso(), run_id))


def adjust_reservation(run_id: str, amount: float) -> None:
    """Lower a reservation to the exact maximum once Anthropic has counted the prompt (never raises it)."""
    with _lock, db.connect() as conn:
        conn.execute(
            "UPDATE spend_ledger SET reserved_usd=MIN(reserved_usd, ?), updated_at=? WHERE run_id=? AND status='reserved'", (amount, db.now_iso(), run_id)
        )


def record(run_id: str, model: str, input_tokens: int, output_tokens: int, cache_read: int, cache_write: int, note: str = "") -> float:
    amount = usage_cost_usd(model, input_tokens, output_tokens, cache_read, cache_write)
    long = (input_tokens + cache_read + cache_write) > (config.MODEL_CATALOG[model].long_context_threshold or 10**12) if model in config.MODEL_CATALOG else False
    with _lock, db.connect() as conn:
        conn.execute(
            """UPDATE spend_ledger SET status='recorded', amount_usd=?, input_tokens=?, output_tokens=?, cache_read_tokens=?,
               cache_write_tokens=?, long_context=?, note=?, updated_at=? WHERE run_id=?""",
            (amount, input_tokens, output_tokens, cache_read, cache_write, int(long), note, db.now_iso(), run_id),
        )
        _settle_allowance(conn, run_id, "consumed", note or "request completed")
    return amount


def record_stages(run_id: str, model: str, stages: list[tuple[int, int, int, int]], note: str = "") -> float:
    """Record a staged analysis (several requests under one approval). Each request is priced on its own prompt size, so
    three standard-rate requests are not billed as one long-context request; the ledger keeps the summed tokens."""
    amount = round(sum(usage_cost_usd(model, i, o, r, w) for i, o, r, w in stages), 6)
    threshold = config.MODEL_CATALOG[model].long_context_threshold if model in config.MODEL_CATALOG else None
    long = any((i + r + w) > (threshold or 10**12) for i, o, r, w in stages)
    tot = [sum(x[k] for x in stages) for k in range(4)]
    with _lock, db.connect() as conn:
        conn.execute(
            """UPDATE spend_ledger SET status='recorded', amount_usd=?, input_tokens=?, output_tokens=?, cache_read_tokens=?,
               cache_write_tokens=?, long_context=?, note=?, updated_at=? WHERE run_id=?""",
            (amount, tot[0], tot[1], tot[2], tot[3], int(long), note, db.now_iso(), run_id),
        )
        _settle_allowance(conn, run_id, "consumed", note or "request completed")
    return amount


def settle_entry(ledger_id: str, amount: float, tokens: tuple[int, int, int, int], note: str) -> None:
    """Settle one approval of a workflow run: `amount` is what its tasks cost (from Anthropic-reported usage) plus, for any
    task whose billing is uncertain, that task's exact maximum. Never more than the amount reserved for the approval."""
    with _lock, db.connect() as conn:
        conn.execute(
            """UPDATE spend_ledger SET status='recorded', amount_usd=MIN(?, reserved_usd), input_tokens=?, output_tokens=?, cache_read_tokens=?,
               cache_write_tokens=?, note=?, updated_at=? WHERE id=? AND status='reserved'""",
            (round(amount, 6), *tokens, note, db.now_iso(), ledger_id),
        )


def settle_allowance(run_id: str, billed: bool, note: str) -> None:
    """Workflow runs: the user's analysis is consumed once anything was (or may have been) billed, and refunded otherwise."""
    with _lock, db.connect() as conn:
        _settle_allowance(conn, run_id, "consumed" if billed else "refunded", note)


def release(run_id: str, note: str) -> None:
    with _lock, db.connect() as conn:
        conn.execute("UPDATE spend_ledger SET status='released', amount_usd=0, note=?, updated_at=? WHERE run_id=?", (note, db.now_iso(), run_id))
        # Only requests that were certainly not billed are released, so a refunded attempt never cost anything.
        _settle_allowance(conn, run_id, "refunded", note)


def mark_unverified(run_id: str, note: str, conn=None) -> None:
    def _do(c):
        c.execute(
            "UPDATE spend_ledger SET status='unverified', note=?, updated_at=? WHERE run_id=? AND status='reserved'", (note, db.now_iso(), run_id)
        )
        _settle_allowance(c, run_id, "consumed", note)

    if conn is not None:
        _do(conn)
        return
    with _lock, db.connect() as c:
        _do(c)


def summary() -> dict:
    s = config.settings
    with db.connect() as conn:
        c = _committed(conn)
        tokens = conn.execute(
            """SELECT COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o, COALESCE(SUM(cache_read_tokens),0) cr,
                      COALESCE(SUM(cache_write_tokens),0) cw, COUNT(*) n FROM spend_ledger WHERE status='recorded'"""
        ).fetchone()
        completed = conn.execute("SELECT COUNT(*) FROM runs WHERE provider='anthropic' AND status='completed'").fetchone()[0]
        latest = db.row(conn.execute("SELECT * FROM spend_ledger WHERE status='recorded' ORDER BY updated_at DESC LIMIT 1").fetchone())
        entries = [dict(r) for r in conn.execute("SELECT * FROM spend_ledger ORDER BY created_at DESC LIMIT 25")]
    try:
        peer = peer_committed_usd()
    except BudgetError:
        peer = s.budget_usd  # unreadable: report nothing remaining rather than too much
    remaining = s.budget_usd - _total(c) - peer
    return {
        "model": s.default_model,
        "modelLabel": config.MODEL_CATALOG[s.default_model].label,
        "budgetUsd": s.budget_usd,
        "recordedUsd": round(c["recorded"], 6),
        "reservedUsd": round(c["reserved"], 6),
        "unverifiedUsd": round(c["unverified"], 6),
        "remainingUsd": round(remaining, 6),
        # Spending by the other Meridian Intelligence app on this machine (the invite-only friends app), which shares this budget.
        "otherAppUsd": round(peer, 6),
        "maxCostPerAnalysisUsd": s.max_cost_per_analysis_usd,
        "completedLiveAnalyses": completed,
        "billedRequests": tokens["n"],
        "tokens": {"input": tokens["i"], "output": tokens["o"], "cacheRead": tokens["cr"], "cacheWrite": tokens["cw"]},
        "latest": (
            {"runId": latest["run_id"], "costUsd": latest["amount_usd"], "inputTokens": latest["input_tokens"],
             "outputTokens": latest["output_tokens"], "at": latest["updated_at"], "longContext": bool(latest["long_context"])}
            if latest else None
        ),
        "entries": [
            {"id": e["id"], "runId": e["run_id"], "projectId": e["project_id"], "model": e["model"], "status": e["status"],
             "reservedUsd": e["reserved_usd"], "amountUsd": e["amount_usd"], "inputTokens": e["input_tokens"],
             "outputTokens": e["output_tokens"], "longContext": bool(e["long_context"]), "note": e["note"], "at": e["updated_at"]}
            for e in entries
        ],
        "basis": (
            "Token counts are reported by Anthropic in each API response. Dollar amounts are calculated by Meridian Intelligence "
            "from those counts at list prices; they are estimates, not invoice amounts. Check the Anthropic Console for billed usage."
        ),
        "safeguard": (
            "Local safeguard only: Meridian Intelligence refuses requests that could exceed the remaining budget, but it is not an "
            "Anthropic billing cap and does not see usage from other apps or keys. Set a spend limit in the Anthropic Console too."
        ),
    }
