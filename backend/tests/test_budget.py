"""Budget safeguard, cost estimation and Haiku-only configuration. All model calls are MOCKED; no network."""
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app import budget, config, db
from app.llm import anthropic_client
from app.llm.anthropic_client import LLMError
from app.llm.prompt import PromptDocument, PromptPassage, duplicate_passages, render_documents
from tests.conftest import upload, wait_for_run
from tests.test_api import QUESTION, fake_llm, live_post, passages, scripted_output, setup_project  # noqa: F401 (fixture)


def body(ids, **kw):
    return {"question": QUESTION, "sourceIds": ids, **kw}


# ── Pricing ───────────────────────────────────────────────────────────────────


def test_only_haiku_is_offered_and_priced_from_verified_rates(client):
    cfg = client.get("/api/config").json()
    assert [m["id"] for m in cfg["models"]] == ["claude-haiku-5-5"] and cfg["defaultModel"] == "claude-haiku-5-5"
    m = cfg["models"][0]
    assert (m["inputPerMTok"], m["outputPerMTok"], m["longContextThreshold"]) == (0.10, 0.50, 100_000)
    assert (m["longInputPerMTok"], m["longOutputPerMTok"]) == (0.50, 2.50)
    assert cfg["budget"]["budgetUsd"] == 5.0 and cfg["budget"]["retries"] == 0


def test_tiered_usage_cost():
    # 100,000 prompt tokens is still the standard rate; 100,001 moves the whole request to the long-context rate.
    assert budget.usage_cost_usd("claude-haiku-5-5", 100_000, 10_000, 0, 0) == pytest.approx(0.01 + 0.005)
    assert budget.usage_cost_usd("claude-haiku-5-5", 100_001, 10_000, 0, 0) == pytest.approx(100_001 * 0.5 / 1e6 + 10_000 * 2.5 / 1e6, abs=1e-6)
    # Cache reads and writes count toward the threshold.
    assert budget.usage_cost_usd("claude-haiku-5-5", 1_000, 0, 99_500, 0) == pytest.approx((1_000 * 0.5 + 99_500 * 0.05) / 1e6)
    assert budget.usage_cost_usd("claude-haiku-5-5", 1_000, 0, 0, 2_000) == pytest.approx((1_000 * 0.1 + 2_000 * 0.125) / 1e6)


def test_max_cost_is_conservative(monkeypatch):
    c = budget.max_cost_usd("claude-haiku-5-5", 20_000)
    assert c["maxCostUsd"] == pytest.approx(20_000 * 0.1 / 1e6 + 24_000 * 0.5 / 1e6) and not c["longContext"]
    big = budget.max_cost_usd("claude-haiku-5-5", 150_000)
    assert big["longContext"] and big["maxCostUsd"] == pytest.approx(150_000 * 0.5 / 1e6 + 24_000 * 2.5 / 1e6)
    monkeypatch.setenv("MERIDIAN_MAX_RETRIES", "2")
    monkeypatch.setenv("MERIDIAN_PROMPT_CACHE", "true")
    config.reload_settings()
    r = budget.max_cost_usd("claude-haiku-5-5", 20_000)
    assert r["attempts"] == 3 and r["maxCostUsd"] == pytest.approx(3 * (20_000 * 0.125 / 1e6 + 24_000 * 0.5 / 1e6))


def test_local_estimate_overestimates_and_sends_nothing(client, monkeypatch):
    monkeypatch.setattr(anthropic_client, "_client", lambda: pytest.fail("estimate must not contact Anthropic"))
    pid, ids = setup_project(client)
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json=body(ids)).json()
    chars = sum(s["chars"] for s in est["perSource"])
    assert est["method"] == "conservative-local" and est["promptTokens"] >= chars / 2.5
    assert est["withinBudget"] and est["withinPerAnalysisCap"] and not est["longContext"] and est["cached"] is False
    assert est["maxCostUsd"] < 0.05 and est["remainingBudgetUsd"] == 5.0
    assert [s["id"] for s in est["perSource"]] and est["perSource"][0]["tokensEstimate"] >= est["perSource"][-1]["tokensEstimate"]


