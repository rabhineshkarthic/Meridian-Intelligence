"""Retrieval for the workflow planner: diversity across publishers, near-duplicate removal, table completion, coverage
reporting, word-form matching, plan reuse and a known-answer regression guard. Offline; synthetic fixtures only."""
from __future__ import annotations

import time

from app.llm.prompt import PromptDocument, PromptPassage


def _doc(i, texts, publisher="", scope=""):
    return PromptDocument(id=f"D{i}", title=f"Doc {i}", filename="x", type="Document", date="", publisher=publisher or f"Pub {i}",
                          passages=[PromptPassage(f"D{i}-{n}", "¶", t) for n, t in enumerate(texts, start=1)], scope=scope)


FILL = "Prices and pricing pressure affected affordability; the average price, discounts and incentives changed the value of products {n}."


def test_near_duplicates_are_sent_once_and_small_publishers_are_not_crowded_out():
    from app.retrieval import select_facets

    big = _doc(1, [FILL.format(n=n) for n in range(300)], publisher="Big Research")
    syndicated = [_doc(i, [FILL.format(n=7)], publisher=f"Wire {i}") for i in range(2, 6)]  # the same text republished
    small = _doc(6, ["The average list price of a compact model fell to EUR 21,900 in 2026, 8% below 2025."], publisher="Small Desk")
    docs = [big, *syndicated, small]
    sel, rep = select_facets(docs, "How are prices changing?", 1500, {"pricing": 1.0}, facets={"pricing": "price prices pricing discount"}, company_terms="")
    chosen = set(rep["passageIds"])
    assert "D6-1" in chosen  # a precise fact from a small publisher is represented
    texts = [p.text for d in sel for p in d.passages]
    assert len(texts) == len({t for t in texts})  # identical republished text appears once
    assert sum(1 for x in chosen if x.startswith(("D2-", "D3-", "D4-", "D5-"))) <= 1
    big_tokens = next(x for x in rep["perDocument"] if x["id"] == "D1")["passagesSelected"]
    assert big_tokens < 300


def test_selected_table_part_brings_the_rest_of_its_table():
    from app.retrieval import select_facets

    head = "Table 1 columns: Company | Units 2026 | Change."
    table = _doc(1, ["Introductory text about the market with no figures.", f"{head} Row: Alpha | 1,000 | 5%. Row: Beta | 900 | 2%.",
                     f"{head} Row: Gamma | 800 | -3%.", f"{head} Row: Total | 2,700 | 1%."], publisher="Stats office")
    others = [_doc(i, [f"Market sales volume grew strongly, with sales units rising {i}% in the market segment."] * 3, publisher=f"P{i}") for i in range(2, 30)]
    sel, rep = select_facets([table, *others], "How did units change by company?", 900, {"market": 1.0},
                             facets={"market": "units change company sales volume"}, company_terms="")
    chosen = set(rep["passageIds"])
    parts = {"D1-2", "D1-3", "D1-4"}
    assert not (chosen & parts) or parts <= chosen  # either the table is absent or it is complete


def test_relevant_documents_that_do_not_fit_are_reported():
    from app.retrieval import select_facets

    docs = [_doc(i, [f"Regulation and policy rules changed the tax credit for product {i} under the new law.",
                     f"Another regulatory rule {i} on emissions standards and compliance."], publisher=f"Agency {i}") for i in range(1, 40)]
    sel, rep = select_facets(docs, "What regulation matters?", 600, {"regulation": 1.0}, facets={"regulation": "regulation policy rule law tax credit"}, company_terms="")
    represented = {d.id for d in sel}
    unrep = {x["sourceId"] for x in rep["unrepresented"]}
    assert unrep and not (unrep & represented) and len(unrep | represented) == 39


def test_word_forms_match_topic_vocabulary():
    from app.retrieval import terms

    assert set(terms("launched launches")) == {"launch"}
    assert terms("priced")[0] == terms("prices")[0] == terms("pricing")[0]
    assert terms("2026 EV") == ["2026", "ev"]


def test_planner_reports_unused_relevant_documents_and_reuses_identical_plans(client):
    from eval.retrieval_bench import build

    docs, groups, needles, _ = build("cosmetics", 60)
    from app.workflow import plan as P

    t0 = time.perf_counter()
    pl = P.plan(docs, "How is the UK clean-beauty skincare market developing, and what consumer, price, regulatory and competitive factors matter?",
                ["United Kingdom"], groups, "claude-haiku-5-5")
    assert time.perf_counter() - t0 < 30
    assert "unusedRelevant" in pl and pl["maxCostUsd"] < 0.33
    sent = {d for t in pl["tasks"] for d in (t["params"].get("documentIds") or [])}
    assert not ({x["sourceId"] for x in pl["unusedRelevant"]} & sent)


def test_known_answer_recall_regression_guard():
    """Held-out known-answer facts (never used to tune retrieval) must keep reaching the task that needs them. The measured
    recall at the time of writing was 7-9 of 10 per industry; this guard fails below 6."""
    from eval.retrieval_bench import INDUSTRIES, build, measure

    for ind, spec in INDUSTRIES.items():
        docs, groups, needles, table_ids = build(ind, 50, holdout=True)
        r = measure(docs, groups, needles, table_ids, spec["question"], spec["geography"], spec["companies"])
        hit, total = map(int, r["knownAnswerRecallInTask"].split("/"))
        assert hit >= 6, (ind, r["perModule"])
        assert r["nearDuplicatesSent"] == 0 and r["tablePartsInBenchmarkTask"] == "3/3"


def test_workflow_plan_is_cached_for_identical_inputs_and_invalidated_by_metadata(client, monkeypatch):
    from app import config
    from app.workflow import orchestrator
    from tests.test_workflow import EV_QUESTION, ev_project

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    config.reload_settings()
    pid, ids = ev_project(client)
    calls = []
    real = orchestrator.P.plan
    monkeypatch.setattr(orchestrator.P, "plan", lambda *a, **k: calls.append(1) or real(*a, **k))
    a = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids}).json()
    b = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids}).json()
    assert len(calls) == 1 and a["maxCostUsd"] == b["maxCostUsd"]
    client.patch(f"/api/projects/{pid}/sources/D1", json={"publisher": "Another publisher"})
    client.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids})
    assert len(calls) == 2


def test_upload_warns_about_a_near_duplicate_document_but_keeps_it(client):
    pid = client.post("/api/projects", json={"name": "Dup", "question": "What changed in the market?"}).json()["id"]
    body = "\n\n".join(f"Paragraph {i}: the regional market for heat pumps grew as installers reported strong demand and rising prices in quarter {i % 4 + 1}." for i in range(40))
    r1 = client.post(f"/api/projects/{pid}/sources", files=[("files", ("a.md", body.encode(), "text/markdown"))])
    r2 = client.post(f"/api/projects/{pid}/sources", files=[("files", ("b.md", (body + "\n\nRepublished by a newswire.").encode(), "text/markdown"))])
    assert r1.status_code == r2.status_code == 201
    w = r2.json()["accepted"][0]["warnings"]
    assert any("Near-duplicate of D1" in x for x in w)
    other = "\n\n".join(f"Section {i}: consumer surveys about cosmetics show shoppers value ingredient transparency {i}." for i in range(40))
    r3 = client.post(f"/api/projects/{pid}/sources", files=[("files", ("c.md", other.encode(), "text/markdown"))])
    assert not any("Near-duplicate" in x for x in r3.json()["accepted"][0]["warnings"])
