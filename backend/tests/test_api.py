"""End-to-end API tests. Model responses are MOCKED (scripted fakes or the offline mock
provider); no live Anthropic request is made here."""
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app import config
from app.llm import anthropic_client
from app.llm.anthropic_client import LLMError, LLMResult, Usage
from app.llm.schema import (
    AnalysisOutput, Citation, ClaimOut, ComparisonCellOut, CompetitorOut, ConnectionOut, ContradictionOut, FindingOut,
    ImplicationOut, OpenQuestionOut, TrendOut,
)
from tests.conftest import SAMPLE_DOCS, upload, wait_for_run

DEMO_NAMES = ("Voltaris", "Shenlong", "Aurelia", "Nordhavn", "Kestrel", "Castellan", "Arktis", "Ampera")
QUESTION = "How is competition in Nordic and German heat pumps changing, and what does it mean for Thermira?"


def new_project(client, name="Heat pump competition"):
    r = client.post("/api/projects", json={"name": name, "owner": "Test Analyst", "question": QUESTION, "allowDuplicateName": True})
    assert r.status_code == 201, r.text
    return r.json()


def passages(client, pid):
    out = {}
    for s in client.get(f"/api/projects/{pid}/sources").json():
        for p in client.get(f"/api/projects/{pid}/sources/{s['id']}").json()["passages"]:
            out[p["id"]] = p["text"]
    return out


def pid_with(ps, needle):
    return next(k for k, v in ps.items() if needle in v)


