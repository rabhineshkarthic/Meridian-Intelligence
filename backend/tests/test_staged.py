"""Staged analysis, structure-preserving tables, scope, figure and completeness checks. Offline: Claude is replaced by a
scripted stand-in that quotes the passages it is given, so citation verification runs on real document text."""
from __future__ import annotations

import io
import re

import pytest

from tests.conftest import SAMPLE_DOCS, upload, wait_for_run


# ── Pure checks ───────────────────────────────────────────────────────────────


def test_source_and_evidence_scope():
    from app.insight_checks import evidence_scope, source_scope

    assert source_scope("United States") == "US"
    assert source_scope("Global / United States") == "Global"
    assert source_scope("Company-wide (global operations)") == "Company-wide"
    assert source_scope("Germany") == "Other country"
    assert source_scope("—") is None and source_scope("") is None
    assert evidence_scope(["US", "US"])["scope"] == "US"
    assert evidence_scope(["Global", "Company-wide"])["scope"] == "Non-US"
    assert evidence_scope(["US", "Global"])["scope"] == "Mixed"
    assert evidence_scope(["US", None])["scope"] is None
    assert evidence_scope([])["label"] == "No verified support"


def test_figures_missing_from_cited_evidence_are_flagged():
    from app.insight_checks import figures, unsupported_figures

    passages = ["Sales reached 438,487 units, up 20.5 percent year on year.", "Pack prices averaged $108 per kWh."]
    assert unsupported_figures("Q3 2025 sales were 438,487 units (+20.5%) and packs cost $108/kWh.", passages) == []
    assert unsupported_figures("GM booked $7.9 billion of EV charges in 2025.", passages) == ["$7.9"]
    assert "2025" not in figures("In 2025 the market grew 3%.")  # calendar years are not treated as figures


def test_completeness_reports_missing_required_categories():
    from app.insight_checks import SINGLE_PASS_SPEC, completeness, returned_counts

    raw = {"recommendations": ["a", "b"], "landscape_insights": ["x"], "dimensions": [], "records": [{"kind": "finding"}] * 5}
    shown = {"findings": 5, "recommendations": 2, "landscapeInsights": 1}
    c = completeness(SINGLE_PASS_SPEC, returned_counts(raw, "wire-v1"), shown, [])
    by = {r["key"]: r for r in c["categories"]}
    assert by["implications"]["status"] == "missing" and by["openQuestions"]["status"] == "missing"
    assert by["competitors"]["status"] == "none"  # optional and evidence-dependent: reported, not demanded
    assert by["findings"]["status"] == "ok" and by["recommendations"]["returned"] == 2
    assert "Strategic implications" in c["summary"]


# ── Tables keep their structure ───────────────────────────────────────────────


def test_docx_and_markdown_tables_keep_headers_with_rows():
    from docx import Document

    from app.extraction import extract

    d = Document()
    t = d.add_table(rows=3, cols=3)
    for r, row in enumerate([["Metric", "Q2 2025", "Q2 2026"], ["EV sales (units)", "311,079", "247,292"], ["Share (%)", "7.4", "5.8"]]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    buf = io.BytesIO()
    d.save(buf)
    x = extract(buf.getvalue(), "t.docx")
    text = " ".join(p.text for p in x.passages)
    assert "Table 1 columns: Metric | Q2 2025 | Q2 2026." in text and "Row: EV sales (units) | 311,079 | 247,292." in text

    md = "Intro paragraph.\n\n| Brand | Q2 2026 | Q2 2025 |\n| --- | --- | --- |\n| Toyota | 11,826 | 3,639 |\n| Tesla | 124,800 | 143,535 |\n"
    m = extract(md.encode(), "t.md")
    tab = next(p.text for p in m.passages if p.text.startswith("Table 1"))
    assert tab == "Table 1 columns: Brand | Q2 2026 | Q2 2025. Row: Toyota | 11,826 | 3,639. Row: Tesla | 124,800 | 143,535."


def test_web_tables_rejoin_split_figures_and_drop_spacer_cells():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("pws", Path(__file__).resolve().parent.parent / "scripts" / "prepare_web_source.py")
    pws = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pws)
    html = """<article><p>Results.</p><table>
      <tr><td></td><td>Three Months</td><td></td><td>Years Ended</td></tr>
      <tr><td></td><td>2025</td><td>2024</td><td>2025</td><td>2024</td></tr>
      <tr><td>EV strategic realignment(b)</td><td></td><td>5,992</td><td></td><td>—</td><td></td><td>7,914</td><td>—</td></tr>
      <tr><td>Net income</td><td>$</td><td>(3,310</td><td>)</td><td>$</td><td>2,961</td><td>$</td><td>2,697</td><td>$</td><td>6,008</td></tr>
    </table></article>"""
    out = pws.convert(html, "article")
    assert "| EV strategic realignment(b) | 5,992 | — | 7,914 | — |" in out
    assert "| Net income | $(3,310) | $2,961 | $2,697 | $6,008 |" in out


