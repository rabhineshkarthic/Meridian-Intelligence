"""Analysis pipeline: prepare documents → call provider → verify citations → store.

Every citation the model returns is checked against the extracted passage text.
Citations that cannot be found are discarded and reported; elements left without
valid evidence are dropped (trends, connections, contradictions, comparison
cells) or flagged (findings marked "insufficient evidence").
"""
from __future__ import annotations

import hashlib
import html
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from app import budget, config, db
from app.citations import find_quote, normalise
from app.llm import anthropic_client, mock
from app.llm.anthropic_client import OUTPUT_SCHEMA, LLMError, Usage
from app.llm.prompt import SYSTEM_PROMPT, PromptDocument, PromptPassage, duplicate_passages, render_documents, render_task
from app.llm.schema import AnalysisOutput, Citation, normalise_choices
from app import retrieval

_running: set[str] = set()
_running_lock = threading.Lock()

# Errors where Anthropic certainly did not process the request, so nothing was billed.
NOT_BILLED = {"not_configured", "auth", "permission", "model", "bad_request", "too_large", "rate_limit", "count_failed", "budget"}


class PipelineError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# ── Preparation ────────────────────────────────────────────────────────────────


def load_documents(conn, project_id: str, source_ids: list[str]) -> list[PromptDocument]:
    docs: list[PromptDocument] = []
    for sid in source_ids:
        s = db.row(conn.execute("SELECT * FROM sources WHERE project_id=? AND id=?", (project_id, sid)).fetchone())
        if not s:
            raise PipelineError(404, f"Source {sid} not found in this project.")
        if s["status"] == "Unreadable":
            raise PipelineError(422, f"Source {sid} ({s['filename']}) has no extractable text and cannot be analysed.")
        rows = conn.execute(
            "SELECT id, location, text FROM passages WHERE project_id=? AND source_id=? ORDER BY seq", (project_id, sid)
        ).fetchall()
        docs.append(
            PromptDocument(
                id=sid, title=s["title"], filename=s["filename"], type=s["type"], date=s["date"], publisher=s["publisher"],
                passages=[PromptPassage(r["id"], r["location"], r["text"]) for r in rows],
            )
        )
    return docs


def input_fingerprint(conn, project_id: str, provider: str, model: str, question: str, source_ids: list[str], selection_hash: str | None = None) -> str:
    shas = [
        f"{r['id']}:{r['sha256']}"
        for r in conn.execute(
            f"SELECT id, sha256 FROM sources WHERE project_id=? AND id IN ({','.join('?' * len(source_ids))}) ORDER BY id",
            (project_id, *source_ids),
        )
    ]
    basis = "|".join([config.PROMPT_VERSION, provider, model, config.settings.effort, normalise(question), *shas]
                     + ([f"focused:{selection_hash}"] if selection_hash else []))
    return hashlib.sha256(basis.encode()).hexdigest()


def _clean_inputs(question: str, source_ids: list[str]) -> tuple[str, list[str]]:
    question = question.strip()
    if len(question) < 8:
        raise PipelineError(422, "Enter a research question of at least a few words.")
    if len(question) > 1000:
        raise PipelineError(422, "The research question is too long (1,000 characters maximum).")
    source_ids = sorted(dict.fromkeys(source_ids), key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)
    if not source_ids:
        raise PipelineError(422, "Select at least one processed source.")
    return question, source_ids


# Share of the model's cheaper-rate prompt limit a request may fill, by Meridian Intelligence's conservative local estimate.
FOCUS_TARGET = 0.95


def prompt_budget(model: str, question: str, doc_ids: list[str]) -> int:
    """Estimated tokens available for document passages: below the model's long-context price threshold (where the
    whole request would cost five times more) and Meridian Intelligence's input limit, after instructions, schema and question."""
    s = config.settings
    m = config.MODEL_CATALOG.get(model) or config.MODEL_CATALOG[s.default_model]
    ceiling = min(m.long_context_threshold or s.max_input_tokens, s.max_input_tokens)
    fixed = budget.estimate_prompt_tokens(SYSTEM_PROMPT, "<documents>\n</documents>", render_task(question, doc_ids, focused=True), OUTPUT_SCHEMA)
    return int(ceiling * FOCUS_TARGET) - fixed - 60 * len(doc_ids)


def prepare_documents(conn, project_id: str, question: str, source_ids: list[str], model: str) -> tuple[list[PromptDocument], list[PromptDocument], dict]:
    """(all selected documents, what is sent to the model, coverage). Small collections are sent whole, unchanged."""
    all_docs = load_documents(conn, project_id, source_ids)
    sent, selection = retrieval.select(all_docs, question, prompt_budget(model, question, source_ids))
    if not selection["passagesSelected"]:
        raise PipelineError(
            422,
            f"No passage of the selected documents fits within Meridian Intelligence's limit of {min(config.settings.max_input_tokens, 10**9):,} prompt tokens "
            "for one analysis. Select fewer or smaller documents. Meridian Intelligence never truncates passages. No request was sent.",
        )
    return all_docs, sent, selection


def public_selection(selection: dict | None) -> dict | None:
    if not selection:
        return None
    out = {k: v for k, v in selection.items() if k not in ("passageIds",)}
    if isinstance(out.get("stages"), dict):
        out["stages"] = {k: {x: y for x, y in v.items() if x != "passageIds"} for k, v in out["stages"].items()}
    return out


