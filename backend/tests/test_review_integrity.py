"""Contradiction comparability, raw-response storage and local revalidation, count semantics and synthetic-source
labelling. All model responses are MOCKED (scripted or replayed); no network."""
import json
import os
import stat
from types import SimpleNamespace

import pytest

from app import config, db
from app.llm import anthropic_client
from app.llm.anthropic_client import LLMError
from app.llm.schema import comparability_of
from app.llm.wire import Record, from_analysis
from tests.conftest import wait_for_run
from tests.test_api import QUESTION, fake_llm, live_post, passages, scripted_output, setup_project  # noqa: F401 (fixture)

# The scope check Claude Haiku 5.5 actually wrote for the Kaldvik pricing pair in live run R2 (2026-10-26),
# which it marked comparable=no. Meridian dropped it as "explained by scope"; it must now be shown for review.
KALDVIK_R2_SCOPE = ("Scope check: both claims concern Kaldvik propane (R290) pricing against Thermira. Claim A gives no date for its price "
                    "comparison and no basis, while claim B is dated to the February 2025 call. The periods cannot be confirmed as the same, "
                    "so they are not comparable.")
SWEDEN_GERMANY_SCOPE = "Claim A covers Sweden in 2024; claim B covers Germany in 2024. Different countries, so the figures are not comparable."


@pytest.mark.parametrize("value,scope,expected", [
    ("yes", "", "comparable"),
    ("comparable", "", "comparable"),
    ("no", SWEDEN_GERMANY_SCOPE, "different_scope"),
    ("different_scope", "Different metric definitions: unit sales versus revenue.", "different_scope"),
    ("no", KALDVIK_R2_SCOPE, "unclear"),           # a "not comparable" verdict that admits comparability was not established
    ("no", "Claim A is undated.", "unclear"),
    ("unclear", "", "unclear"),
    ("", "", "unclear"),                             # missing -> shown for review, never silently excluded
    ("maybe", "", "unclear"),
])
def test_comparability_states(value, scope, expected):
    assert comparability_of(value, scope) == expected


def _replay(monkeypatch, payload: str):
    msg = SimpleNamespace(stop_reason="end_turn", model="claude-haiku-5-5", content=[SimpleNamespace(type="text", text=payload)],
                          usage=SimpleNamespace(input_tokens=4704, output_tokens=10921, cache_read_input_tokens=0, cache_creation_input_tokens=0))

    class Stream:
        def __enter__(self):
            return SimpleNamespace(get_final_message=lambda: msg)

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(anthropic_client, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: Stream())))