def scripted_output(ps) -> AnalysisOutput:
    """A model response with deliberate errors: a fabricated quote, an unknown passage, a scope-explained
    'contradiction', a same-document connection and an unsupported comparison cell."""
    a = pid_with(ps, "priced about 10% below")
    b = pid_with(ps, "at parity with Thermira")
    c = pid_with(ps, "grew 12% in 2024")
    d = pid_with(ps, "fell 46% in 2024")
    e = pid_with(ps, "Solenne had the highest")
    f = pid_with(ps, "Kaldvik launched a full R290 range")
    cite = lambda pid, q, rel="supports": Citation(passage_id=pid, quote=q, relation=rel)  # noqa: E731
    return AnalysisOutput(
        takeaway="Kaldvik is pressuring Thermira on refrigerant technology and possibly price.",
        executive_summary="Summary.",
        findings=[
            FindingOut(key="F1", title="Kaldvik led the move to propane refrigerants", statement="Kaldvik launched R290 in Oct 2024.",
                       category="Technology", impact="High", companies=["Kaldvik", "Thermira"], interpretation="First-mover edge.",
                       citations=[cite(f, "Kaldvik launched a full R290 range in October 2024"),
                                  cite(b, "Management acknowledged that Kaldvik reached market with R290 products first"),
                                  cite(a, "Kaldvik's new propane (R290) units are priced about 10% below Thermira's equivalent models", "context")]),
            FindingOut(key="F2", title="Thermira margins under pressure", statement="Gross margin fell to 31%.", category="Pricing",
                       impact="High", companies=["Thermira"], interpretation="Price competition.",
                       citations=[cite(pid_with(ps, "Gross margin declined"), "Gross margin declined to 31% from 34% a year earlier"),
                                  cite(pid_with(ps, "Gross margin declined"), "Gross margin collapsed to 20% amid a price war")]),
            FindingOut(key="F3", title="Fabricated finding", statement="Every company is bankrupt.", category="Market", impact="Low",
                       companies=[], interpretation="n/a", citations=[cite("D99-1", "Every company is bankrupt and insolvent today")]),
        ],
        trends=[TrendOut(title="Shift to low-GWP refrigerants", description="Reported shift.", direction="Accelerating",
                         horizon="2024–2026", finding_keys=["F1"], citations=[cite(f, "The shift to low-GWP refrigerants is accelerating")]),
                TrendOut(title="Invented trend", description="x", direction="Emerging", horizon="Not stated", finding_keys=[],
                         citations=[cite(c, "installations tripled in every Nordic market")])],
        connections=[
            ConnectionOut(title="Price claims diverge", kind="challenges", description="d", strength="High",
                          side_a=cite(a, "priced about 10% below Thermira's equivalent models"),
                          side_b=cite(b, "Kaldvik prices its propane range at parity with Thermira's models")),
            ConnectionOut(title="Same document", kind="complements", description="d", strength="Low",
                          side_a=cite(c, "Heat pump installations in Sweden grew 12% in 2024"),
                          side_b=cite(a, "Average installed prices for air-to-water systems fell 6% in 2024")),
        ],
        contradictions=[
            ContradictionOut(title="Kaldvik pricing", claim_a=ClaimOut(summary="10% below", citation=cite(a, "priced about 10% below Thermira's equivalent models")),
                             claim_b=ClaimOut(summary="at parity", citation=cite(b, "Kaldvik prices its propane range at parity with Thermira's models")),
                             scope_check="Both describe current propane range pricing.", comparability="comparable", severity="Medium", assessment="Check price lists."),
            ContradictionOut(title="Installations up vs down", claim_a=ClaimOut(summary="Sweden +12%", citation=cite(c, "Heat pump installations in Sweden grew 12% in 2024")),
                             claim_b=ClaimOut(summary="Germany -46%", citation=cite(d, "German heat pump installations fell 46% in 2024")),
                             scope_check="Sweden vs Germany: different markets.", comparability="different_scope", severity="Low", assessment="Different geographies."),
        ],
        competitors=[
            CompetitorOut(name="Thermira", segment="Market leader", hq="Not stated", summary="Leader.", citations=[cite(c, "Thermira remained the market leader in Sweden")]),
            CompetitorOut(name="Kaldvik", segment="Challenger", hq="Not stated", summary="Challenger.", citations=[cite(f, "Kaldvik launched a full R290 range")]),
            CompetitorOut(name="Solenne", segment="Brand", hq="Not stated", summary="Brand.", citations=[cite(e, "Solenne had the highest unprompted brand recognition")]),
        ],
        comparison_dimensions=["Refrigerant technology", "Brand recognition"],
        comparison=[
            ComparisonCellOut(competitor="Kaldvik", dimension="Refrigerant technology", position="advantage", label="R290 first",
                              signal="Launched first.", citations=[cite(f, "Kaldvik launched a full R290 range in October 2024")]),
            ComparisonCellOut(competitor="Thermira", dimension="Refrigerant technology", position="gap", label="R290 in 2026",
                              signal="Later.", citations=[cite(f, "Thermira expects to complete its R290 transition in 2026")]),
            ComparisonCellOut(competitor="Solenne", dimension="Brand recognition", position="advantage", label="Highest recall",
                              signal="27%.", citations=[cite(e, "Solenne had the highest unprompted brand recognition among heat pump brands at 27%")]),
            ComparisonCellOut(competitor="Nobody", dimension="Brand recognition", position="gap", label="x", signal="x",
                              citations=[cite(e, "Solenne had the highest unprompted brand recognition")]),
            ComparisonCellOut(competitor="Kaldvik", dimension="Brand recognition", position="gap", label="Unsupported", signal="x",
                              citations=[cite(e, "Kaldvik is unknown to most homeowners in Germany today")]),
        ],
        landscape_insights=["Kaldvik leads on refrigerants."],
        implications=[ImplicationOut(title="Accelerate R290", description="d", label="Product strategy", horizon="Near term", finding_keys=["F1"]),
                      ImplicationOut(title="Orphan", description="d", label="Risk", horizon="Mid term", finding_keys=["F9"])],
        open_questions=[OpenQuestionOut(question="Actual price lists?", why="Conflicting claims.", suggested_sources="Installer quotes", priority="High")],
        recommendations=["Collect price lists."],
    )