# ── Retrieval ─────────────────────────────────────────────────────────────────


def test_facet_selection_balances_topics_boosts_geography_and_skips_boilerplate():
    from app.llm.prompt import PromptDocument, PromptPassage
    from app.retrieval import select_facets

    def doc(i, texts, scope=""):
        return PromptDocument(id=f"D{i}", title=f"Doc {i}", filename="x", type="Document", date="", publisher="",
                              passages=[PromptPassage(f"D{i}-{n}", "¶", t) for n, t in enumerate(texts, start=1)], scope=scope)

    filler = "market vehicle electric " * 40
    docs = [
        doc(1, [filler + f" variant {n}" for n in range(40)]),  # a large, repetitive document
        doc(2, ["Public charging stations and fast charger ports expanded under NEVI in the United States."] * 1
            + ["Tariffs and federal tax credit repeal changed EV policy in the United States."], scope="US"),
        doc(3, ["Tesla, Ford and Hyundai compete on price; Toyota gained share in the quarter."]),
        doc(4, ["This page is omitted from this research excerpt. Full report: example."]),
    ]
    sel, rep = select_facets(docs, "How is the US EV market evolving?", 1200,
                             {"infrastructure": 0.25, "regulation": 0.25, "competitors": 0.25, "market": 0.25}, ["United States"])
    chosen = set(rep["passageIds"])
    assert {"D2-1", "D2-2", "D3-1"} <= chosen  # charging, policy and competitor passages are not crowded out
    assert "D4-1" not in chosen  # boilerplate (omitted-page note) ranks last
    d1 = next(x for x in rep["perDocument"] if x["id"] == "D1")
    assert d1["passagesSelected"] < 40 and rep["facets"]["infrastructure"]["passages"] >= 1


# ── Staged pipeline with a scripted model ─────────────────────────────────────

PASSAGE = re.compile(r'<passage id="(D\d+-\d+)" location="[^"]*">(.*?)</passage>', re.S)


def _quote(text: str, n: int = 10) -> str:
    return " ".join(text.split()[:n])