def build_estimate(conn, project_id: str, question: str, source_ids: list[str], model: str, docs: list[PromptDocument],
                   selection: dict | None = None) -> dict:
    """Local, conservative cost estimate for one analysis. No data leaves the machine."""
    s = config.settings
    focused = bool(selection and selection["mode"] == "focused")
    documents_xml = render_documents(docs)
    task = render_task(question, [d.id for d in docs], focused=focused)
    prompt_tokens = budget.estimate_prompt_tokens(SYSTEM_PROMPT, documents_xml, task, OUTPUT_SCHEMA)
    cost = budget.max_cost_usd(model, prompt_tokens)
    m = config.MODEL_CATALOG[model]
    dups = duplicate_passages(docs)
    dup_chars = sum(len(p.text) for d in docs for p in d.passages if p.id in dups)
    per_source = sorted(
        (
            {"id": d.id, "title": d.title, "chars": sum(len(p.text) for p in d.passages),
             "tokensEstimate": budget.estimate_tokens("".join(p.text for p in d.passages if p.id not in dups))}
            for d in docs
        ),
        key=lambda x: -x["tokensEstimate"],
    )
    with db.connect() as c2:
        try:
            left = budget.remaining_usd(c2)
        except budget.BudgetError:
            left = 0.0
        try:
            pools = budget.remaining_pools(c2)
        except budget.BudgetError:
            pools = {"overallRemainingUsd": None, "teamRemainingUsd": None}
    fp = input_fingerprint(conn, project_id, "anthropic", model, question, source_ids, selection.get("selectionHash") if focused else None)
    cached = conn.execute(
        "SELECT id FROM runs WHERE project_id=? AND input_fingerprint=? AND status='completed' LIMIT 1", (project_id, fp)
    ).fetchone()
    over_limit = prompt_tokens > s.max_input_tokens
    warnings: list[str] = []
    reduction: list[str] = []
    if cost["longContext"]:
        warnings.append(
            f"The prompt is estimated at {prompt_tokens:,} tokens, above {m.long_context_threshold:,}. {m.label} then bills the whole request "
            f"at the higher rate (${m.long_input_per_mtok:.2f} input / ${m.long_output_per_mtok:.2f} output per MTok, five times the standard rate). "
            "You must confirm long-context pricing to run it."
        )
    if over_limit:
        warnings.append(f"The prompt is estimated at {prompt_tokens:,} tokens, above Meridian Intelligence's limit of {s.max_input_tokens:,} (MERIDIAN_MAX_INPUT_TOKENS).")
    if cost["maxCostUsd"] > s.max_cost_per_analysis_usd:
        warnings.append(f"The maximum cost exceeds the per-analysis cap of ${s.max_cost_per_analysis_usd:.2f} (MERIDIAN_MAX_COST_PER_ANALYSIS_USD).")
    if cost["maxCostUsd"] > left:
        warnings.append(f"The maximum cost exceeds the remaining budget of ${max(left, 0):.4f}.")
    if dups:
        warnings.append(f"{len(dups)} passages repeat text from another passage ({dup_chars:,} characters); their text is sent once and they stay citable.")
    if cost["longContext"] or over_limit or cost["maxCostUsd"] > min(left, s.max_cost_per_analysis_usd):
        big = ", ".join(f"{x['id']} (~{x['tokensEstimate']:,} tokens)" for x in per_source[:3])
        reduction = [
            f"Deselect the largest sources: {big}.",
            "Split the collection into separate analyses by theme, competitor or region, and compare the results.",
            "Meridian Intelligence never truncates documents silently; removing a source means its evidence is not considered.",
        ]
    return {
        "model": model, "modelLabel": m.label, "method": "conservative-local",
        "methodNote": (
            f"Estimated locally at {budget.CHARS_PER_TOKEN:g} characters per token, which overestimates typical English text. "
            "Before the paid request, Meridian Intelligence asks Anthropic's free token-counting endpoint for the exact prompt size and stops if the "
            "exact maximum cost is higher than the amount you confirmed."
        ),
        **cost,
        "longContextThreshold": m.long_context_threshold,
        "maxInputTokens": s.max_input_tokens,
        "exceedsInputLimit": over_limit,
        "perAnalysisCapUsd": s.max_cost_per_analysis_usd,
        "withinPerAnalysisCap": cost["maxCostUsd"] <= s.max_cost_per_analysis_usd,
        "remainingBudgetUsd": round(left, 6),
        "withinBudget": cost["maxCostUsd"] <= left,
        "cached": bool(cached),
        "duplicatePassages": len(dups),
        "perSource": per_source,
        "warnings": warnings,
        "reduction": reduction,
        "promptCache": s.prompt_cache,
        "retries": s.max_retries,
        "mode": selection["mode"] if selection else "complete",
        "coverage": public_selection(selection),
        "teamRemainingUsd": pools["teamRemainingUsd"],
        "overallRemainingUsd": pools["overallRemainingUsd"],
        "rates": {"inputPerMTok": cost["inputRate"], "outputPerMTok": cost["outputRate"], "longContextThreshold": m.long_context_threshold},
    }


def estimate_run(project_id: str, question: str, source_ids: list[str], model: str, exact: bool = False, analysis_mode: str | None = None) -> dict:
    s = config.settings
    question, source_ids = _clean_inputs(question, source_ids)
    if model not in s.allowed_models:
        raise PipelineError(422, f"Model '{model}' is not enabled. Choose one of: {', '.join(s.allowed_models)}.")
    if _mode(analysis_mode) == "staged":
        with db.connect() as conn:
            if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
                raise PipelineError(404, "Project not found.")
            return _staged_estimate(conn, project_id, question, source_ids, model)[0]
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise PipelineError(404, "Project not found.")
        _, docs, selection = prepare_documents(conn, project_id, question, source_ids, model)
        est = build_estimate(conn, project_id, question, source_ids, model, docs, selection)
    if exact:
        # Anthropic's token-counting endpoint: free, generates nothing, but does send the documents.
        if not s.ai_configured:
            raise PipelineError(503, "No Anthropic API key is configured.")
        try:
            counted = anthropic_client.count_prompt_tokens(render_documents(docs), render_task(question, [d.id for d in docs], focused=est["mode"] == "focused"), model)
        except LLMError as e:
            raise PipelineError(502, e.message) from e
        x = budget.max_cost_usd(model, counted)
        est.update({"exactPromptTokens": counted, "exactMaxCostUsd": x["maxCostUsd"], "exactLongContext": x["longContext"]})
    return est