# ── Confirmation and refusal ──────────────────────────────────────────────────


def test_live_run_requires_cost_confirmation(client, fake_llm):
    pid, ids = setup_project(client)
    r = client.post(f"/api/projects/{pid}/analysis", json=body(ids))
    assert r.status_code == 428 and "Confirm" in r.json()["detail"]
    assert fake_llm["calls"] == 0 and fake_llm["count_calls"] == 0
    assert client.get("/api/usage").json()["entries"] == []


def test_request_never_exceeds_the_exact_approved_amount(client, fake_llm):
    """The approved figure is a hard ceiling: an exact maximum even $0.000001 above it is not sent."""
    pid, ids = setup_project(client)
    fake_llm["output"] = scripted_output(passages(client, pid))
    exact = budget.max_cost_usd("claude-haiku-5-5", fake_llm["counted"])["maxCostUsd"]

    run = wait_for_run(client, client.post(f"/api/projects/{pid}/analysis", json=body(ids, confirmedMaxCostUsd=round(exact - 0.000001, 6))).json()["run"]["id"])
    assert run["status"] == "failed" and run["errorKind"] == "budget" and fake_llm["calls"] == 0 and fake_llm["count_calls"] == 1
    entry = client.get("/api/usage").json()["entries"][0]
    assert entry["status"] == "released" and entry["reservedUsd"] == pytest.approx(exact - 0.000001), "reserved no more than approved"

    # Approving exactly the exact maximum (below the conservative local estimate) is allowed; the reservation equals it.
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json=body(ids)).json()
    assert est["maxCostUsd"] > exact
    run = wait_for_run(client, client.post(f"/api/projects/{pid}/analysis", json=body(ids, confirmedMaxCostUsd=exact, force=True)).json()["run"]["id"])
    assert run["status"] == "completed" and run["usage"]["maxCostUsd"] == pytest.approx(exact) and fake_llm["calls"] == 1


def test_exact_estimate_uses_free_count(client, fake_llm):
    pid, ids = setup_project(client)
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json={**body(ids), "exact": True}).json()
    assert est["exactPromptTokens"] == fake_llm["counted"] and fake_llm["count_calls"] == 1 and fake_llm["calls"] == 0
    assert est["exactMaxCostUsd"] == pytest.approx(budget.max_cost_usd("claude-haiku-5-5", fake_llm["counted"])["maxCostUsd"])


def test_budget_refuses_before_any_request(client, fake_llm, monkeypatch):
    monkeypatch.setenv("MERIDIAN_BUDGET_USD", "0.001")
    config.reload_settings()
    pid, ids = setup_project(client)
    r = live_post(client, pid, body(ids))
    assert r.status_code == 402 and "No request was sent" in r.json()["detail"]
    assert fake_llm["calls"] == 0 and fake_llm["count_calls"] == 0


def test_per_analysis_cap(client, fake_llm, monkeypatch):
    monkeypatch.setenv("MERIDIAN_MAX_COST_PER_ANALYSIS_USD", "0.001")
    config.reload_settings()
    pid, ids = setup_project(client)
    r = live_post(client, pid, body(ids))
    assert r.status_code == 422 and "per-analysis cap" in r.json()["detail"] and "Deselect the largest sources" in r.json()["detail"]
    assert fake_llm["calls"] == 0