class Scripted:
    """Stands in for Claude: returns schema-valid stage output quoting the passages it was given."""

    def __init__(self, count=900, fail_stage=None):
        self.count, self.fail_stage, self.calls, self.counted, self.out_tokens = count, fail_stage, [], [], 500

    def count_prompt_tokens(self, documents_xml, task, model, system=None, schema=None):
        self.counted.append(system)
        return self.count(system) if callable(self.count) else self.count

    def run_stage(self, documents_xml, task, model, system, schema, model_cls, max_tokens):
        from app.llm.anthropic_client import LLMError, StageResult, Usage

        name = model_cls.__name__
        self.calls.append({"stage": name, "xml": documents_xml, "task": task})
        if self.fail_stage == name:
            raise LLMError("connection", "The connection dropped.")
        ps = PASSAGE.findall(documents_xml)
        by_doc: dict[str, list] = {}
        for pid, text in ps:
            by_doc.setdefault(pid.split("-")[0], []).append((pid, text))
        docs = sorted(by_doc)
        cite = lambda d, rel="supports", k=0: f"{by_doc[d][k % len(by_doc[d])][0]} | {rel} | {_quote(by_doc[d][k % len(by_doc[d])][1])}"  # noqa: E731
        if name == "Stage1Out":
            recs = []
            for i in range(6):
                a, b = docs[i % len(docs)], docs[(i + 1) % len(docs)]
                recs.append({"kind": "finding", "key": f"F{i + 1}", "title": f"Finding {i + 1}", "text": "Documented claim.", "detail": "Why it matters.",
                             "extra": "", "tags": ["category=Market", "impact=High", "scope=US" if i % 2 else "scope=Global"], "links": ["Thermira"],
                             "cites": [cite(a, k=i), cite(b, k=i + 1)]})
            data = {"records": recs, "evidence_gaps": ["Charging infrastructure"]}
        elif name == "Stage2Out":
            recs = [{"kind": "competitor", "key": c, "title": c, "text": f"{c} facts.", "detail": "", "extra": "", "tags": ["segment=Heat pumps"],
                     "links": [], "cites": [cite(docs[0])]} for c in ("Thermira", "Kaldvik")]
            recs += [{"kind": "comparison", "key": "Market position", "title": c, "text": f"{c} position.", "detail": "", "extra": "",
                      "tags": ["position=advantage" if c == "Thermira" else "position=gap", "label=Position"], "links": [], "cites": [cite(docs[-1])]}
                     for c in ("Thermira", "Kaldvik")]
            data = {"dimensions": ["Market position"], "landscape_insights": ["Thermira leads."], "limitations": [], "records": recs}
        else:
            data = {"takeaway": "The market is shifting.", "executive_summary": "Summary.", "records": [
                {"kind": "trend", "key": "T1", "title": "Trend", "text": "Pattern.", "detail": "", "extra": "", "tags": ["direction=Emerging"], "links": ["F1"], "cites": [cite(docs[0])]},
                {"kind": "implication", "key": "I1", "title": "Opportunity", "text": "Meaning.", "detail": "", "extra": "", "tags": ["type=opportunity", "area=Pricing", "horizon=Near term"], "links": ["F1"], "cites": []},
                {"kind": "recommendation", "key": "R1", "title": "Do the thing", "text": "Because F1 and F2.", "detail": "", "extra": "", "tags": ["priority=High", "horizon=Near term"], "links": ["F1", "F2"], "cites": []},
                {"kind": "recommendation", "key": "R2", "title": "Unfounded", "text": "No finding behind it.", "detail": "", "extra": "", "tags": [], "links": ["F99"], "cites": []},
                {"kind": "open_question", "key": "Q1", "title": "What next?", "text": "Unresolved.", "detail": "More data.", "extra": "", "tags": ["priority=High", "type=uncertainty"], "links": [], "cites": []},
            ]}
        return StageResult(data=data, usage=Usage(input_tokens=1000, output_tokens=self.out_tokens))


@pytest.fixture
def staged_env(client, monkeypatch):
    from app import config
    from app.llm import anthropic_client

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    config.reload_settings()
    fake = Scripted()
    monkeypatch.setattr(anthropic_client, "count_prompt_tokens", fake.count_prompt_tokens)
    monkeypatch.setattr(anthropic_client, "run_stage", fake.run_stage)
    monkeypatch.setattr(anthropic_client, "run_analysis", lambda *a, **k: pytest.fail("staged analysis must not use the single-pass request"))
    pid = client.post("/api/projects", json={"name": "Staged test", "scope": ["United States"], "question": "How is competition in heat pumps changing?"}).json()["id"]
    assert upload(client, pid, *SAMPLE_DOCS).status_code == 201
    for sid, region in (("D1", "United States"), ("D2", "Company-wide (global operations)"), ("D3", "Germany")):
        client.patch(f"/api/projects/{pid}/sources/{sid}", json={"region": region})
    return client, pid, fake