def start_run(
    project_id: str, question: str, question_id: str | None, source_ids: list[str], model: str, provider: str, force: bool,
    confirmed_max_cost_usd: float | None = None, allow_long_context: bool = False, user_id: str | None = None,
    analysis_mode: str | None = None,
) -> dict:
    s = config.settings
    question, source_ids = _clean_inputs(question, source_ids)
    if provider != "mock" and _mode(analysis_mode) == "staged":
        if model not in s.allowed_models:
            raise PipelineError(422, f"Model '{model}' is not enabled. Choose one of: {', '.join(s.allowed_models)}.")
        if not s.ai_configured:
            raise PipelineError(503, "No Anthropic API key is configured. Add ANTHROPIC_API_KEY to backend/.env and restart the backend.")
        return _start_staged(project_id, question, question_id, source_ids, model, force, confirmed_max_cost_usd, user_id)
    if provider == "mock":
        if not s.allow_mock:
            raise PipelineError(403, "Mock analysis is disabled. Set MERIDIAN_ALLOW_MOCK=true for offline testing.")
        model = "mock"
    else:
        provider = "anthropic"
        if model not in s.allowed_models:
            raise PipelineError(422, f"Model '{model}' is not enabled. Choose one of: {', '.join(s.allowed_models)}.")
        if not s.ai_configured:
            raise PipelineError(503, "No Anthropic API key is configured. Add ANTHROPIC_API_KEY to backend/.env and restart the backend.")

    estimate: dict | None = None
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise PipelineError(404, "Project not found.")
        _, docs, selection = prepare_documents(conn, project_id, question, source_ids, model if provider == "anthropic" else s.default_model)
        focused_hash = selection.get("selectionHash") if selection["mode"] == "focused" else None
        total = sum(len(p.text) for d in docs for p in d.passages)
        if total > s.max_analysis_chars:
            raise PipelineError(
                422,
                f"The selected sources contain {total:,} characters; the limit per analysis is {s.max_analysis_chars:,}. "
                "Deselect the largest sources or split the collection into separate analyses.",
            )
        fp = input_fingerprint(conn, project_id, provider, model, question, source_ids, focused_hash)
        if not force:
            cached = conn.execute(
                "SELECT id FROM runs WHERE project_id=? AND input_fingerprint=? AND status='completed' ORDER BY seq DESC LIMIT 1",
                (project_id, fp),
            ).fetchone()
            if cached:  # identical inputs: reuse the stored analysis, no new API charge
                return {"run": get_run(conn, cached["id"]), "cached": True}
        if provider == "anthropic":
            estimate = build_estimate(conn, project_id, question, source_ids, model, docs, selection)
            _check_estimate(estimate, confirmed_max_cost_usd, allow_long_context)
        with _running_lock:
            busy = conn.execute("SELECT id FROM runs WHERE project_id=? AND status IN ('queued','running')", (project_id,)).fetchone()
            if busy or project_id in _running:
                raise PipelineError(409, "An analysis is already running for this project.")
            _running.add(project_id)
        seq = (conn.execute("SELECT COALESCE(MAX(seq),0) FROM runs WHERE project_id=?", (project_id,)).fetchone()[0]) + 1
        run_id = f"run_{uuid.uuid4().hex[:12]}"
    try:
        if estimate is not None:
            # Reserve exactly what was approved, never more.
            budget.reserve(run_id, project_id, model, float(confirmed_max_cost_usd), estimate["longContext"], user_id=user_id)
    except budget.BudgetError as e:
        with _running_lock:
            _running.discard(project_id)
        raise PipelineError(e.status, e.message) from e
    with db.connect() as conn:
        conn.execute(
            """INSERT INTO runs (id, project_id, seq, status, stage, provider, model, effort, prompt_version, question, question_id,
               source_ids, input_fingerprint, started_at, max_cost_usd, estimated_input_tokens, long_context, selection)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, project_id, seq, "queued", "Queued", provider, model, s.effort if provider == "anthropic" else "",
             config.PROMPT_VERSION, question, question_id, db.dumps(source_ids), fp, db.now_iso(),
             float(confirmed_max_cost_usd) if estimate else None, estimate["promptTokens"] if estimate else None,
             int(bool(estimate and estimate["longContext"])), db.dumps(selection)),
        )
    threading.Thread(target=execute_run, args=(run_id, docs), daemon=True).start()
    with db.connect() as conn:
        return {"run": get_run(conn, run_id), "cached": False}


def _check_estimate(est: dict, confirmed: float | None, allow_long_context: bool) -> None:
    if est["exceedsInputLimit"]:
        raise PipelineError(
            422,
            f"The selected sources are estimated at {est['promptTokens']:,} prompt tokens, above Meridian Intelligence's limit of {est['maxInputTokens']:,}. "
            + " ".join(est["reduction"]),
        )
    if confirmed is None:
        raise PipelineError(
            428,
            f"Confirm the estimated maximum cost of ${est['maxCostUsd']:.4f} before running this analysis. No request was sent.",
        )
    # The confirmed amount is the hard ceiling. It may be below the conservative local estimate (for example when the
    # analyst approved the exact figure from Anthropic's token count); the exact maximum is checked before sending.
    if confirmed > est["perAnalysisCapUsd"] + 1e-12:
        raise PipelineError(
            422,
            f"The approved amount ${confirmed:.4f} is above the per-analysis cap of ${est['perAnalysisCapUsd']:.2f}. " + " ".join(est["reduction"]),
        )
    if est["longContext"] and config.settings.friends_mode:
        raise PipelineError(422, "This selection is too large for the invite-only demo (long-context pricing). " + " ".join(est["reduction"]))
    if est["longContext"] and not allow_long_context:
        raise PipelineError(428, est["warnings"][0] + " " + " ".join(est["reduction"]))


def _stage(run_id: str, stage: str, status: str = "running") -> None:
    with db.connect() as conn:
        conn.execute("UPDATE runs SET stage=?, status=? WHERE id=?", (stage, status, run_id))


def execute_run(run_id: str, docs: list[PromptDocument], provider_fn=None) -> None:
    with db.connect() as conn:
        run = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
    assert run is not None
    project_id = run["project_id"]
    t0 = time.monotonic()
    usage = Usage()
    try:
        _stage(run_id, f"Reading {len(docs)} documents")
        if provider_fn is not None:
            output, skipped = provider_fn(docs, run["question"]), []
            raw, raw_format = output.model_dump(), "analysis-v1"
        elif run["provider"] == "mock":
            output, skipped = mock.generate(docs, run["question"]), []
            raw, raw_format = output.model_dump(), "analysis-v1"
        else:
            output, usage, skipped, raw = _call_anthropic(run, docs)
            raw_format = anthropic_client.RAW_FORMAT
        with db.connect() as conn:
            conn.execute(
                "UPDATE runs SET raw_output=?, raw_format=?, schema_hash=?, output_mode=? WHERE id=?",
                (db.dumps(raw), raw_format, anthropic_client.SCHEMA_HASH if raw_format == anthropic_client.RAW_FORMAT else None,
                 config.settings.output_mode if run["provider"] == "anthropic" else None, run_id),
            )
        _stage(run_id, "Verifying citations")
        analysis, evidence, report = validate(output, docs)
        report["dropped"] = skipped + report["dropped"]
        with db.connect() as conn:
            for e in evidence:
                conn.execute(
                    """INSERT INTO evidence (id, run_id, project_id, source_id, passage_id, location, quote, claim, relation, owner_kind, owner_id, match)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (e["id"], run_id, project_id, e["sourceId"], e["passageId"], e["location"], e["quote"], e["claim"], e["relation"],
                     e["ownerKind"], e["ownerId"], e["match"]),
                )
            conn.execute(
                """UPDATE runs SET status='completed', stage='Completed', completed_at=?, duration_ms=?, input_tokens=?, output_tokens=?,
                   cache_read_tokens=?, cache_write_tokens=?, cost_usd=?, served_by=?, analysis=?, validation=? WHERE id=?""",
                (db.now_iso(), int((time.monotonic() - t0) * 1000), usage.input_tokens, usage.output_tokens, usage.cache_read_tokens,
                 usage.cache_write_tokens, usage.cost_usd(run["model"]), usage.served_by, db.dumps(analysis), db.dumps(report), run_id),
            )
            carry_over_reviews(conn, project_id, run_id, analysis)
            conn.execute("UPDATE projects SET updated_at=?, status='In review' WHERE id=?", (db.now_iso(), project_id))
    except LLMError as e:
        u = e.usage or usage
        _fail(run_id, t0, e.kind, e.message, u, run["model"])
        if run["provider"] == "anthropic":
            _settle_failure(run_id, run["model"], e.kind, u)
    except Exception as e:  # noqa: BLE001 - surface unexpected failures on the run instead of losing them
        _fail(run_id, t0, "internal", f"Analysis failed: {type(e).__name__}: {str(e)[:300]}", usage, run["model"])
        if run["provider"] == "anthropic":
            _settle_failure(run_id, run["model"], "internal", usage)
    finally:
        with _running_lock:
            _running.discard(project_id)