def test_large_collections_are_focused_below_the_long_context_price(client, fake_llm, monkeypatch):
    """Above the model's 100K-token price threshold Meridian no longer sends everything at five times the rate: it sends a
    disclosed, relevance-selected part of every document, below the threshold."""
    import dataclasses

    from app import pipeline

    pid, ids = setup_project(client)
    # Shrink the price threshold so that about half of the small sample collection fits below it.
    m = config.MODEL_CATALOG["claude-haiku-5-5"]
    fixed = int(100_000 * pipeline.FOCUS_TARGET) - pipeline.prompt_budget("claude-haiku-5-5", QUESTION, ids)
    monkeypatch.setitem(config.MODEL_CATALOG, "claude-haiku-5-5", dataclasses.replace(m, long_context_threshold=int((fixed + 1000) / pipeline.FOCUS_TARGET)))
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json=body(ids)).json()
    assert est["mode"] == "focused" and not est["longContext"]
    cov = est["coverage"]
    assert cov["passagesSelected"] < cov["passagesTotal"] and cov["documentsRepresented"] == 3 and 0 < cov["percentWords"] < 100
    fake_llm["output"] = scripted_output(passages(client, pid))
    fake_llm["counted"] = est["promptTokens"]
    r = client.post(f"/api/projects/{pid}/analysis", json=body(ids, confirmedMaxCostUsd=est["maxCostUsd"]))
    assert r.status_code == 202, r.text
    run = wait_for_run(client, r.json()["run"]["id"])
    assert run["status"] == "completed" and run["coverage"]["mode"] == "focused", run["error"]


def test_input_token_limit_explains_reduction(client, fake_llm, monkeypatch):
    monkeypatch.setenv("MERIDIAN_MAX_INPUT_TOKENS", "1000")
    config.reload_settings()
    pid, ids = setup_project(client)
    r = client.post(f"/api/projects/{pid}/analysis/estimate", json=body(ids))  # refused already at the estimate: nothing fits
    assert r.status_code == 422 and "limit of 1,000" in r.json()["detail"] and "never truncates" in r.json()["detail"]


# ── Pre-flight exact count ────────────────────────────────────────────────────


def test_exact_count_above_confirmed_cost_stops_before_paid_call(client, fake_llm):
    pid, ids = setup_project(client)
    fake_llm["counted"] = 90_000  # far above the local estimate's maximum for these small files
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json=body(ids)).json()
    fake_llm["counted"] = est["promptTokens"] * 3
    run = wait_for_run(client, client.post(f"/api/projects/{pid}/analysis", json=body(ids, confirmedMaxCostUsd=est["maxCostUsd"])).json()["run"]["id"])
    assert run["status"] == "failed" and run["errorKind"] == "budget" and "No paid request was sent" in run["error"]
    assert fake_llm["calls"] == 0 and fake_llm["count_calls"] == 1
    u = client.get("/api/usage").json()
    assert u["entries"][0]["status"] == "released" and u["remainingUsd"] == pytest.approx(5.0)


def test_exact_count_crossing_long_context_threshold_stops(client, fake_llm):
    pid, ids = setup_project(client)
    fake_llm["counted"] = 100_500
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json=body(ids)).json()
    run = wait_for_run(client, client.post(f"/api/projects/{pid}/analysis", json=body(ids, confirmedMaxCostUsd=0.4)).json()["run"]["id"])
    assert not est["longContext"] and run["errorKind"] == "budget" and "long-context" in run["error"] and fake_llm["calls"] == 0


def test_count_failure_fails_closed(client, fake_llm):
    pid, ids = setup_project(client)
    fake_llm["counted"] = LLMError("count_failed", "Meridian could not confirm the prompt size with Anthropic, so the paid request was not sent.")
    run = wait_for_run(client, live_post(client, pid, body(ids)).json()["run"]["id"])
    assert run["status"] == "failed" and run["errorKind"] == "count_failed" and fake_llm["calls"] == 0
    assert client.get("/api/usage").json()["entries"][0]["status"] == "released"


# ── Ledger ────────────────────────────────────────────────────────────────────


def test_completed_run_records_reported_usage_and_survives_project_deletion(client, fake_llm):
    pid, ids = setup_project(client)
    fake_llm["output"] = scripted_output(passages(client, pid))
    run = wait_for_run(client, live_post(client, pid, body(ids)).json()["run"]["id"])
    expected = (12000 * 0.10 + 3000 * 0.50) / 1e6
    u = client.get("/api/usage").json()
    assert u["recordedUsd"] == pytest.approx(expected) and u["reservedUsd"] == 0 and u["remainingUsd"] == pytest.approx(5 - expected)
    assert u["tokens"]["input"] == 12000 and u["tokens"]["output"] == 3000 and u["completedLiveAnalyses"] == 1
    assert u["latest"]["runId"] == run["id"] and u["latest"]["costUsd"] == pytest.approx(expected)
    assert "not an" in u["safeguard"] and "estimates" in u["basis"]

    # Identical request: stored analysis reused, no charge.
    again = live_post(client, pid, body(ids)).json()
    assert again["cached"] and fake_llm["calls"] == 1 and client.get("/api/usage").json()["billedRequests"] == 1

    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert client.get("/api/usage").json()["recordedUsd"] == pytest.approx(expected), "spending is never erased"