def _run(client, pid, amount=0.2):
    body = {"question": "How is competition in heat pumps changing?", "sourceIds": ["D1", "D2", "D3"], "analysisMode": "staged", "confirmedMaxCostUsd": amount}
    r = client.post(f"/api/projects/{pid}/analysis", json=body)
    assert r.status_code == 202, r.text
    return wait_for_run(client, r.json()["run"]["id"])


def test_staged_estimate_lists_three_stages(staged_env):
    client, pid, _ = staged_env
    e = client.post(f"/api/projects/{pid}/analysis/estimate", json={"question": "How is competition changing?", "sourceIds": ["D1", "D2", "D3"], "analysisMode": "staged"}).json()
    assert [s["key"] for s in e["stages"]] == ["findings", "benchmark", "synthesis"]
    assert e["maxCostUsd"] == pytest.approx(sum(s["maxCostUsd"] for s in e["stages"]), abs=1e-6)
    assert e["analysisMode"] == "staged" and not e["longContext"]


def test_staged_run_builds_verified_findings_benchmark_and_linked_recommendations(staged_env):
    client, pid, fake = staged_env
    run = _run(client, pid)
    assert run["status"] == "completed", run.get("error")
    assert [c["stage"] for c in fake.calls] == ["Stage1Out", "Stage2Out", "Stage3Out"]
    assert 'scope="US"' in fake.calls[0]["xml"] and 'scope="Other country"' in fake.calls[0]["xml"]  # geography reaches the model
    assert "<verified_findings>" in fake.calls[1]["task"] and "<competitor_benchmark>" in fake.calls[2]["task"]
    p = client.get(f"/api/projects/{pid}").json()
    assert len(p["findings"]) == 6 and all(f["evidenceStatus"] == "validated" for f in p["findings"])
    assert {c["name"] for c in p["competitors"]} == {"Thermira", "Kaldvik"} and p["themes"] == ["Market position"]
    assert len(p["recommendationDetails"]) == 1 and p["recommendationDetails"][0]["findingIds"] == ["F1", "F2"]  # R2 had no finding: dropped
    assert any(d["kind"] == "recommendation" and d["reason"] == "not linked to any finding" for d in p["analysis"]["validation"]["dropped"])
    assert p["implications"][0]["label"].startswith("Opportunity")
    comp = {c["key"]: c for c in p["analysis"]["completeness"]["categories"]}
    assert comp["findings"]["status"] == "ok" and comp["competitors"]["kept"] == 2
    assert [s["status"] for s in p["analysis"]["completeness"]["stages"]] == ["completed"] * 3
    # Ledger: three standard-rate requests, each priced on its own prompt size.
    from app.budget import usage_cost_usd

    b = client.get(f"/api/runs/{run['id']}").json()["billing"]
    assert b["status"] == "recorded" and b["amountUsd"] == pytest.approx(3 * usage_cost_usd("claude-haiku-5-5", 1000, 500, 0, 0), abs=1e-9)
    assert b["inputTokens"] == 3000 and b["outputTokens"] == 1500


def test_staged_run_stops_before_a_stage_that_would_exceed_the_approval(staged_env):
    client, pid, fake = staged_env
    from app.staged import STAGE2_SYSTEM

    fake.count = lambda system: 150_000 if system == STAGE2_SYSTEM else 900  # stage 2 would cross the threshold
    run = _run(client, pid)
    assert run["status"] == "completed"
    assert [c["stage"] for c in fake.calls] == ["Stage1Out"]  # stages 2 and 3 were never sent; nothing is retried
    p = client.get(f"/api/projects/{pid}").json()
    stages = {s["key"]: s for s in p["analysis"]["completeness"]["stages"]}
    assert stages["benchmark"]["status"] == "failed" and stages["synthesis"]["status"] == "not sent"
    assert len(p["findings"]) == 6 and p["competitors"] == []
    assert client.get(f"/api/runs/{run['id']}").json()["billing"]["inputTokens"] == 1000  # only stage 1 was billed