def _call_anthropic(run: dict, docs: list[PromptDocument]) -> tuple[AnalysisOutput, Usage, list[dict], dict]:
    """Exact pre-flight count (free), re-check against the confirmed maximum, then one paid request."""
    run_id, model = run["id"], run["model"]
    documents_xml = render_documents(docs)
    task = render_task(run["question"], [d.id for d in docs], focused=(db.loads(run.get("selection"), None) or {}).get("mode") == "focused")
    _stage(run_id, "Counting tokens")
    counted = anthropic_client.count_prompt_tokens(documents_xml, task, model)
    exact = budget.max_cost_usd(model, counted)
    with db.connect() as conn:
        conn.execute("UPDATE runs SET counted_input_tokens=? WHERE id=?", (counted, run_id))
    reserved = run["max_cost_usd"] or 0.0
    if counted > config.settings.max_input_tokens:
        raise LLMError("budget", f"Anthropic counted {counted:,} prompt tokens, above Meridian Intelligence's limit of {config.settings.max_input_tokens:,}. No paid request was sent.")
    if exact["longContext"] and not run["long_context"]:
        raise LLMError(
            "budget",
            f"Anthropic counted {counted:,} prompt tokens, which crosses the long-context price threshold you did not confirm. "
            "No paid request was sent. Deselect a source or confirm long-context pricing.",
        )
    if exact["maxCostUsd"] > reserved:  # no tolerance: never send above the approved amount
        raise LLMError(
            "budget",
            f"The exact maximum cost (${exact['maxCostUsd']:.6f}) is higher than the ${reserved:.6f} you approved. No paid request was sent.",
        )
    budget.adjust_reservation(run_id, exact["maxCostUsd"])
    with db.connect() as conn:
        conn.execute("UPDATE runs SET max_cost_usd=? WHERE id=?", (exact["maxCostUsd"], run_id))
    _stage(run_id, f"Synthesising with {config.MODEL_CATALOG[model].label}")
    result = anthropic_client.run_analysis(documents_xml, task, model)
    u = result.usage
    budget.record(run_id, model, u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_write_tokens)
    return result.output, u, result.skipped, result.raw


def _settle_failure(run_id: str, model: str, kind: str, usage: Usage) -> None:
    if usage.reported:
        budget.record(run_id, model, usage.input_tokens, usage.output_tokens, usage.cache_read_tokens, usage.cache_write_tokens,
                      note=f"failed after response ({kind})")
    elif kind in NOT_BILLED:
        budget.release(run_id, f"not sent or rejected before processing ({kind})")
    else:
        budget.mark_unverified(run_id, f"{kind}: no usage returned; counted at the reserved maximum")


def _fail(run_id: str, t0: float, kind: str, message: str, usage: Usage, model: str) -> None:
    with db.connect() as conn:
        conn.execute(
            # The stage it stopped in is kept ("Failed: Counting tokens"), so the screen can show where it stopped after a reload.
            """UPDATE runs SET status='failed', stage=CASE WHEN stage LIKE 'Failed%' THEN stage ELSE 'Failed: ' || COALESCE(stage, 'Queued') END,
               completed_at=?, duration_ms=?, error=?, error_kind=?, input_tokens=?,
               output_tokens=?, cache_read_tokens=?, cache_write_tokens=?, cost_usd=? WHERE id=?""",
            (db.now_iso(), int((time.monotonic() - t0) * 1000), message, kind, usage.input_tokens, usage.output_tokens,
             usage.cache_read_tokens, usage.cache_write_tokens, usage.cost_usd(model), run_id),
        )


def recover_interrupted_runs() -> None:
    if not (config.settings.friends_mode or config.settings.demo_mode):
        from app.workflow import orchestrator

        orchestrator.recover()
    with db.connect() as conn:
        for r in conn.execute("SELECT id FROM runs WHERE status IN ('queued','running') AND provider='anthropic'").fetchall():
            budget.mark_unverified(r["id"], "interrupted: backend restarted during analysis; counted at the reserved maximum", conn)
        conn.execute(
            "UPDATE runs SET status='failed', stage='Failed: ' || COALESCE(stage, 'Queued'), error='Interrupted: the backend restarted during analysis.', error_kind='interrupted' "
            "WHERE status IN ('queued','running')"
        )


# ── Staged analysis (three focused requests, one approval) ───────────────────


def _mode(requested: str | None) -> str:
    """The analysis mode: the request's, else the configured default. The team app is always single-pass."""
    if config.settings.friends_mode or config.settings.demo_mode:
        return "single"
    return requested if requested in ("single", "staged") else config.settings.analysis_mode


def _staged_inputs(conn, project_id: str, question: str, source_ids: list[str]):
    from app import staged

    all_docs = staged.with_scope(conn, project_id, load_documents(conn, project_id, source_ids))
    p = db.row(conn.execute("SELECT scope FROM projects WHERE id=?", (project_id,)).fetchone()) or {}
    geography = [x for x in db.loads(p.get("scope"), []) if not any(ch.isdigit() for ch in x)]
    selections = staged.select_stages(all_docs, question, geography)
    return all_docs, selections, staged.union_selection(all_docs, selections)


def _staged_estimate(conn, project_id: str, question: str, source_ids: list[str], model: str) -> tuple[dict, list, dict, dict]:
    from app import staged

    s = config.settings
    all_docs, selections, union = _staged_inputs(conn, project_id, question, source_ids)
    est = staged.estimate(model, question, selections)
    m = config.MODEL_CATALOG[model]
    with db.connect() as c2:
        try:
            left = budget.remaining_usd(c2)
        except budget.BudgetError:
            left = 0.0
        try:
            pools = budget.remaining_pools(c2)
        except budget.BudgetError:
            pools = {"overallRemainingUsd": None, "teamRemainingUsd": None}
    fp = input_fingerprint(conn, project_id, "anthropic", model, question, source_ids, f"staged:{staged.STAGED_PROMPT_VERSION}:{union['selectionHash']}")
    cached = conn.execute("SELECT id FROM runs WHERE project_id=? AND input_fingerprint=? AND status='completed' LIMIT 1", (project_id, fp)).fetchone()
    warnings = []
    if est["maxCostUsd"] > s.max_cost_per_analysis_usd:
        warnings.append(f"The maximum cost exceeds the per-analysis cap of ${s.max_cost_per_analysis_usd:.2f}.")
    if est["maxCostUsd"] > left:
        warnings.append(f"The maximum cost exceeds the remaining budget of ${max(left, 0):.4f}.")
    if est["longContext"]:
        warnings.append("A stage is estimated above the long-context price threshold; staged analysis does not send such a stage.")
    first = est["stages"][0]
    out = {
        "model": model, "modelLabel": m.label, "method": "conservative-local", "analysisMode": "staged",
        "methodNote": (
            f"Three requests (one per stage), each estimated locally at {budget.CHARS_PER_TOKEN:g} characters per token, which overestimates typical "
            "English text; stages 2 and 3 include a fixed allowance for the stage-1 findings they receive. Before each request Meridian Intelligence asks "
            "Anthropic's free token-counting endpoint for its exact size and sends it only if the cost so far plus that stage's exact maximum stays "
            "within the amount you approved. No stage is retried automatically."
        ),
        "promptTokens": est["promptTokens"], "maxOutputTokens": est["maxOutputTokens"], "longContext": est["longContext"],
        "inputRate": first["inputRate"], "outputRate": first["outputRate"], "attempts": 1 + s.max_retries,
        "inputCostUsd": round(sum(x["promptTokens"] * x["inputRate"] / 1_000_000 for x in est["stages"]), 6),
        "maxCostUsd": est["maxCostUsd"], "longContextThreshold": m.long_context_threshold, "maxInputTokens": s.max_input_tokens,
        "exceedsInputLimit": False, "perAnalysisCapUsd": s.max_cost_per_analysis_usd,
        "withinPerAnalysisCap": est["maxCostUsd"] <= s.max_cost_per_analysis_usd, "remainingBudgetUsd": round(left, 6),
        "withinBudget": est["maxCostUsd"] <= left, "cached": bool(cached), "duplicatePassages": 0, "perSource": [],
        "warnings": warnings, "reduction": [], "promptCache": s.prompt_cache, "retries": s.max_retries, "mode": "focused",
        "coverage": public_selection(union), "teamRemainingUsd": pools["teamRemainingUsd"], "overallRemainingUsd": pools["overallRemainingUsd"],
        "rates": {"inputPerMTok": first["inputRate"], "outputPerMTok": first["outputRate"], "longContextThreshold": m.long_context_threshold},
        "stages": est["stages"],
    }
    return out, all_docs, selections, {"union": union, "fingerprint": fp, "cached": cached["id"] if cached else None}