@pytest.fixture
def fake_llm(monkeypatch):
    """Enables the 'anthropic' provider with a fake key and a scripted response; no network."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    config.reload_settings()
    state = {"calls": 0, "output": None, "error": None, "counted": 3000, "count_calls": 0, "real_run": anthropic_client.run_analysis}

    def fake_count(documents_xml, task, model):
        state["count_calls"] += 1
        if isinstance(state["counted"], Exception):
            raise state["counted"]
        return state["counted"]

    def fake_run(documents_xml, task, model, max_tokens=None):
        state["calls"] += 1
        state["xml"] = documents_xml
        if state["error"]:
            raise state["error"]
        return LLMResult(output=state["output"], usage=Usage(input_tokens=12000, output_tokens=3000, served_by=model))

    monkeypatch.setattr(anthropic_client, "run_analysis", fake_run)
    monkeypatch.setattr(anthropic_client, "count_prompt_tokens", fake_count)
    return state


def live_post(client, pid, body):
    """Starts a live (fake-model) run the way the UI does: estimate first, then confirm that maximum."""
    est = client.post(f"/api/projects/{pid}/analysis/estimate", json={k: body[k] for k in ("question", "sourceIds")}).json()
    return client.post(f"/api/projects/{pid}/analysis", json={**body, "confirmedMaxCostUsd": est["maxCostUsd"]})


def setup_project(client):
    p = new_project(client)
    r = upload(client, p["id"], *SAMPLE_DOCS)
    assert r.status_code == 201 and len(r.json()["accepted"]) == 3, r.text
    return p["id"], [s["id"] for s in r.json()["accepted"]]


def test_upload_inspect_and_stable_ids(client):
    pid, ids = setup_project(client)
    assert ids == ["D1", "D2", "D3"]
    detail = client.get(f"/api/projects/{pid}/sources/D2").json()
    assert detail["passages"][0]["id"] == "D2-1" and detail["kind"] == "docx"
    before = passages(client, pid)

    bad = client.post(f"/api/projects/{pid}/sources", files=[("files", ("evil.exe", b"MZ", "application/octet-stream")),
                                                              ("files", ("../../x.txt", b"Plain text that is fine to upload here.", "text/plain"))])
    body = bad.json()
    assert [r["filename"] for r in body["rejected"]] == ["evil.exe"]
    assert body["accepted"][0]["filename"] == "x.txt" and body["accepted"][0]["id"] == "D4"

    dup = upload(client, pid, SAMPLE_DOCS[0]).json()
    assert "already uploaded as D1" in dup["rejected"][0]["error"]

    assert client.delete(f"/api/projects/{pid}/sources/D2").status_code == 204
    again = upload(client, pid, SAMPLE_DOCS[1]).json()
    assert again["accepted"][0]["id"] == "D5", "IDs are never reused after removal"
    after = passages(client, pid)
    assert all(after[k] == v for k, v in before.items() if not k.startswith("D2-")), "evidence IDs stay stable"


def test_scripted_analysis_validates_citations(client, fake_llm):
    pid, ids = setup_project(client)
    fake_llm["output"] = scripted_output(passages(client, pid))
    r = live_post(client, pid, {"question": QUESTION, "questionId": "RQ1", "sourceIds": ids, "model": "claude-haiku-5-5"})
    assert r.status_code == 202, r.text
    run = wait_for_run(client, r.json()["run"]["id"])
    assert run["status"] == "completed", run
    assert run["usage"]["costUsd"] == pytest.approx((12000 * 0.10 + 3000 * 0.50) / 1e6)
    assert run["usage"]["countedInputTokens"] == 3000 and run["usage"]["maxCostUsd"] > run["usage"]["costUsd"]

    view = client.get(f"/api/projects/{pid}").json()
    a = view["analysis"]
    assert a["state"] == "complete" and a["run"]["model"] == "claude-haiku-5-5"
    v = a["validation"]
    assert v["citations"]["rejected"] == 4  # fabricated quote, unknown passage, invented trend, unsupported cell
    reasons = {x["reason"] for x in v["rejected"]}
    assert reasons == {"unknown passage ID", "quotation not found in the cited document"}

    f = {x["id"]: x for x in view["findings"]}
    assert f["F1"]["evidenceStatus"] == "validated" and f["F1"]["confidence"] == "High"  # 2 independent supporting sources
    assert f["F2"]["evidenceStatus"] == "partial" and f["F2"]["confidence"] == "Medium"
    assert f["F3"]["evidenceStatus"] == "insufficient" and f["F3"]["evidence"] == [] and f["F3"]["confidence"] == "Low"
    assert "confidenceScore" not in f["F1"], "no invented numeric confidence"

    # Every displayed evidence link resolves to an excerpt whose highlight is verbatim source text.
    ps = passages(client, pid)
    excerpts = {e["id"]: e for s in view["sources"] for e in s["excerpts"]}
    for fi in view["findings"]:
        for link in fi["evidence"]:
            ex = excerpts[link["excerptId"]]
            assert ex["highlight"] in ps[ex["passageId"]]
            assert link["excerptId"].split("-")[0] == ex["sourceId"]

    assert [t["title"] for t in view["trends"]] == ["Shift to low-GWP refrigerants"]
    assert [k["title"] for k in view["connections"]] == ["Price claims diverge"]
    assert [x["title"] for x in view["contradictions"]] == ["Kaldvik pricing"]
    dropped = {d["title"]: d["reason"] for d in a["validation"]["dropped"]}
    assert dropped["Installations up vs down"].startswith("explained by scope")
    assert "same document" in dropped["Same document"]
    assert [i["title"] for i in view["implications"]] == ["Accelerate R290"]
    comp = {c["name"]: c["id"] for c in view["competitors"]}
    assert view["matrix"][comp["Kaldvik"]]["Refrigerant technology"]["score"] == 4
    assert "Brand recognition" not in view["matrix"][comp["Kaldvik"]], "unsupported cell omitted"
    assert view["themes"] == ["Refrigerant technology", "Brand recognition"]
    assert view["synthesisRun"]["coverage"] == 100
    assert view["researchQuestions"][0]["status"] == "Answered"


def test_reviews_persist_and_only_carry_over_when_unchanged(client, fake_llm):
    pid, ids = setup_project(client)
    out = scripted_output(passages(client, pid))
    fake_llm["output"] = out
    body = {"question": QUESTION, "sourceIds": ids, "model": "claude-haiku-5-5"}
    run1 = wait_for_run(client, live_post(client, pid, body).json()["run"]["id"])
    assert client.put(f"/api/projects/{pid}/reviews/F1", json={"status": "verified", "note": "Checked against call notes", "by": "T. A."}).status_code == 200
    client.put(f"/api/projects/{pid}/reviews/F2", json={"status": "flagged", "by": "T. A."})
    rv = client.get(f"/api/projects/{pid}/reviews").json()
    assert rv["runId"] == run1["id"] and rv["reviews"]["F1"]["note"] == "Checked against call notes"

    # Identical inputs: saved result returned, no new model call.
    again = client.post(f"/api/projects/{pid}/analysis", json=body).json()
    assert again["cached"] is True and fake_llm["calls"] == 1

    # Forced re-run where F2's interpretation changed: F1 carries over, F2 must be re-reviewed.
    out2 = out.model_copy(deep=True)
    out2.findings[1].interpretation = "Warranty costs, not price, explain most of the decline."
    fake_llm["output"] = out2
    run2 = wait_for_run(client, live_post(client, pid, {**body, "force": True}).json()["run"]["id"])
    assert run2["id"] != run1["id"] and fake_llm["calls"] == 2
    rv2 = client.get(f"/api/projects/{pid}/reviews").json()
    assert rv2["runId"] == run2["id"]
    assert rv2["reviews"]["F1"]["status"] == "verified" and rv2["reviews"]["F1"]["carriedFrom"] == "R1"
    assert "F2" not in rv2["reviews"], "changed finding is not silently approved"

    stale = client.put(f"/api/projects/{pid}/reviews/F1", json={"status": "rejected", "runId": run1["id"]})
    assert stale.status_code == 409


def test_api_errors_are_reported_on_the_run(client, fake_llm):
    pid, ids = setup_project(client)
    fake_llm["error"] = LLMError("rate_limit", "Rate limited by the Anthropic API (429).")
    run = wait_for_run(client, live_post(client, pid, {"question": QUESTION, "sourceIds": ids}).json()["run"]["id"])
    assert run["status"] == "failed" and run["errorKind"] == "rate_limit" and "429" in run["error"]
    usage = client.get("/api/usage").json()
    assert usage["entries"][0]["status"] == "released" and usage["remainingUsd"] == pytest.approx(5.0), "a 429 is not billed"
    view = client.get(f"/api/projects/{pid}").json()
    assert view["analysis"]["state"] == "failed" and view["findings"] == []


def test_request_validation_errors(client, monkeypatch):
    pid, ids = setup_project(client)
    r = client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids})
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    assert client.post(f"/api/projects/{pid}/analysis", json={"question": "short", "sourceIds": ids, "provider": "mock"}).status_code == 422
    assert client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": [], "provider": "mock"}).status_code == 422
    assert client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ["D42"], "provider": "mock"}).status_code == 404
    monkeypatch.setenv("MERIDIAN_ALLOW_MOCK", "false")
    config.reload_settings()
    assert client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "provider": "mock"}).status_code == 403


def test_mock_workflow_independent_of_demo(client):
    pid, ids = setup_project(client)
    r = client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "provider": "mock"})
    run = wait_for_run(client, r.json()["run"]["id"])
    assert run["status"] == "completed" and run["isMock"] and run["usage"]["costUsd"] == 0
    view = client.get(f"/api/projects/{pid}").json()
    assert view["mode"] == "live" and view["analysis"]["run"]["modelLabel"] == "Mock (no AI)"
    assert view["findings"], "mock produces findings from the uploaded text"
    blob = str(view)
    assert not any(n in blob for n in DEMO_NAMES)
    assert {s["id"] for s in view["sources"]} == {"D1", "D2", "D3"}


def test_sdk_errors_map_to_clear_messages(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    config.reload_settings()
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    cases = [
        (anthropic.AuthenticationError("bad key", response=httpx2.Response(401, request=req), body=None), "auth"),
        (anthropic.RateLimitError("slow down", response=httpx2.Response(429, request=req), body=None), "rate_limit"),
        (anthropic.APIConnectionError(request=req), "connection"),
        (anthropic.APITimeoutError(request=req), "timeout"),
        (anthropic.BadRequestError("bad", response=httpx2.Response(400, request=req),
                                   body={"error": {"message": "max_tokens too large"}}), "bad_request"),
    ]
    for exc, kind in cases:
        class Stream:
            def __enter__(self):
                raise exc

            def __exit__(self, *a):
                return False

        fake = SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: Stream()),
                               beta=SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: Stream())))
        monkeypatch.setattr(anthropic_client, "_client", lambda: fake)
        with pytest.raises(LLMError) as ei:
            anthropic_client.run_analysis("<documents/>", "task", "claude-haiku-5-5")
        assert ei.value.kind == kind, (kind, ei.value.kind)


def _fake_message(text: str, stop: str = "end_turn"):
    return SimpleNamespace(
        stop_reason=stop, model="claude-haiku-5-5", content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0),
    )


@pytest.mark.parametrize("text,stop,kind", [("not json", "end_turn", "invalid_output"), ('{"takeaway": 1}', "end_turn", "invalid_output"),
                                            ("{", "max_tokens", "truncated"), ("", "refusal", "refusal")])
def test_bad_model_output_is_rejected(monkeypatch, text, stop, kind):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    config.reload_settings()
    seen = {}

    class Stream:
        def __enter__(self):
            return SimpleNamespace(get_final_message=lambda: _fake_message(text, stop))

        def __exit__(self, *a):
            return False

    def stream(**kw):
        seen.update(kw)
        return Stream()

    fake = SimpleNamespace(messages=SimpleNamespace(stream=stream), beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    monkeypatch.setattr(anthropic_client, "_client", lambda: fake)
    with pytest.raises(LLMError) as ei:
        anthropic_client.run_analysis("<documents/>", "task", "claude-haiku-5-5")
    assert ei.value.kind == kind
    assert seen["output_config"]["format"]["type"] == "json_schema" and "fallbacks" not in seen  # Haiku: no server-side fallback


def test_adversarial_source_is_escaped_in_the_prompt(client, fake_llm):
    pid, _ = setup_project(client)
    up = upload(client, pid, "adversarial-installer-note.txt").json()["accepted"][0]
    fake_llm["output"] = AnalysisOutput(
        takeaway="t", executive_summary="s", findings=[], trends=[], connections=[], contradictions=[], competitors=[],
        comparison_dimensions=[], comparison=[], landscape_insights=[], implications=[], open_questions=[], recommendations=[])
    run = wait_for_run(client, live_post(client, pid, {"question": QUESTION, "sourceIds": [up["id"]]}).json()["run"]["id"])
    assert run["status"] == "completed"
    xml = fake_llm["xml"]
    assert "<system>" not in xml and xml.count("</document>") == 1


def test_evaluation_requires_measurements(client):
    pid, ids = setup_project(client)
    run = wait_for_run(client, client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "provider": "mock"}).json()["run"]["id"])
    client.post(f"/api/projects/{pid}/timings", json={"phase": "verification", "seconds": 600})
    m = client.get(f"/api/projects/{pid}/evaluation").json()
    assert m["measured"]["verificationS"] == 600 and m["hypothesisPct"] == 30
    partial = client.post(f"/api/projects/{pid}/evaluation", json={"runId": run["id"], "verificationMin": 10}).json()
    assert partial["reductionPct"] is None and partial["complete"] is False
    full = client.post(f"/api/projects/{pid}/evaluation", json={
        "runId": run["id"], "manualBaselineMin": 120, "setupMin": 10, "aiProcessingS": 120, "verificationMin": 30, "correctionMin": 20,
        "citationsChecked": 20, "citationsIncorrect": 1}).json()
    assert full["assistedTotalMin"] == 62 and full["reductionPct"] == pytest.approx(48.3)
    assert client.post(f"/api/projects/{pid}/evaluation", json={"citationsChecked": 1, "citationsIncorrect": 2}).status_code == 422


def test_project_crud_and_questions(client):
    p = new_project(client, "Market entry Poland")
    pid = p["id"]
    assert p["researchQuestions"][0]["id"] == "RQ1"
    v = client.post(f"/api/projects/{pid}/questions", json={"question": "Which installers dominate the Polish retrofit market?"}).json()
    assert [q["id"] for q in v["researchQuestions"]] == ["RQ1", "RQ2"]
    v = client.patch(f"/api/projects/{pid}/questions/RQ2", json={"question": "Which installers lead Polish retrofits?"}).json()
    assert v["researchQuestions"][1]["question"] == "Which installers lead Polish retrofits?"
    v = client.patch(f"/api/projects/{pid}", json={"objective": "Assess entry", "scope": ["Poland", "Retrofit"]}).json()
    assert v["scope"] == ["Poland", "Retrofit"] and v["analysis"]["state"] == "none" and v["findings"] == []
    assert any(x["id"] == pid for x in client.get("/api/projects").json())
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_real_sdk_request_shape(monkeypatch):
    """Drives the real Anthropic SDK through a local mock transport (no network) to check the wire request."""
    import json as _json

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    config.reload_settings()
    captured = {}

    def handler(request):
        captured["headers"] = dict(request.headers)
        captured["body"] = _json.loads(request.content)
        return httpx2.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}})

    real = anthropic.Anthropic(api_key="test-key-not-real", max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    monkeypatch.setattr(anthropic_client, "_client", lambda: real)
    with pytest.raises(LLMError) as ei:
        anthropic_client.run_analysis("<documents>…</documents>", "task", "claude-haiku-5-5")
    assert ei.value.kind == "auth"
    body, headers = captured["body"], captured["headers"]
    assert body["model"] == "claude-haiku-5-5" and body["stream"] is True
    assert body["max_tokens"] == 24000
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"]["effort"] == "medium" and body["output_config"]["format"]["type"] == "json_schema"
    assert "fallbacks" not in body and "anthropic-beta" not in headers, "no server-side fallback to another model"
    assert "temperature" not in body and "top_p" not in body and "top_k" not in body  # rejected by Haiku 5.5
    assert "cache_control" not in body["messages"][0]["content"][0], "prompt caching is off by default"
    assert "test-key-not-real" not in _json.dumps(body)

    # The free token-counting call uses the identical prompt.
    with pytest.raises(LLMError):
        anthropic_client.count_prompt_tokens("<documents>…</documents>", "task", "claude-haiku-5-5")
    assert captured["body"]["model"] == "claude-haiku-5-5" and "max_tokens" not in captured["body"]
    assert captured["body"]["output_config"]["format"]["type"] == "json_schema"


def test_earlier_runs_open_read_only_with_their_own_dossier(client, fake_llm):
    """?run= reopens an earlier completed analysis exactly as saved, with its own review decisions, and nothing is written."""
    import hashlib

    pid, ids = setup_project(client)
    out1 = scripted_output(passages(client, pid))
    out1.executive_summary = "R1 summary: price pressure dominates."
    fake_llm["output"] = out1
    body = {"question": QUESTION, "sourceIds": ids, "model": "claude-haiku-5-5"}
    run1 = wait_for_run(client, live_post(client, pid, body).json()["run"]["id"])
    client.put(f"/api/projects/{pid}/reviews/F1", json={"status": "verified", "note": "R1 decision", "by": "T. A."})
    client.put(f"/api/projects/{pid}/reviews/F2", json={"status": "rejected", "note": "R1 rejected", "by": "T. A."})

    out2 = out1.model_copy(deep=True)
    out2.executive_summary = "R2 summary: warranty costs dominate."
    out2.findings[1].title = "R2-only finding title"
    out2.findings[1].interpretation = "Changed in R2."
    fake_llm["output"] = out2
    run2 = wait_for_run(client, live_post(client, pid, {**body, "force": True}).json()["run"]["id"])
    client.put(f"/api/projects/{pid}/reviews/F2", json={"status": "flagged", "note": "R2 decision", "by": "T. A."})
    calls = fake_llm["calls"]
    db_file = config.settings.db_path
    before = hashlib.sha256(db_file.read_bytes()).hexdigest()

    latest, latest_explicit, old = (client.get(f"/api/projects/{pid}{q}").json() for q in ("", f"?run={run2['id']}", f"?run={run1['id']}"))
    assert latest == latest_explicit, "no run id (or the newest one) gives exactly today's view"
    assert latest["analysis"]["run"]["id"] == run2["id"] and latest["analysis"]["historical"] is False
    assert old["analysis"]["run"]["id"] == run1["id"] and old["analysis"]["historical"] is True
    assert old["analysis"]["latestRun"]["id"] == run2["id"]
    assert old["executiveSummary"].startswith("R1") and latest["executiveSummary"].startswith("R2")
    assert "R2-only finding title" in str(latest["findings"]) and "R2-only finding title" not in str(old["findings"])
    assert old["synthesisRun"]["id"] == "R1" and old["sources"] and old["findings"][0]["evidence"], "citations come with the old run"

    rv_old = client.get(f"/api/projects/{pid}/reviews?run={run1['id']}").json()
    rv_new = client.get(f"/api/projects/{pid}/reviews").json()
    assert rv_old["runId"] == run1["id"] and rv_old["reviews"]["F2"]["note"] == "R1 rejected"
    assert rv_new["runId"] == run2["id"] and rv_new["reviews"]["F2"]["note"] == "R2 decision"

    # Reading history is free and changes nothing.
    assert fake_llm["calls"] == calls and fake_llm["count_calls"] == 1 + 1
    assert hashlib.sha256(db_file.read_bytes()).hexdigest() == before
    # Older runs stay read-only: decisions aimed at them are refused and R1's record is untouched.
    for url, payload in ((f"/api/projects/{pid}/reviews/F1", {"status": "rejected", "runId": run1["id"]}),
                         (f"/api/projects/{pid}/contradiction-reviews/X1", {"status": "Under review", "runId": run1["id"]})):
        assert client.put(url, json=payload).status_code == 409
    assert client.get(f"/api/projects/{pid}/reviews?run={run1['id']}").json() == rv_old

    # Unknown runs, failed runs and another project's runs are not found.
    other, other_ids = setup_project(client)
    fake_llm["error"] = LLMError("overloaded", "Busy")
    failed = wait_for_run(client, live_post(client, other, {**body, "sourceIds": other_ids}).json()["run"]["id"])
    assert failed["status"] == "failed"
    for q in ("run_nope", failed["id"]):
        assert client.get(f"/api/projects/{other}?run={q}").status_code == 404
        assert client.get(f"/api/projects/{other}/reviews?run={q}").status_code == 404
    assert client.get(f"/api/projects/{other}?run={run1['id']}").status_code == 404
    assert client.get(f"/api/projects/{other}/reviews?run={run1['id']}").status_code == 404