def test_staged_run_respects_the_approved_ceiling_across_stages(staged_env):
    client, pid, fake = staged_env
    # Stage 1's exact maximum (900 prompt + 16,000 output tokens = $0.00809) fits $0.0085, and it actually costs $0.0036
    # (7,000 output tokens). Stage 2's exact maximum ($0.00509) on top would exceed the approval, so it is not sent.
    fake.out_tokens = 7000
    run = _run(client, pid, amount=0.0085)
    assert run["status"] == "completed"
    assert [c["stage"] for c in fake.calls] == ["Stage1Out"]
    b = client.get(f"/api/runs/{run['id']}").json()["billing"]
    assert b["amountUsd"] <= 0.0085 and b["outputTokens"] == 7000


def test_stage_one_failure_without_usage_settles_fail_closed(staged_env):
    client, pid, fake = staged_env
    fake.fail_stage = "Stage1Out"
    run = _run(client, pid)
    assert run["status"] == "failed" and run["errorKind"] == "connection"
    assert client.get(f"/api/runs/{run['id']}").json()["billing"]["status"] == "unverified"  # counted at the approved maximum


def test_team_app_always_uses_single_pass(monkeypatch):
    from app import config, pipeline

    monkeypatch.setenv("MERIDIAN_ANALYSIS_MODE", "staged")
    config.reload_settings()
    assert pipeline._mode(None) == "staged"
    monkeypatch.setenv("MERIDIAN_FRIENDS_MODE", "true")
    monkeypatch.setenv("MERIDIAN_DATA_DIR", str(config.settings.data_dir) + "-friends")
    config.reload_settings()
    assert config.settings.analysis_mode == "single" and pipeline._mode("staged") == "single"


def test_stage_two_failure_without_usage_is_counted_at_its_maximum_within_the_approval(staged_env):
    client, pid, fake = staged_env
    fake.fail_stage = "Stage2Out"
    run = _run(client, pid, amount=0.04)
    assert run["status"] == "completed"  # stage 1 results are kept; the run is marked incomplete, not retried
    assert [c["stage"] for c in fake.calls] == ["Stage1Out", "Stage2Out"]
    b = client.get(f"/api/runs/{run['id']}").json()["billing"]
    from app.budget import usage_cost_usd
    from app.staged import BY_KEY

    stage1 = usage_cost_usd("claude-haiku-5-5", 1000, 500, 0, 0)
    stage2_worst = usage_cost_usd("claude-haiku-5-5", 900, BY_KEY["benchmark"].max_tokens, 0, 0)
    assert b["status"] == "recorded" and b["amountUsd"] == pytest.approx(stage1 + stage2_worst, abs=1e-9)
    assert b["amountUsd"] <= 0.04
    p = client.get(f"/api/projects/{pid}").json()
    stages = {s["key"]: s for s in p["analysis"]["completeness"]["stages"]}
    assert stages["benchmark"]["status"] == "failed" and stages["benchmark"]["countedAtMaximum"] and stages["synthesis"]["status"] == "not sent"


def test_internal_error_counts_the_approved_amount_never_more(staged_env, monkeypatch):
    client, pid, fake = staged_env
    from app import staged

    monkeypatch.setattr(staged, "_to_output", lambda outputs: (_ for _ in ()).throw(RuntimeError("boom")))
    run = _run(client, pid, amount=0.03)
    assert run["status"] == "failed" and run["errorKind"] == "internal"
    b = client.get(f"/api/runs/{run['id']}").json()["billing"]
    assert b["status"] == "unverified" and b["reservedUsd"] == pytest.approx(0.03)


def test_confirmed_amount_above_the_per_analysis_cap_is_refused_before_anything_is_sent(staged_env, monkeypatch):
    client, pid, fake = staged_env
    from app import config

    monkeypatch.setenv("MERIDIAN_MAX_COST_PER_ANALYSIS_USD", "0.33")
    config.reload_settings()
    body = {"question": "How is competition in heat pumps changing?", "sourceIds": ["D1", "D2", "D3"], "analysisMode": "staged", "confirmedMaxCostUsd": 0.34}
    r = client.post(f"/api/projects/{pid}/analysis", json=body)
    assert r.status_code == 422 and "0.33" in r.json()["detail"] and fake.calls == [] and fake.counted == []