def _start_staged(project_id: str, question: str, question_id: str | None, source_ids: list[str], model: str, force: bool,
                  confirmed: float | None, user_id: str | None) -> dict:
    from app import staged

    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise PipelineError(404, "Project not found.")
        est, _all_docs, selections, meta = _staged_estimate(conn, project_id, question, source_ids, model)
        if meta["cached"] and not force:
            return {"run": get_run(conn, meta["cached"]), "cached": True}
        if confirmed is None:
            raise PipelineError(428, f"Confirm the estimated maximum cost of ${est['maxCostUsd']:.4f} before running this analysis. No request was sent.")
        if confirmed > est["perAnalysisCapUsd"] + 1e-12:
            raise PipelineError(422, f"The approved amount ${confirmed:.4f} is above the per-analysis cap of ${est['perAnalysisCapUsd']:.2f}.")
        if est["longContext"]:
            raise PipelineError(422, "A stage would exceed the long-context price threshold. Select fewer documents. No request was sent.")
        with _running_lock:
            busy = conn.execute("SELECT id FROM runs WHERE project_id=? AND status IN ('queued','running')", (project_id,)).fetchone()
            if busy or project_id in _running:
                raise PipelineError(409, "An analysis is already running for this project.")
            _running.add(project_id)
        seq = (conn.execute("SELECT COALESCE(MAX(seq),0) FROM runs WHERE project_id=?", (project_id,)).fetchone()[0]) + 1
        run_id = f"run_{uuid.uuid4().hex[:12]}"
    try:
        budget.reserve(run_id, project_id, model, float(confirmed), False, user_id=user_id)
    except budget.BudgetError as e:
        with _running_lock:
            _running.discard(project_id)
        raise PipelineError(e.status, e.message) from e
    with db.connect() as conn:
        conn.execute(
            """INSERT INTO runs (id, project_id, seq, status, stage, provider, model, effort, prompt_version, question, question_id,
               source_ids, input_fingerprint, started_at, max_cost_usd, estimated_input_tokens, long_context, selection)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, project_id, seq, "queued", "Queued", "anthropic", model, config.settings.effort, staged.STAGED_PROMPT_VERSION, question,
             question_id, db.dumps(source_ids), meta["fingerprint"], db.now_iso(), float(confirmed), est["promptTokens"], 0, db.dumps(meta["union"])),
        )
    stage_docs = {k: docs for k, (docs, _) in selections.items()}
    threading.Thread(target=execute_staged, args=(run_id, stage_docs), daemon=True).start()
    with db.connect() as conn:
        return {"run": get_run(conn, run_id), "cached": False}


def execute_staged(run_id: str, stage_docs: dict) -> None:
    from app import staged

    with db.connect() as conn:
        run = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
    assert run is not None
    project_id, model = run["project_id"], run["model"]
    t0 = time.monotonic()
    usages: list = []
    try:
        output, usages, skipped, raw, union_docs, recs = staged.run(run, stage_docs, validate)
        with db.connect() as conn:
            conn.execute("UPDATE runs SET raw_output=?, raw_format=?, schema_hash=NULL, output_mode=? WHERE id=?",
                         (db.dumps(raw), staged.RAW_FORMAT, config.settings.output_mode, run_id))
        _stage(run_id, "Verifying citations")
        analysis, evidence, report = validate(output, union_docs)
        key_to_id = {f.key: f"F{i}" for i, f in enumerate(output.findings, start=1)}
        details, dropped_recs = staged.link_recommendations(recs, key_to_id)
        analysis["recommendationDetails"] = details
        analysis["recommendations"] = [f"{d['title']}. {d['text']}".strip() for d in details]
        report["dropped"] = skipped + report["dropped"] + dropped_recs
        cost = budget.record_stages(run_id, model, usages, note="staged analysis: " + ", ".join(
            f"{v.get('label')} {v.get('status')}" for v in raw["stages"].values()))
        tot = [sum(u[k] for u in usages) for k in range(4)]
        with db.connect() as conn:
            for e in evidence:
                conn.execute(
                    """INSERT INTO evidence (id, run_id, project_id, source_id, passage_id, location, quote, claim, relation, owner_kind, owner_id, match)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (e["id"], run_id, project_id, e["sourceId"], e["passageId"], e["location"], e["quote"], e["claim"], e["relation"],
                     e["ownerKind"], e["ownerId"], e["match"]),
                )
            conn.execute(
                """UPDATE runs SET status='completed', stage='Completed', completed_at=?, duration_ms=?, input_tokens=?, output_tokens=?,
                   cache_read_tokens=?, cache_write_tokens=?, cost_usd=?, counted_input_tokens=?, analysis=?, validation=? WHERE id=?""",
                (db.now_iso(), int((time.monotonic() - t0) * 1000), tot[0], tot[1], tot[2], tot[3], cost,
                 sum(v.get("promptTokens") or 0 for v in raw["stages"].values()), db.dumps(analysis), db.dumps(report), run_id),
            )
            carry_over_reviews(conn, project_id, run_id, analysis)
            conn.execute("UPDATE projects SET updated_at=?, status='In review' WHERE id=?", (db.now_iso(), project_id))
    except LLMError as e:  # stage 1 failed: nothing usable was produced
        usages = getattr(e, "stage_usages", usages)
        tot = Usage(*[sum(u[k] for u in usages) for k in range(4)]) if usages else (e.usage or Usage())
        _fail(run_id, t0, e.kind, f"Stage 1 (evidence-backed findings): {e.message}", tot, model)
        if usages:
            budget.record_stages(run_id, model, usages, note=f"failed in stage 1 ({e.kind})")
        else:
            _settle_failure(run_id, model, e.kind, e.usage or Usage())
    except Exception as e:  # noqa: BLE001
        _fail(run_id, t0, "internal", f"Analysis failed: {type(e).__name__}: {str(e)[:300]}", Usage(), model)
        budget.mark_unverified(run_id, "internal error during staged analysis; counted at the approved maximum")
    finally:
        with _running_lock:
            _running.discard(project_id)