@pytest.mark.parametrize("kind,status", [("timeout", "unverified"), ("connection", "unverified"), ("overloaded", "unverified"),
                                         ("auth", "released"), ("bad_request", "released"), ("rate_limit", "released")])
def test_failed_requests_settle_fail_closed(client, fake_llm, kind, status):
    pid, ids = setup_project(client)
    fake_llm["error"] = LLMError(kind, f"simulated {kind}")
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json=body(ids)).json()
    run = wait_for_run(client, client.post(f"/api/projects/{pid}/analysis", json=body(ids, confirmedMaxCostUsd=est["maxCostUsd"])).json()["run"]["id"])
    assert run["status"] == "failed" and run["errorKind"] == kind
    u = client.get("/api/usage").json()
    assert u["entries"][0]["status"] == status
    if status == "unverified":  # the request may have been processed: keep the maximum counted
        held = budget.max_cost_usd("claude-haiku-5-5", fake_llm["counted"])["maxCostUsd"]  # lowered to the exact maximum
        assert u["unverifiedUsd"] == pytest.approx(held) and u["remainingUsd"] == pytest.approx(5 - held)
    else:
        assert u["remainingUsd"] == pytest.approx(5.0)


def test_refused_or_truncated_response_records_reported_usage(client, fake_llm):
    from app.llm.anthropic_client import Usage

    pid, ids = setup_project(client)
    fake_llm["error"] = LLMError("truncated", "cut off", Usage(input_tokens=9000, output_tokens=24000))
    run = wait_for_run(client, live_post(client, pid, body(ids)).json()["run"]["id"])
    assert run["errorKind"] == "truncated"
    u = client.get("/api/usage").json()
    assert u["entries"][0]["status"] == "recorded" and u["recordedUsd"] == pytest.approx((9000 * 0.1 + 24000 * 0.5) / 1e6)


def test_interrupted_run_is_counted_at_maximum(client):
    with db.connect() as conn:
        conn.execute("INSERT INTO projects (id, name, short_name, code, created_at, updated_at) VALUES ('p1','P','P','P','x','x')")
        conn.execute(
            """INSERT INTO runs (id, project_id, seq, status, provider, model, prompt_version, question, source_ids, input_fingerprint, started_at)
               VALUES ('run_x','p1',1,'running','anthropic','claude-haiku-5-5','v','q','[]','f','x')"""
        )
    budget.reserve("run_x", "p1", "claude-haiku-5-5", 0.02, False)
    from app.pipeline import recover_interrupted_runs

    recover_interrupted_runs()
    u = client.get("/api/usage").json()
    assert u["entries"][0]["status"] == "unverified" and u["remainingUsd"] == pytest.approx(4.98)


def test_concurrent_reservations_cannot_overspend(monkeypatch):
    import threading

    monkeypatch.setenv("MERIDIAN_BUDGET_USD", "0.05")
    config.reload_settings()
    ok, refused = [], []

    def go(i):
        try:
            budget.reserve(f"r{i}", "p", "claude-haiku-5-5", 0.02, False)
            ok.append(i)
        except budget.BudgetError:
            refused.append(i)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(ok) == 2 and len(refused) == 6


# ── Provider behaviour ────────────────────────────────────────────────────────


def test_expensive_models_are_rejected(client, fake_llm):
    pid, ids = setup_project(client)
    for m in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-1"):
        r = client.post(f"/api/projects/{pid}/analysis", json=body(ids, model=m, confirmedMaxCostUsd=10))
        assert r.status_code == 422 and "not enabled" in r.json()["detail"]
    assert fake_llm["calls"] == 0