def _r2_like_wire(ps) -> str:
    """A flat response shaped like live run R2: the Kaldvik pair marked comparable=no with R2's actual scope check,
    and the Sweden/Germany pair with an established scope difference."""
    k = lambda needle: next(i for i, t in ps.items() if needle in t)  # noqa: E731
    rich = scripted_output(ps)
    w = from_analysis(rich)
    w.records = [r for r in w.records if r.kind != "contradiction"]
    R = lambda **kw: Record(**{"key": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": [], **kw})  # noqa: E731
    w.records += [
        R(kind="contradiction", key="X1", title="Kaldvik's propane pricing relative to Thermira is disputed",
          text="Kaldvik's R290 units are priced about 10% below Thermira's.", detail="Kaldvik prices its propane range at parity with Thermira.",
          extra=KALDVIK_R2_SCOPE, tags=["comparable=no", "severity=Medium", "assessment=Dated price lists from both companies would resolve it."],
          cites=[f"{k('priced about 10% below')} | priced about 10% below Thermira's equivalent models",
                 f"{k('at parity with Thermira')} | Kaldvik prices its propane range at parity with Thermira's models"]),
        R(kind="contradiction", key="X2", title="Installations rising versus falling", text="Swedish installations grew 12% in 2024.",
          detail="German installations fell 46% in 2024.", extra=SWEDEN_GERMANY_SCOPE, tags=["comparable=no", "severity=Low", "assessment=Different markets."],
          cites=[f"{k('grew 12% in 2024')} | Heat pump installations in Sweden grew 12% in 2024",
                 f"{k('fell 46% in 2024')} | German heat pump installations fell 46% in 2024"]),
    ]
    return w.model_dump_json()


def test_kaldvik_visible_for_review_and_sweden_germany_excluded(client, fake_llm, monkeypatch):
    pid, ids = setup_project(client)
    _replay(monkeypatch, _r2_like_wire(passages(client, pid)))
    monkeypatch.setattr(anthropic_client, "run_analysis", fake_llm["real_run"])
    run = wait_for_run(client, live_post(client, pid, {"question": QUESTION, "sourceIds": ids}).json()["run"]["id"])
    assert run["status"] == "completed", run
    view = client.get(f"/api/projects/{pid}").json()
    xs = {x["title"]: x for x in view["contradictions"]}
    kald = xs["Kaldvik's propane pricing relative to Thermira is disputed"]
    assert kald["comparability"] == "unclear" and kald["scopeCheck"] == KALDVIK_R2_SCOPE
    excerpts = {e["id"]: e for s in view["sources"] for e in s["excerpts"]}
    assert kald["claimA"]["excerptId"] in excerpts and kald["claimB"]["excerptId"] in excerpts, "supporting evidence on both sides"
    assert "Installations rising versus falling" not in xs
    dropped = {d["title"]: d["reason"] for d in view["analysis"]["validation"]["dropped"]}
    assert dropped["Installations rising versus falling"].startswith("explained by scope")


def test_raw_response_saved_privately_and_revalidated_without_ai(client, fake_llm, monkeypatch):
    pid, ids = setup_project(client)
    payload = _r2_like_wire(passages(client, pid))
    _replay(monkeypatch, payload)
    monkeypatch.setattr(anthropic_client, "run_analysis", fake_llm["real_run"])
    r1 = wait_for_run(client, live_post(client, pid, {"question": QUESTION, "sourceIds": ids}).json()["run"]["id"])
    assert r1["rawSaved"] and r1["schemaHash"] == anthropic_client.SCHEMA_HASH and r1["promptVersion"] == config.PROMPT_VERSION
    with db.connect() as conn:
        row = conn.execute("SELECT raw_output, raw_format, output_mode FROM runs WHERE id=?", (r1["id"],)).fetchone()
    assert json.loads(row["raw_output"]) == json.loads(payload) and row["raw_format"] == "wire-v1" and row["output_mode"] == "schema"

    # The raw response (which quotes source text) is never returned by the API.
    for path in (f"/api/runs/{r1['id']}", f"/api/projects/{pid}/runs", f"/api/projects/{pid}", "/api/usage"):
        assert "raw_output" not in client.get(path).text and '"records"' not in client.get(path).text

    # Analyst review on R1, then a local re-check: no AI call, no charge, labelled, review carried (finding unchanged).
    client.put(f"/api/projects/{pid}/reviews/F1", json={"status": "verified", "by": "QA"})
    calls_before, usage_before = fake_llm["calls"], client.get("/api/usage").json()
    monkeypatch.setattr(anthropic_client, "_client", lambda: pytest.fail("revalidation must not contact Anthropic"))
    r2 = client.post(f"/api/runs/{r1['id']}/revalidate")
    assert r2.status_code == 201, r2.text
    r2 = r2.json()
    assert r2["label"] == "R2" and r2["revalidatedFrom"] == "R1" and r2["usage"]["costUsd"] == 0 and r2["usage"]["inputTokens"] == 0
    assert fake_llm["calls"] == calls_before and client.get("/api/usage").json()["recordedUsd"] == usage_before["recordedUsd"]
    view = client.get(f"/api/projects/{pid}").json()
    assert view["analysis"]["run"]["id"] == r2["id"] and len(view["contradictions"]) == 1
    assert client.get(f"/api/projects/{pid}/reviews").json()["reviews"]["F1"]["carriedFrom"] == "R1"


def test_runs_without_raw_response_cannot_be_rechecked(client):
    pid, ids = setup_project(client)
    run = wait_for_run(client, client.post(f"/api/projects/{pid}/analysis", json={"question": QUESTION, "sourceIds": ids, "provider": "mock"}).json()["run"]["id"])
    with db.connect() as conn:
        conn.execute("UPDATE runs SET raw_output=NULL WHERE id=?", (run["id"],))
    r = client.post(f"/api/runs/{run['id']}/revalidate")
    assert r.status_code == 409 and "before Meridian Intelligence saved raw responses" in r.json()["detail"]


def test_database_is_owner_only(client):
    setup_project(client)
    path = config.settings.db_path
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700


def test_schema_errors_do_not_echo_source_text(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    config.reload_settings()
    secret = "CONFIDENTIAL-PASSAGE-TEXT-12345"
    _replay(monkeypatch, json.dumps({"takeaway": secret, "executive_summary": 5}))
    with pytest.raises(LLMError) as ei:
        anthropic_client.run_analysis("<documents/>", "task", "claude-haiku-5-5")
    assert ei.value.kind == "invalid_output" and secret not in ei.value.message and "executive_summary" in ei.value.message


def test_counts_distinguish_occurrences_from_unique_passages_and_flag_synthetic_sources(client, fake_llm):
    pid, ids = setup_project(client)
    fake_llm["output"] = scripted_output(passages(client, pid))
    wait_for_run(client, live_post(client, pid, {"question": QUESTION, "sourceIds": ids}).json()["run"]["id"])
    view = client.get(f"/api/projects/{pid}").json()
    c = view["analysis"]["validation"]["citations"]
    excerpt_passages = {e["passageId"] for s in view["sources"] for e in s["excerpts"]}
    assert c["uniquePassages"] == len(excerpt_passages) < c["valid"], c
    assert view["analysis"]["syntheticSources"] == ["D1", "D2", "D3"]
    assert all(s["synthetic"] and "Synthetic sample document" in s["warnings"][0] for s in view["sources"])
    assert view["mode"] == "live" and view["analysis"]["run"]["isMock"] is False, "real analysis, synthetic inputs: both stated"


# ── Analyst decisions on contradictions ───────────────────────────────────────


def _live_with_kaldvik(client, fake_llm, monkeypatch):
    pid, ids = setup_project(client)
    ps = passages(client, pid)
    payload = json.loads(_r2_like_wire(ps))
    for r in payload["records"]:  # the model sometimes repeats the UI's claim labels
        if r["kind"] == "contradiction":
            r["text"], r["detail"] = "Claim A: " + r["text"], "claim B - " + r["detail"]
    _replay(monkeypatch, json.dumps(payload))
    monkeypatch.setattr(anthropic_client, "run_analysis", fake_llm["real_run"])
    run = wait_for_run(client, live_post(client, pid, {"question": QUESTION, "sourceIds": ids}).json()["run"]["id"])
    assert run["status"] == "completed", run
    return pid, run


def test_claim_labels_stripped_for_display_only(client, fake_llm, monkeypatch):
    pid, run = _live_with_kaldvik(client, fake_llm, monkeypatch)
    x = client.get(f"/api/projects/{pid}").json()["contradictions"][0]
    assert x["claimA"]["text"].startswith("Kaldvik's R290 units") and x["claimB"]["text"].startswith("Kaldvik prices its propane")
    with db.connect() as conn:
        stored = json.loads(conn.execute("SELECT analysis FROM runs WHERE id=?", (run["id"],)).fetchone()["analysis"])
    assert stored["contradictions"][0]["claimA"]["text"].startswith("Claim A: "), "stored analysis is unchanged"


def test_contradiction_decisions_persist_and_stay_separate_from_ai(client, fake_llm, monkeypatch):
    pid, run = _live_with_kaldvik(client, fake_llm, monkeypatch)
    x = client.get(f"/api/projects/{pid}").json()["contradictions"][0]
    assert x["resolution"] == "Unresolved" and x["review"] is None
    url = f"/api/projects/{pid}/contradiction-reviews/{x['id']}"

    assert client.put(url, json={"status": "Explained", "note": " "}).status_code == 422, "explaining a conflict needs a justification"
    assert client.put(url, json={"status": "Under review", "by": "A. Analyst", "runId": run["id"]}).status_code == 200
    after = client.get(f"/api/projects/{pid}").json()["contradictions"][0]
    assert after["resolution"] == "Under review" and after["review"]["by"] == "A. Analyst"

    note = "Price lists show the review compares list prices; the CEO compared net prices."
    assert client.put(url, json={"status": "Explained", "note": note, "by": "A. Analyst"}).status_code == 200
    final = client.get(f"/api/projects/{pid}").json()["contradictions"][0]
    assert final["resolution"] == "Explained" and final["review"]["note"] == note
    assert final["assessment"] == x["assessment"] and final["scopeCheck"] == x["scopeCheck"], "AI assessment is not overwritten"

    assert client.put(url, json={"status": "Unresolved", "runId": "run_stale"}).status_code == 409
    assert client.put(f"/api/projects/{pid}/contradiction-reviews/X9", json={"status": "Unresolved"}).status_code == 404

    # A local re-check produces the same two quotations, so the decision carries over and says where from.
    rc = client.post(f"/api/runs/{run['id']}/revalidate").json()
    carried = client.get(f"/api/projects/{pid}").json()["contradictions"][0]
    assert carried["resolution"] == "Explained" and carried["review"]["carriedFrom"] == run["label"] and rc["revalidatedFrom"] == run["label"]


def test_contradiction_decision_not_carried_when_evidence_changes(client, fake_llm, monkeypatch):
    from app.pipeline import contradiction_fingerprint

    ev = {"E1": {"sourceId": "D1", "quote": "priced about 10% below"}, "E2": {"sourceId": "D2", "quote": "at parity"},
          "E3": {"sourceId": "D2", "quote": "at parity with Thermira's models"}}
    a = contradiction_fingerprint({"claimA": {"evidence": "E1"}, "claimB": {"evidence": "E2"}}, ev)
    b = contradiction_fingerprint({"claimA": {"evidence": "E2"}, "claimB": {"evidence": "E1"}}, ev)
    c = contradiction_fingerprint({"claimA": {"evidence": "E1"}, "claimB": {"evidence": "E3"}}, ev)
    assert a == b != c, "same quotations in either order match; a different quotation does not"


def test_finding_decisions_persist(client, fake_llm, monkeypatch):
    pid, run = _live_with_kaldvik(client, fake_llm, monkeypatch)
    for fid, status in (("F1", "verified"), ("F2", "rejected"), ("F3", "flagged")):
        assert client.put(f"/api/projects/{pid}/reviews/{fid}", json={"status": status, "note": f"{status} by test", "by": "QA"}).status_code == 200
    rv = client.get(f"/api/projects/{pid}/reviews").json()
    assert {k: v["status"] for k, v in rv["reviews"].items()} == {"F1": "verified", "F2": "rejected", "F3": "flagged"}
    assert rv["reviews"]["F2"]["note"] == "rejected by test"