# ── Citation verification ─────────────────────────────────────────────────────


@dataclass
class _Verifier:
    docs: list[PromptDocument]
    evidence: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=lambda: {"total": 0, "exact": 0, "normalised": 0, "relocated": 0})
    _seq: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.passages = {p.id: (d.id, p) for d in self.docs for p in d.passages}
        self.by_doc = {d.id: d for d in self.docs}

    def check(self, c: Citation, owner_kind: str, owner_id: str, claim: str) -> dict | None:
        self.counts["total"] += 1
        quote = html.unescape(c.quote).strip()
        pid = c.passage_id.strip()
        hit = self.passages.get(pid)
        match = None
        relocated = False
        if hit:
            match = find_quote(quote, hit[1].text)
        doc_id = hit[0] if hit else pid.split("-")[0]
        if match is None and doc_id in self.by_doc:
            for p in self.by_doc[doc_id].passages:
                if p.id != pid and (m := find_quote(quote, p.text)):
                    hit, match, relocated = (doc_id, p), m, True
                    break
        if match is None or hit is None:
            reason = "unknown passage ID" if doc_id not in self.by_doc else "quotation not found in the cited document"
            self.rejected.append({"ownerKind": owner_kind, "ownerId": owner_id, "passageId": pid, "quote": quote[:300], "reason": reason})
            return None
        self.counts[match.kind] += 1
        if relocated:
            self.counts["relocated"] += 1
        sid, passage = hit
        for e in self.evidence:  # reuse an identical citation for the same owner
            if e["ownerId"] == owner_id and e["passageId"] == passage.id and e["quote"] == match.source_text and e["relation"] == c.relation:
                return e
        n = self._seq.get(sid, 0) + 1
        self._seq[sid] = n
        ev = {
            "id": f"{sid}-E{n}", "sourceId": sid, "passageId": passage.id, "location": passage.location, "quote": match.source_text,
            "claim": claim, "relation": c.relation, "ownerKind": owner_kind, "ownerId": owner_id,
            "match": "relocated" if relocated else match.kind,
        }
        self.evidence.append(ev)
        return ev


def finding_fingerprint(statement: str, interpretation: str, evidence: list[dict]) -> str:
    ev = sorted(f"{e['sourceId']}|{e['relation']}|{normalise(e['quote'])}" for e in evidence)
    basis = "\n".join([normalise(statement), normalise(interpretation), *ev])
    return hashlib.sha256(basis.encode()).hexdigest()[:24]


def evidence_basis(sources_supporting: int, contradicted: bool) -> str:
    """Qualitative level from countable evidence, not a model-generated score."""
    if sources_supporting >= 2 and not contradicted:
        return "High"
    if sources_supporting >= 1:
        return "Medium"
    return "Low"