def test_client_has_no_automatic_retries(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    config.reload_settings()
    assert anthropic_client._client().max_retries == 0


def test_rate_limit_is_not_retried_automatically(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    config.reload_settings()
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx2.Response(429, json={"type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}})

    real = anthropic.Anthropic(api_key="k", max_retries=config.settings.max_retries, http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    monkeypatch.setattr(anthropic_client, "_client", lambda: real)
    with pytest.raises(LLMError) as ei:
        anthropic_client.run_analysis("<documents/>", "task", "claude-haiku-5-5")
    assert ei.value.kind == "rate_limit" and calls["n"] == 1


def test_duplicate_passages_sent_once_but_stay_citable():
    text = "Kaldvik's propane units are priced about 10% below Thermira's equivalent models, according to installer surveys in 2025."
    docs = [
        PromptDocument("D1", "A", "a.txt", "Document", "", "", [PromptPassage("D1-1", "¶1", text), PromptPassage("D1-2", "¶2", "Short.")]),
        PromptDocument("D2", "B", "b.txt", "Document", "", "", [PromptPassage("D2-1", "¶1", text), PromptPassage("D2-2", "¶2", "Short.")]),
    ]
    assert duplicate_passages(docs) == {"D2-1": "D1-1"}
    xml = render_documents(docs)
    assert xml.count("priced about 10% below") == 1 and 'duplicate_of="D1-1"' in xml and xml.count("Short.") == 2


def test_usage_endpoint_starts_empty(client):
    u = client.get("/api/usage").json()
    assert u["recordedUsd"] == 0 and u["latest"] is None and u["entries"] == [] and u["budgetUsd"] == 5.0
    assert u["model"] == "claude-haiku-5-5"


def test_schema_has_no_enums_and_choices_are_normalised(client, fake_llm):
    import json

    assert '"enum"' not in json.dumps(anthropic_client.OUTPUT_SCHEMA), "enums enlarge the compiled grammar (Haiku 5.5 400)"
    pid, ids = setup_project(client)
    out = scripted_output(passages(client, pid))
    out.findings[0].impact = "high"
    out.findings[0].category = "Geopolitics"
    out.findings[0].citations[0].relation = "SUPPORTS"
    out.findings[0].citations[1].relation = "agrees"  # unknown -> context, never counted as support
    out.comparison[0].position = "leader"  # unknown -> cell dropped
    fake_llm["output"] = out
    run = wait_for_run(client, live_post(client, pid, body(ids)).json()["run"]["id"])
    assert run["status"] == "completed"
    view = client.get(f"/api/projects/{pid}").json()
    f1 = next(f for f in view["findings"] if f["id"] == "F1")
    assert f1["impact"] == "High" and f1["category"] == "Market" and f1["confidence"] == "Medium"
    dropped = {d["title"]: d["reason"] for d in view["analysis"]["validation"]["dropped"]}
    assert dropped["Kaldvik · Refrigerant technology"] == "unrecognised position"


def test_schema_probe_requires_confirmation_and_uses_ledger(client, monkeypatch):
    from app.llm.anthropic_client import Usage

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    config.reload_settings()
    monkeypatch.setattr(anthropic_client, "count_prompt_tokens", lambda *a: 4000)
    calls = {"n": 0}

    def probe(model):
        calls["n"] += 1
        return Usage(input_tokens=4000, output_tokens=64)

    monkeypatch.setattr(anthropic_client, "probe_schema", probe)
    r = client.post("/api/ai/schema-probe", json={"confirmedMaxCostUsd": 0})
    assert r.status_code == 428 and calls["n"] == 0
    r = client.post("/api/ai/schema-probe", json={"confirmedMaxCostUsd": 0.001}).json()
    assert r["ok"] and calls["n"] == 1 and r["costUsd"] == pytest.approx((4000 * 0.1 + 64 * 0.5) / 1e6)
    assert client.get("/api/usage").json()["entries"][0]["note"] == "schema probe"


def _expanded_size(schema):
    import json

    defs = schema.get("$defs", {})

    def inline(n):
        if isinstance(n, dict):
            if "$ref" in n:
                return inline(defs[n["$ref"].split("/")[-1]])
            return {k: inline(v) for k, v in n.items() if k != "$defs"}
        return [inline(v) for v in n] if isinstance(n, list) else n

    def count(n):
        o = p = 0
        if isinstance(n, dict):
            if n.get("type") == "object":
                o, p = 1, len(n.get("properties", {}))
            for v in n.values():
                a, b = count(v)
                o, p = o + a, p + b
        elif isinstance(n, list):
            for v in n:
                a, b = count(v)
                o, p = o + a, p + b
        return o, p

    e = inline(schema)
    text = json.dumps(e)
    return count(e), text


def test_wire_schema_is_flat():
    (objects, props), text = _expanded_size(anthropic_client.OUTPUT_SCHEMA)
    assert (objects, props) == (2, 15), "2 object shapes / 15 properties (was 19 / 88)"
    for banned in ('"enum"', '"anyOf"', '"oneOf"', '"allOf"', '"pattern"', '"format"', '"minItems"', '"const"'):
        assert banned not in text, banned
    req = anthropic_client.OUTPUT_SCHEMA
    assert req["additionalProperties"] is False and set(req["required"]) == set(req["properties"])  # no optional fields


@pytest.mark.parametrize("raw,pid,rel,quote", [
    ("D2-14 | supports | prices rose 6% in 2024", "D2-14", "supports", "prices rose 6% in 2024"),
    ("d1-3 | “priced about 10% below”", "D1-3", "context", "priced about 10% below"),
    ("[D3-2]: contradicts: survey says otherwise", "D3-2", "contradicts", "survey says otherwise"),
    ("no passage id here", "no passage id here", "context", "no passage id here"),
])
def test_parse_citation(raw, pid, rel, quote):
    from app.llm.wire import parse_citation

    c = parse_citation(raw, "context")
    assert (c.passage_id, c.relation, c.quote) == (pid, rel, quote)


def test_wire_round_trip_preserves_every_element(client):
    """Converting the rich analysis to the flat wire format and back loses nothing."""
    from app.llm.wire import from_analysis, to_analysis

    pid, _ = setup_project(client)
    rich = scripted_output(passages(client, pid))
    back, skipped = to_analysis(from_analysis(rich))
    assert skipped == []
    assert back.model_dump() == rich.model_dump()


def test_wire_conversion_reports_unusable_records():
    from app.llm.wire import Record, WireOutput, to_analysis

    R = lambda **kw: Record(**{"key": "", "title": "t", "text": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": [], **kw})  # noqa: E731
    w = WireOutput(takeaway="t", executive_summary="s", recommendations=[], landscape_insights=[], dimensions=[], records=[
        R(kind="rumour", title="Gossip"),
        R(kind="contradiction", title="No comparability", cites=["D1-1 | a", "D2-1 | b"]),
        R(kind="Open question", title="What next?", text="gap", tags=["priority=high"]),
        R(kind="finding", key="F1", title="x", tags=["Impact: High", "category=Pricing"], cites=["D1-1 | quote without relation"]),
        R(kind="connection", title="one-sided", cites=["D1-1 | only one"]),
    ])
    a, skipped = to_analysis(w)
    assert {(x["title"], x["reason"]) for x in skipped} == {("Gossip", "unknown record kind")}
    assert a.contradictions[0].comparability == "unclear", "missing comparability is shown for review, not excluded"
    assert a.open_questions[0].question == "What next?" and a.findings[0].impact == "High" and a.findings[0].category == "Pricing"
    assert a.findings[0].citations[0].relation == "context", "no explicit relation is never treated as support"
    assert a.connections[0].side_b.passage_id == "", "a missing side is left empty for verification to reject, not invented"


def test_extract_json_tolerates_fences():
    from app.llm.wire import extract_json

    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here it is: {"a": {"b": 2}} done') == {"a": {"b": 2}}


def _stream_returning(monkeypatch, text, seen=None):
    msg = SimpleNamespace(stop_reason="end_turn", model="claude-haiku-5-5", content=[SimpleNamespace(type="text", text=text)],
                          usage=SimpleNamespace(input_tokens=8000, output_tokens=2500, cache_read_input_tokens=0, cache_creation_input_tokens=0))

    class Stream:
        def __enter__(self):
            return SimpleNamespace(get_final_message=lambda: msg)

        def __exit__(self, *a):
            return False

    def stream(**kw):
        if seen is not None:
            seen.update(kw)
        return Stream()

    monkeypatch.setattr(anthropic_client, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(stream=stream)))


def test_wire_response_end_to_end_matches_frontend_contract(client, fake_llm, monkeypatch):
    """A flat-format model response goes through the real parser, conversion, citation verification and view
    builder, and yields the same frontend Project as the rich scripted output."""
    from app.llm.wire import Record, from_analysis

    pid, ids = setup_project(client)
    rich = scripted_output(passages(client, pid))
    wire = from_analysis(rich)
    wire.records.append(Record(kind="rumour", key="", title="Unusable", text="", detail="", extra="", tags=[], links=[], cites=[]))
    _stream_returning(monkeypatch, wire.model_dump_json())
    monkeypatch.setattr(anthropic_client, "run_analysis", fake_llm["real_run"])
    run = wait_for_run(client, live_post(client, pid, body(ids)).json()["run"]["id"])
    assert run["status"] == "completed", run
    view = client.get(f"/api/projects/{pid}").json()

    # Same outcomes the rich-format test asserts (see test_api.test_scripted_analysis_validates_citations).
    v = view["analysis"]["validation"]
    assert v["citations"]["rejected"] == 4
    f = {x["id"]: x for x in view["findings"]}
    assert f["F1"]["confidence"] == "High" and f["F2"]["evidenceStatus"] == "partial" and f["F3"]["evidenceStatus"] == "insufficient"
    assert [x["title"] for x in view["contradictions"]] == ["Kaldvik pricing"]
    assert [k["title"] for k in view["connections"]] == ["Price claims diverge"]
    dropped = {d["title"]: d["reason"] for d in v["dropped"]}
    assert dropped["Installations up vs down"].startswith("explained by scope") and dropped["Unusable"] == "unknown record kind"
    comp = {c["name"]: c["id"] for c in view["competitors"]}
    assert view["matrix"][comp["Kaldvik"]]["Refrigerant technology"]["score"] == 4

    # Every key the frontend reads is present (src/data/types.ts Project).
    for key in ("findings", "trends", "connections", "contradictions", "competitors", "matrix", "themes", "implications", "openQuestions",
                "sources", "executiveSummary", "recommendations", "landscapeInsights", "synthesisRun", "researchQuestions", "analysis"):
        assert key in view, key
    excerpts = {e["id"] for s in view["sources"] for e in s["excerpts"]}
    links = [l["excerptId"] for fi in view["findings"] for l in fi["evidence"]]
    links += [view["connections"][0]["a"], view["connections"][0]["b"]] if "a" in view["connections"][0] else []
    assert all(x in excerpts for x in links), "every evidence link the canvas draws resolves to a verified excerpt"


def test_prompt_mode_sends_no_grammar_and_validates_locally(client, monkeypatch):
    from app.llm.wire import from_analysis

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setenv("MERIDIAN_OUTPUT_MODE", "prompt")
    config.reload_settings()
    pid, _ = setup_project(client)
    seen: dict = {}
    _stream_returning(monkeypatch, "```json\n" + from_analysis(scripted_output(passages(client, pid))).model_dump_json() + "\n```", seen)
    res = anthropic_client.run_analysis("<documents/>", "task", "claude-haiku-5-5")
    assert "format" not in seen["output_config"] and '"records"' in seen["messages"][0]["content"][1]["text"]
    assert len(res.output.findings) == 3
    _stream_returning(monkeypatch, '{"takeaway": "only this"}')
    with pytest.raises(LLMError) as ei:
        anthropic_client.run_analysis("<documents/>", "task", "claude-haiku-5-5")
    assert ei.value.kind == "invalid_output" and ei.value.usage.output_tokens == 2500, "billed usage is kept on failure"