def validate(out: AnalysisOutput, docs: list[PromptDocument], keep_keys: bool = False, keep_scope_differences: bool = False) -> tuple[dict, list[dict], dict]:
    """keep_keys: use each finding's key (F7) as its ID instead of numbering by position (the workflow assigns IDs when a
    task completes, so a resumed task never renumbers findings an analyst may already have reviewed)."""
    out = normalise_choices(out)
    v = _Verifier(docs)
    report: dict[str, Any] = {"dropped": [], "insufficientFindings": []}

    findings: list[dict] = []
    key_to_id: dict[str, str] = {}
    for i, f in enumerate(out.findings, start=1):
        fid = f.key if keep_keys else f"F{i}"
        key_to_id[f.key] = fid
        before = len(v.rejected)
        ev = [e for c in f.citations if (e := v.check(c, "finding", fid, f.title))]
        rejected = len(v.rejected) - before
        supporting = {e["sourceId"] for e in ev if e["relation"] == "supports"}
        contradicted = any(e["relation"] == "contradicts" for e in ev)
        status = "insufficient" if not supporting else ("partial" if rejected else "validated")
        if status == "insufficient":
            report["insufficientFindings"].append(fid)
        findings.append(
            {
                "id": fid, "title": f.title, "statement": f.statement, "category": f.category, "impact": f.impact,
                "companies": f.companies, "interpretation": f.interpretation, "scope": f.scope, "evidence": [e["id"] for e in ev],
                "evidenceStatus": status, "rejectedCitations": rejected, "supportingSources": len(supporting),
                "confidence": evidence_basis(len(supporting), contradicted),
                "fingerprint": finding_fingerprint(f.statement, f.interpretation, ev),
            }
        )

    trends: list[dict] = []
    for t in out.trends:
        tid = f"T{len(trends) + 1}"
        ev = [e for c in t.citations if (e := v.check(c, "trend", tid, t.title))]
        if not ev:
            report["dropped"].append({"kind": "trend", "title": t.title, "reason": "no verifiable citation"})
            continue
        trends.append(
            {"id": tid, "title": t.title, "description": t.description, "direction": t.direction, "horizon": t.horizon,
             "findingIds": [key_to_id[k] for k in t.finding_keys if k in key_to_id], "evidence": [e["id"] for e in ev]}
        )

    connections: list[dict] = []
    for k in out.connections:
        kid = f"K{len(connections) + 1}"
        a = v.check(k.side_a, "connection", kid, k.title)
        b = v.check(k.side_b, "connection", kid, k.title)
        if not a or not b:
            report["dropped"].append({"kind": "connection", "title": k.title, "reason": "a side has no verifiable citation"})
            continue
        if a["sourceId"] == b["sourceId"]:
            report["dropped"].append({"kind": "connection", "title": k.title, "reason": "both sides cite the same document"})
            continue
        connections.append(
            {"id": kid, "title": k.title, "kind": k.kind, "description": k.description, "strength": k.strength, "a": a["id"], "b": b["id"]}
        )

    contradictions: list[dict] = []
    for x in out.contradictions:
        xid = f"X{len(contradictions) + 1}"
        comparability = x.comparability
        if x.comparability == "different_scope":  # only an established scope difference excludes a contradiction
            if not keep_scope_differences:
                report["dropped"].append({"kind": "contradiction", "title": x.title, "reason": f"explained by scope: {x.scope_check}"})
                continue
            comparability = "not_comparable"  # workflow: shown as a difference of definition, period or place, not a contradiction
        a = v.check(x.claim_a.citation, "contradiction", xid, x.claim_a.summary)
        b = v.check(x.claim_b.citation, "contradiction", xid, x.claim_b.summary)
        if not a or not b:
            report["dropped"].append({"kind": "contradiction", "title": x.title, "reason": "a claim has no verifiable citation"})
            continue
        if a["sourceId"] == b["sourceId"]:
            report["dropped"].append({"kind": "contradiction", "title": x.title, "reason": "both claims cite the same document"})
            continue
        contradictions.append(
            {"id": xid, "title": x.title, "claimA": {"text": x.claim_a.summary, "evidence": a["id"]},
             "claimB": {"text": x.claim_b.summary, "evidence": b["id"]}, "scopeCheck": x.scope_check, "comparability": comparability,
             "severity": x.severity,
             "assessment": x.assessment}
        )

    competitors: list[dict] = []
    name_to_id: dict[str, str] = {}
    for c in out.competitors:
        cid = f"C{len(competitors) + 1}"
        ev = [e for cit in c.citations if (e := v.check(cit, "competitor", cid, c.name))]
        if not ev:
            report["dropped"].append({"kind": "competitor", "title": c.name, "reason": "no verifiable citation"})
            continue
        name_to_id[normalise(c.name)] = cid
        competitors.append({"id": cid, "name": c.name, "segment": c.segment, "hq": c.hq, "summary": c.summary, "evidence": [e["id"] for e in ev]})

    dims = list(dict.fromkeys(d.strip() for d in out.comparison_dimensions if d.strip()))
    cells: list[dict] = []
    for cell in out.comparison:
        cid = name_to_id.get(normalise(cell.competitor))
        dim = next((d for d in dims if normalise(d) == normalise(cell.dimension)), None)
        if not cell.position:
            report["dropped"].append({"kind": "comparison", "title": f"{cell.competitor} · {cell.dimension}", "reason": "unrecognised position"})
            continue
        if not cid or not dim:
            report["dropped"].append({"kind": "comparison", "title": f"{cell.competitor} · {cell.dimension}", "reason": "unknown company or dimension"})
            continue
        owner = f"{cid}:{dim}"
        ev = [e for cit in cell.citations if (e := v.check(cit, "comparison", owner, f"{cell.competitor}: {cell.label}"))]
        if not ev:
            report["dropped"].append({"kind": "comparison", "title": f"{cell.competitor} · {dim}", "reason": "no verifiable citation"})
            continue
        cells.append({"competitorId": cid, "dimension": dim, "position": cell.position, "label": cell.label, "signal": cell.signal,
                      "evidence": [e["id"] for e in ev]})
    used_dims = [d for d in dims if any(c["dimension"] == d for c in cells)]

    implications: list[dict] = []
    for im in out.implications:
        fids = [key_to_id[k] for k in im.finding_keys if k in key_to_id]
        if not fids:
            report["dropped"].append({"kind": "implication", "title": im.title, "reason": "not linked to any finding"})
            continue
        implications.append({"id": f"I{len(implications) + 1}", "title": im.title, "description": im.description, "label": im.label,
                             "horizon": im.horizon, "findingIds": fids})

    analysis = {
        "takeaway": out.takeaway,
        "executiveSummary": out.executive_summary,
        "landscapeInsights": out.landscape_insights,
        "recommendations": out.recommendations,
        "findings": findings,
        "trends": trends,
        "connections": connections,
        "contradictions": contradictions,
        "competitors": competitors,
        "dimensions": used_dims,
        "cells": cells,
        "implications": implications,
        "openQuestions": [
            {"id": f"Q{i}", "question": q.question, "why": q.why, "suggestedSources": q.suggested_sources, "priority": q.priority}
            for i, q in enumerate(out.open_questions, start=1)
        ],
        "evidence": {e["id"]: e for e in v.evidence},
    }
    report["citations"] = {**v.counts, "valid": len(v.evidence), "rejected": len(v.rejected)}
    report["rejected"] = v.rejected
    return analysis, v.evidence, report


# ── Local revalidation ────────────────────────────────────────────────────────


def revalidate_run(run_id: str) -> dict:
    """Re-applies the current citation and validation rules to a run's saved raw response. Makes no AI call and
    costs nothing; the result is stored as a new run labelled as re-checked from the original."""
    from app.llm.wire import WireOutput, to_analysis

    with db.connect() as conn:
        src = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
        if not src:
            raise PipelineError(404, "Run not found.")
        if src["status"] != "completed":
            raise PipelineError(409, "Only completed runs can be re-checked.")
        if not src.get("raw_output"):
            raise PipelineError(409, f"{'R' + str(src['seq'])} was made before Meridian Intelligence saved raw responses, so it cannot be re-checked locally. A new analysis is needed.")
        project_id = src["project_id"]
        source_ids = db.loads(src["source_ids"], [])
        try:
            docs = retrieval.restrict(load_documents(conn, project_id, source_ids), (db.loads(src.get("selection"), None) or {}).get("passageIds"))
        except PipelineError as e:
            raise PipelineError(409, f"Cannot re-check: {e.message}") from e
        if conn.execute("SELECT 1 FROM runs WHERE project_id=? AND status IN ('queued','running')", (project_id,)).fetchone():
            raise PipelineError(409, "An analysis is already running for this project.")
        raw = db.loads(src["raw_output"], {})
        if src["raw_format"] == "wire-v1":
            output, skipped = to_analysis(WireOutput.model_validate(raw))
        else:
            output, skipped = AnalysisOutput.model_validate(raw), []
        analysis, evidence, report = validate(output, docs)
        report["dropped"] = skipped + report["dropped"]
        seq = conn.execute("SELECT COALESCE(MAX(seq),0) FROM runs WHERE project_id=?", (project_id,)).fetchone()[0] + 1
        new_id = f"run_{uuid.uuid4().hex[:12]}"
        now = db.now_iso()
        conn.execute(
            """INSERT INTO runs (id, project_id, seq, status, stage, provider, model, effort, prompt_version, question, question_id, source_ids,
               input_fingerprint, started_at, completed_at, duration_ms, served_by, analysis, validation, raw_output, raw_format, schema_hash,
               output_mode, revalidated_from, revalidated_from_label, selection)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (new_id, project_id, seq, "completed", "Completed", src["provider"], src["model"], src["effort"], src["prompt_version"], src["question"],
             src["question_id"], src["source_ids"], src["input_fingerprint"], now, now, 0, src["served_by"], db.dumps(analysis), db.dumps(report),
             src["raw_output"], src["raw_format"], src["schema_hash"], src["output_mode"], src["id"], f"R{src['seq']}", src.get("selection")),
        )
        for e in evidence:
            conn.execute(
                """INSERT INTO evidence (id, run_id, project_id, source_id, passage_id, location, quote, claim, relation, owner_kind, owner_id, match)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (e["id"], new_id, project_id, e["sourceId"], e["passageId"], e["location"], e["quote"], e["claim"], e["relation"],
                 e["ownerKind"], e["ownerId"], e["match"]),
            )
        carry_over_reviews(conn, project_id, new_id, analysis)
        return get_run(conn, new_id)


# ── Reviews ───────────────────────────────────────────────────────────────────


CONTRADICTION_STATUSES = ("Unresolved", "Under review", "Explained")


def contradiction_fingerprint(x: dict, evidence: dict) -> str:
    """Identity of a contradiction for carrying an analyst decision to a later run: the two quoted passages
    (sources and exact quotations), not the AI's wording, which varies between runs."""
    sides = []
    for side in ("claimA", "claimB"):
        e = evidence.get(x[side]["evidence"], {})
        sides.append(f"{e.get('sourceId', '')}|{normalise(e.get('quote', ''))}")
    return hashlib.sha256("\n".join(sorted(sides)).encode()).hexdigest()[:24]


def carry_over_reviews(conn, project_id: str, run_id: str, analysis: dict) -> None:
    """Carry a decision forward only when the statement, interpretation and evidence are unchanged."""
    for f in analysis["findings"]:
        prev = conn.execute(
            """SELECT r.* FROM reviews r JOIN runs u ON u.id = r.run_id WHERE r.project_id=? AND r.fingerprint=? AND r.run_id != ?
               AND r.status != 'pending' ORDER BY u.seq DESC LIMIT 1""",
            (project_id, f["fingerprint"], run_id),
        ).fetchone()
        if prev:
            conn.execute(
                "INSERT OR REPLACE INTO reviews (run_id, project_id, finding_id, fingerprint, status, note, by, updated_at, carried_from) VALUES (?,?,?,?,?,?,?,?,?)",
                (run_id, project_id, f["id"], f["fingerprint"], prev["status"], prev["note"], prev["by"], prev["updated_at"], prev["run_id"]),
            )
    # Contradiction decisions carry over only when both quoted passages are identical.
    evidence = analysis.get("evidence", {})
    for x in analysis.get("contradictions", []):
        fp = contradiction_fingerprint(x, evidence)
        prev = conn.execute(
            """SELECT r.* FROM contradiction_reviews r JOIN runs u ON u.id = r.run_id WHERE r.project_id=? AND r.fingerprint=?
               AND r.run_id != ? ORDER BY u.seq DESC LIMIT 1""",
            (project_id, fp, run_id),
        ).fetchone()
        if prev:
            conn.execute(
                """INSERT OR REPLACE INTO contradiction_reviews (run_id, project_id, contradiction_id, fingerprint, status, note, by, updated_at, carried_from)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (run_id, project_id, x["id"], fp, prev["status"], prev["note"], prev["by"], prev["updated_at"], prev["run_id"]),
            )


# ── Read helpers ──────────────────────────────────────────────────────────────


def run_public(r: dict) -> dict:
    model = config.MODEL_CATALOG.get(r["model"])
    validation = db.loads(r.get("validation"), None)
    plan = ((db.loads(r.get("raw_output"), {}) or {}).get("plan") or {}) if r.get("raw_format") == "workflow-v1" else {}
    return {
        # Focus areas assessed (None: an analysis made before focus areas existed) and, for a Grand Synthesis, what it combined.
        "focus": [f["label"] for f in plan["focus"]["selected"]] if plan.get("focus") else None,
        "synthesisOf": [{"alias": x["alias"], "runId": x["runId"], "runLabel": x["runLabel"]} for x in plan["synthesis"]["sources"]] if plan.get("synthesis") else None,
        "id": r["id"], "label": f"R{r['seq']}", "projectId": r["project_id"], "status": r["status"], "stage": r["stage"],
        "provider": r["provider"], "isMock": r["provider"] == "mock", "model": r["model"],
        "modelLabel": model.label if model else ("Mock (no AI)" if r["provider"] == "mock" else r["model"]),
        "effort": r["effort"], "question": r["question"], "questionId": r["question_id"], "sourceIds": db.loads(r["source_ids"], []),
        "startedAt": r["started_at"], "completedAt": r["completed_at"], "durationMs": r["duration_ms"],
        "usage": {"inputTokens": r["input_tokens"], "outputTokens": r["output_tokens"], "cacheReadTokens": r["cache_read_tokens"],
                  "cacheWriteTokens": r["cache_write_tokens"], "costUsd": r["cost_usd"], "servedBy": r["served_by"],
                  "maxCostUsd": r.get("max_cost_usd"), "estimatedInputTokens": r.get("estimated_input_tokens"),
                  "countedInputTokens": r.get("counted_input_tokens"), "longContext": bool(r.get("long_context")),
                  "costBasis": "Calculated from Anthropic-reported token counts at list prices (estimate, not an invoice)."},
        "error": r["error"], "errorKind": r["error_kind"],
        "rawSaved": bool(r.get("raw_output")), "promptVersion": r["prompt_version"], "schemaHash": r.get("schema_hash"),
        "revalidatedFrom": r.get("revalidated_from_label"),
        "analysisMode": "workflow" if r.get("raw_format") == "workflow-v1" else ("staged" if r.get("raw_format") == "staged-v1" else "single"),
        # Workflow runs: complete = every relevant module completed or reported insufficient evidence; incomplete = resumable.
        "outcome": r.get("outcome"),
        "citations": (validation or {}).get("citations"),
        "coverage": public_selection(db.loads(r.get("selection"), None)),
    }


def get_run(conn, run_id: str) -> dict:
    r = db.row(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
    if not r:
        raise PipelineError(404, "Run not found.")
    return {**run_public(r), "billing": run_billing(conn, run_id)}


def run_billing(conn, run_id: str) -> dict | None:
    """This run's own spending-ledger entry, so a screen never infers a charge from anything else.
    reserved = approved maximum held while running; recorded = calculated from Anthropic-reported tokens;
    unverified = no usage returned, counted at the reserved maximum; released = not billed, returned to the budget."""
    rows = conn.execute(
        "SELECT status, reserved_usd, amount_usd, input_tokens, output_tokens, note FROM spend_ledger WHERE run_id=? ORDER BY created_at DESC", (run_id,)
    ).fetchall()
    if not rows:
        return None
    e = rows[0]
    if len(rows) == 1:
        return {"status": e["status"], "reservedUsd": e["reserved_usd"], "amountUsd": e["amount_usd"], "inputTokens": e["input_tokens"],
                "outputTokens": e["output_tokens"], "note": e["note"]}
    # A workflow run with several approvals (the first run and each resume): one entry per approval, summed here.
    st = {r["status"] for r in rows}
    return {"status": "reserved" if "reserved" in st else ("unverified" if "unverified" in st else "recorded"),
            "reservedUsd": round(sum(r["reserved_usd"] for r in rows), 6), "amountUsd": round(sum(r["amount_usd"] for r in rows), 6),
            "inputTokens": sum(r["input_tokens"] for r in rows), "outputTokens": sum(r["output_tokens"] for r in rows),
            "note": f"{len(rows)} approvals: " + " | ".join(r["note"] for r in reversed(rows)), "approvals": len(rows)}
