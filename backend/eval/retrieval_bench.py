"""Offline retrieval benchmark for the workflow planner (no AI requests, no database writes).

SYNTHETIC FIXTURES: every document generated here is fictional and labelled synthetic. The collections are built so the
right answer is known: for each analytical module a few "known-answer" passages state a fact the module should find. They
sit in small documents from distinct publishers among many larger, keyword-heavy documents, near-duplicate syndicated
copies, boilerplate and one very large document, which is how important evidence gets crowded out in real collections.
A multi-company table is split across several passages, as the extractor stores long tables.

Measured per collection size (25, 50, 100, 200 documents) and per industry:
- recall of known-answer passages in the task that should receive them (and in the plan overall);
- documents and independent publishers represented, versus those holding relevant passages;
- near-duplicate passages sent, the largest document's share of a task, table completeness for the benchmark task;
- planning time, peak traced memory, estimated prompt tokens and maximum cost.

Optionally (--real <sqlite path> --project <id>) the same measurements run on a real project read-only, using the
passages a completed run cited as the known-relevant set (a biased proxy: that run could only cite what it was given).

Usage (from backend/):  .venv/bin/python -m eval.retrieval_bench [--sizes 25,50,100,200] [--json out.json]
Set MERIDIAN_CODE_DIR to benchmark another copy of the code (e.g. a backup) with the identical fixtures.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import tracemalloc

if os.environ.get("MERIDIAN_CODE_DIR"):
    sys.path.insert(0, os.environ["MERIDIAN_CODE_DIR"])
os.environ.setdefault("MERIDIAN_DATA_DIR", os.path.join(os.environ.get("TMPDIR", "/tmp"), "marketradar-bench-data"))
os.environ["MERIDIAN_PEER_LEDGER"] = ""
for k in ("ANTHROPIC_API_KEY", "MERIDIAN_LOCAL_LIVE_AI"):
    os.environ.pop(k, None)

from app.llm.prompt import PromptDocument, PromptPassage  # noqa: E402
from app.workflow import plan as P  # noqa: E402

MODEL = "claude-haiku-5-5"

INDUSTRIES = {
    "automotive": {
        "question": "How is the European electric van market evolving in 2025-2026, and what demand, pricing, regulation and competitor moves should fleet suppliers consider?",
        "geography": ["Europe"],
        "product": "electric van", "unit": "vans", "buyers": "fleet managers",
        "companies": ["Voltara", "Kestrel Motors", "Ardent Mobility", "Norvik"],
        "needles": {
            "market": ["Registrations of electric vans in Europe rose 18% in the first half of 2026 to 61,200 units, according to the association.",
                       "Electric models accounted for 9.1% of new European van registrations in 2025, up from 7.4% a year earlier."],
            "consumers": ["In a survey of 1,150 fleet managers, 41% said payload loss was their main reason not to choose an electric van.",
                          "Two thirds of small-business van buyers said they would wait for cheaper models before switching."],
            "pricing": ["The average list price of a mid-size electric van fell to EUR 44,900 in 2026, 11% below the 2024 level.",
                        "Leasing rates for electric vans were EUR 120 per month higher than for diesel equivalents in the second quarter."],
            "regulation": ["From January 2027 the low-emission zone rules will bar Euro 5 diesel vans from 34 city centres.",
                           "The purchase subsidy for electric light commercial vehicles was reduced from EUR 6,000 to EUR 3,000 in March 2026."],
            "competitors": ["Kestrel Motors launched a long-range electric van and cut prices on its existing range to defend share.",
                            "Ardent Mobility lost share to Voltara after delays at its new battery plant."],
        },
    },
    "cosmetics": {
        "question": "How is the UK clean-beauty skincare market developing, and what consumer, price, regulatory and competitive factors matter for brands?",
        "geography": ["United Kingdom"],
        "product": "clean-beauty serum", "unit": "units", "buyers": "shoppers",
        "companies": ["Lumea", "Botanix Labs", "Aurel & Co", "Fernwood"],
        "needles": {
            "market": ["UK retail sales of clean-beauty skincare reached GBP 612 million in 2025, growing 14% year on year.",
                       "Online channels made up 46% of clean-beauty skincare sales in the UK in 2025."],
            "consumers": ["Among 2,000 UK adults surveyed, 37% said ingredient transparency mattered more than brand name when buying a serum.",
                          "Shoppers aged 18 to 24 were twice as likely as older buyers to try a refillable skincare product."],
            "pricing": ["The average shelf price of a 30 ml clean-beauty serum rose to GBP 28.40 in 2026, up 6% on the prior year.",
                        "Promotional discounts on premium serums averaged 22% during the autumn sales period."],
            "regulation": ["New UK labelling rules will require full disclosure of fragrance allergens on skincare packaging from July 2026.",
                           "The regulator banned three preservative ingredients in leave-on cosmetics from 2027."],
            "competitors": ["Botanix Labs entered supermarkets with a lower-priced serum line to compete with Lumea.",
                            "Fernwood lost listings at two pharmacy chains after a reformulation delay."],
        },
    },
    "b2b_energy_software": {
        "question": "How is the market for energy-management software for commercial buildings in Germany evolving, and what customer, pricing, regulatory and competitor trends should vendors consider?",
        "geography": ["Germany"],
        "product": "energy-management platform", "unit": "licences", "buyers": "facility managers",
        "companies": ["Gridwise", "Kalor Systems", "Enerlytics", "Brightmeter"],
        "needles": {
            "market": ["Spending on building energy-management software in Germany reached EUR 410 million in 2025, up 12%.",
                       "Cloud deployments represented 58% of new energy-management contracts signed in 2025."],
            "consumers": ["Of 600 facility managers interviewed, 44% said integration with existing building controls was their top purchase criterion.",
                          "Procurement cycles for mid-size buildings lengthened to nine months on average in 2026."],
            "pricing": ["Average subscription prices for energy-management platforms were EUR 1.10 per square metre per year in 2026.",
                        "Vendors offered multi-year discounts of up to 15% to win public-sector tenders."],
            "regulation": ["The Building Energy Act amendment requires automated energy monitoring in non-residential buildings above 290 kW from 2025.",
                           "Energy audits became mandatory every four years for companies consuming more than 2.77 GWh."],
            "competitors": ["Kalor Systems acquired a sensor start-up to bundle hardware with its software.",
                            "Enerlytics cut its list prices after losing two large retail chains to Gridwise."],
        },
    },
}

# Held-out known-answer passages, written after retrieval tuning and never used to tune it (--holdout swaps them in).
HOLDOUT = {
    "automotive": {
        "market": ["Electric van deliveries to European customers climbed to a quarterly high of 34,800 in Q2 2026.",
                   "Germany, France and the Netherlands together took 63% of European electric van volume last year."],
        "consumers": ["Courier firms told researchers that charging time at depots, not range, decided whether they bought electric.",
                      "Half of the tradespeople polled expected their next van to be electric within three years."],
        "pricing": ["Total cost of ownership for an electric van reached parity with diesel after four years of typical use.",
                    "Dealers added free wallbox installation worth EUR 1,500 to clear 2025 stock."],
        "regulation": ["Brussels confirmed CO2 targets for light commercial vehicles will tighten by 50% in 2030.",
                       "Italy's new tax rule allows full depreciation of zero-emission vans in the first year."],
        "competitors": ["Voltara opened a second assembly line in Poland to shorten delivery times against Norvik.",
                        "Norvik signed a supply deal with a parcel operator for 4,000 vans, its largest order to date."],
    },
    "cosmetics": {
        "market": ["Clean-beauty serums were the fastest-growing skincare format in British pharmacies in 2025.",
                   "Value sales of refillable skincare packs doubled to GBP 38 million over the year."],
        "consumers": ["Women over 45 bought more clean-beauty moisturisers than any other age group in 2025.",
                      "Most respondents could not name a single certification scheme for natural cosmetics."],
        "pricing": ["Own-label clean serums sold for roughly half the price of branded equivalents.",
                    "Brands raised recommended retail prices twice in 2026 to offset ingredient inflation."],
        "regulation": ["Environmental claims such as 'eco-friendly' on cosmetics must now be backed by evidence under the green claims code.",
                       "Microplastic glitter was withdrawn from rinse-off products after the restriction took effect."],
        "competitors": ["Aurel & Co bought a refill-station start-up to strengthen its sustainability position.",
                        "Lumea's share of premium serum sales slipped as Fernwood expanded into department stores."],
    },
    "b2b_energy_software": {
        "market": ["Installations of energy-management platforms in German office buildings passed 9,000 sites in 2025.",
                   "Public-sector buildings accounted for a quarter of new platform deployments last year."],
        "consumers": ["Facility teams said dashboards mattered less than automatic fault alerts when choosing a vendor.",
                      "Many building owners delayed projects until heat-pump retrofits were scheduled."],
        "pricing": ["Per-site licence fees fell by 9% as vendors moved to usage-based billing.",
                    "Implementation services often cost more than the first two years of software fees."],
        "regulation": ["The national climate law sets a 2030 target that pushes landlords to report building emissions annually.",
                       "Data-protection authorities ruled that occupancy sensors must anonymise personal data."],
        "competitors": ["Brightmeter partnered with a telecom operator to sell bundled connectivity and analytics.",
                        "Gridwise won the framework contract for federal ministries, displacing Kalor Systems."],
    },
}

FILLER = {
    "market": "The {p} market grew in the quarter as sales volumes and market share shifted; analysts expect demand growth and a record year for sales in the segment.",
    "competitors": "Competition among brands and manufacturers intensified as rivals launched new models; the market leader defended share against challengers in the segment.",
    "consumers": "Consumer interest and buyer preference shifted; surveys show customers consider the purchase carefully and buying behaviour depends on awareness.",
    "pricing": "Prices and pricing pressure affected affordability; the average price, discounts and incentives changed the value position of products in the market.",
    "regulation": "Policy and regulation, including government rules, tax credits and standards, continued to shape the market and its supply chain and technology.",
}
BOILER = ["All rights reserved. Reproduction without permission is prohibited.", "Subscribe to receive our newsletter and privacy policy updates.",
          "Forward-looking statements in this report involve risks and uncertainties."]


def _doc(i: int, title: str, publisher: str, texts: list[str], scope: str) -> PromptDocument:
    return PromptDocument(id=f"D{i}", title=title, filename=f"{title[:20]}.pdf", type="Document", date="2026", publisher=publisher,
                          passages=[PromptPassage(f"D{i}-{n}", f"p. {n}", t) for n, t in enumerate(texts, start=1)], scope=scope)


def build(industry: str, n_docs: int, seed: int = 7, holdout: bool = False) -> tuple[list[PromptDocument], dict[str, str], dict[str, list[str]], list[str]]:
    """(documents, independence groups, known-answer passage IDs by module, table passage IDs). Exactly n_docs documents."""
    spec = dict(INDUSTRIES[industry])
    if holdout:
        spec["needles"] = HOLDOUT[industry]
    rng = random.Random(f"{industry}:{n_docs}:{seed}")
    scope = spec["geography"][0]
    docs: list[PromptDocument] = []
    groups: dict[str, str] = {}
    needles: dict[str, list[str]] = {}

    def add(title, publisher, texts, group=None, sc=scope):
        d = _doc(len(docs) + 1, title, publisher, texts, sc)
        docs.append(d)
        groups[d.id] = group or publisher
        return d

    # Known-answer documents: small, one per needle, distinct publishers, ordinary wording (not keyword-stuffed).
    for mod, facts in spec["needles"].items():
        for j, fact in enumerate(facts):
            d = add(f"{mod} brief {j + 1} (synthetic)", f"Independent {mod} desk {j + 1}",
                    [f"Synthetic briefing note on the {spec['product']} sector.", fact, f"Contact the {mod} desk for methodology."])
            needles.setdefault(mod, []).append(d.passages[1].id)
    # A multi-company table split into three passages (rows), plus a sentence naming the companies.
    head = f"Table 1 columns: Company | 2026 {spec['unit']} | 2025 {spec['unit']} | Change."
    rows = [f"Row: {c} | {rng.randint(2, 40) * 1000:,} | {rng.randint(2, 40) * 1000:,} | {rng.randint(-30, 60)}.0%." for c in spec["companies"]] + \
           [f"Row: Total | {rng.randint(90, 200) * 1000:,} | {rng.randint(90, 200) * 1000:,} | {rng.randint(-10, 20)}.0%."]
    table = add("Company volumes 2026 (synthetic)", "Sector statistics office",
                [f"{spec['companies'][0]}, {spec['companies'][1]} and their rivals report volumes in the table below.",
                 f"{head} {rows[0]} {rows[1]}", f"{head} {rows[2]} {rows[3]}", f"{head} {rows[4]}"])
    table_ids = [p.id for p in table.passages[1:]]
    # One very large, keyword-heavy document.
    big = []
    for k in range(420):
        mod = list(FILLER)[k % 5]
        big.append(FILLER[mod].format(p=spec["product"]) + f" Section {k} notes volume {rng.randint(1, 900)} and index {rng.randint(1, 99)}.")
    add("Comprehensive market outlook (synthetic, very long)", "Mega Research Group", big)
    # Ordinary documents with topic filler; a fifth are near-duplicate syndicated copies of another document.
    base_texts: list[list[str]] = []
    while len(docs) < n_docs:
        k = len(docs)
        if base_texts and k % 5 == 0:
            src = rng.choice(base_texts)
            texts = [t.replace(str(rng.randint(1, 9)), str(rng.randint(1, 9))) for t in src]  # near-duplicate copy
            add(f"Syndicated copy {k} (synthetic)", f"Newswire {k % 7}", texts, group=f"Newswire {k % 7}")
            continue
        n = rng.randint(25, 70)
        texts = []
        for j in range(n):
            mod = rng.choice(list(FILLER))
            t = FILLER[mod].format(p=spec["product"]) + f" Observation {j}: {rng.randint(1, 500)} {spec['unit']} in region {rng.randint(1, 40)}."
            if rng.random() < 0.08:
                t = rng.choice(BOILER)
            texts.append(t)
        base_texts.append(texts)
        add(f"Industry report {k} (synthetic)", f"Publisher {k % 23}", texts, group=f"Publisher {k % 23}")
    return docs[:n_docs], groups, needles, table_ids


def _shingles(text: str, n: int = 5) -> frozenset:
    """The benchmark's own near-duplicate measure (word 5-grams), identical for every code version measured."""
    import re as _re

    w = _re.sub(r"[^a-z0-9%$€£.]+", " ", text.lower()).split()
    return frozenset(" ".join(w[i:i + n]) for i in range(max(len(w) - n + 1, 1))) if w else frozenset()


def measure(docs, groups, needles, table_ids, question, geography, companies=None) -> dict:
    tracemalloc.start()
    t0 = time.perf_counter()
    pl = P.plan(docs, question, geography, groups, MODEL)
    secs = time.perf_counter() - t0
    peak = tracemalloc.get_traced_memory()[1] / 1e6
    tracemalloc.stop()
    tasks = pl["tasks"]
    ids_by_task = {t["key"]: set(t["params"].get("passageIds") or []) for t in tasks}
    module_task = {"market": [k for k in ids_by_task if k.startswith("market")], "consumers": ["consumers"], "pricing": ["pricing"],
                   "regulation": ["regulation"], "competitors": ["competitors.roster"]}
    all_sent = set().union(*ids_by_task.values()) if ids_by_task else set()
    found_in_task = found_anywhere = total = 0
    per_module = {}
    for mod, pids in needles.items():
        keys = module_task.get(mod, [])
        sent = set().union(*(ids_by_task.get(k, set()) for k in keys)) if keys else set()
        hit = sum(1 for p in pids if p in sent)
        per_module[mod] = f"{hit}/{len(pids)}"
        found_in_task += hit
        found_anywhere += sum(1 for p in pids if p in all_sent)
        total += len(pids)
    text_by_id = {p.id: p.text for d in docs for p in d.passages}
    from app import retrieval

    dups = 0
    largest_share = 0.0
    big_id = max(docs, key=lambda d: len(d.passages)).id
    for k, ids in ids_by_task.items():
        texts = [text_by_id[i] for i in sorted(ids)]
        sh = [_shingles(t) for t in texts]
        for i in range(len(sh)):
            if any(sh[i] and sh[j] and len(sh[i] & sh[j]) / len(sh[i] | sh[j]) >= 0.8 for j in range(i)):
                dups += 1
        cost = sum(retrieval.passage_cost(PromptPassage(i, "", text_by_id[i])) for i in ids) or 1
        big_cost = sum(retrieval.passage_cost(PromptPassage(i, "", text_by_id[i])) for i in ids if i.startswith(big_id + "-"))
        largest_share = max(largest_share, big_cost / cost)
    docs_sent = {i.rsplit("-", 1)[0] for i in all_sent}
    groups_sent = {groups.get(d, d) for d in docs_sent}
    relevant_docs = set()
    for m in pl["modules"]:
        relevant_docs |= set((m.get("coverage") or {}).get("documentIds") or [])
    table_complete = None
    if companies:
        from app.workflow import merge

        metrics = [{"name": "Volume", "unit": "units", "direction": "higher"}]
        sel = merge.fact_docs(docs, question, companies[:3], metrics, geography, P.T.KINDS["facts"].passage_tokens)
        got = {p.id for d in sel for p in d.passages}
        table_complete = f"{sum(1 for t in table_ids if t in got)}/{len(table_ids)}"
    return {
        "documents": len(docs), "passages": sum(len(d.passages) for d in docs), "planSeconds": round(secs, 2), "peakMB": round(peak, 1),
        "requests": pl["requests"], "maxCostUsd": pl["maxCostUsd"],
        "estPromptTokens": {t["key"]: t["estPromptTokens"] for t in tasks if t["params"].get("passageIds")},
        "knownAnswerRecallInTask": f"{found_in_task}/{total}", "knownAnswerRecallAnywhere": f"{found_anywhere}/{total}", "perModule": per_module,
        "documentsSent": len(docs_sent), "relevantDocuments": len(relevant_docs), "publishersSent": len(groups_sent),
        "publishersTotal": len(set(groups.values())), "nearDuplicatesSent": dups, "largestDocShareOfATask": round(largest_share, 2),
        "tablePartsInBenchmarkTask": table_complete, "unusedRelevantReported": len(pl.get("unusedRelevant", [])) if "unusedRelevant" in pl else None,
    }


def real(db_path: str, project_id: str, run_id: str, sizes: list[int]) -> list[dict]:
    """The real project's documents, read-only; larger sizes add synthetic automotive distractor documents (labelled)."""
    import sqlite3

    c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    run = c.execute("SELECT question, source_ids FROM runs WHERE id=?", (run_id,)).fetchone()
    ids = json.loads(run["source_ids"])
    docs, groups = [], {}
    for sid in ids:
        s = c.execute("SELECT * FROM sources WHERE project_id=? AND id=?", (project_id, sid)).fetchone()
        ps = [PromptPassage(r["id"], r["location"], r["text"]) for r in c.execute("SELECT id, location, text FROM passages WHERE project_id=? AND source_id=? ORDER BY seq", (project_id, sid))]
        docs.append(PromptDocument(id=sid, title=s["title"], filename=s["filename"], type=s["type"], date=s["date"], publisher=s["publisher"], passages=ps, scope=s["region"] or ""))
        groups[sid] = (s["origin"] or s["publisher"] or sid).strip()
    cited = sorted({r[0] for r in c.execute("SELECT DISTINCT passage_id FROM evidence WHERE run_id=?", (run_id,))})
    scope = json.loads(c.execute("SELECT scope FROM projects WHERE id=?", (project_id,)).fetchone()[0] or "[]")
    geography = [x for x in scope if not any(ch.isdigit() for ch in x)]
    out = []
    for n in sizes:
        extra = max(n - len(docs), 0)
        filler, fg, _, _ = build("automotive", extra + 13, seed=11) if extra else ([], {}, {}, [])
        filler = filler[-extra:] if extra else []
        renum = []
        for k, d in enumerate(filler):
            nid = f"D{900 + k}"
            renum.append(PromptDocument(id=nid, title=d.title, filename=d.filename, type=d.type, date=d.date, publisher=d.publisher,
                                        passages=[PromptPassage(f"{nid}-{i}", p.location, p.text) for i, p in enumerate(d.passages, 1)], scope=d.scope))
            groups[nid] = fg.get(d.id, d.publisher)
        r = measure(docs + renum, groups, {"cited": cited}, [], run["question"], geography)
        r["note"] = "Real project documents (read-only); known-relevant = passages the completed run cited; extra documents are synthetic."
        out.append(r)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="25,50,100,200")
    ap.add_argument("--industries", default=",".join(INDUSTRIES))
    ap.add_argument("--json")
    ap.add_argument("--real")
    ap.add_argument("--project")
    ap.add_argument("--run")
    ap.add_argument("--holdout", action="store_true", help="use the held-out known-answer passages (never used for tuning)")
    a = ap.parse_args()
    sizes = [int(x) for x in a.sizes.split(",")]
    results = {"synthetic": {}, "real": None}
    for ind in a.industries.split(","):
        spec = INDUSTRIES[ind]
        results["synthetic"][ind] = []
        for n in sizes:
            docs, groups, needles, table_ids = build(ind, n, holdout=a.holdout)
            r = measure(docs, groups, needles, table_ids, spec["question"], spec["geography"], spec["companies"])
            results["synthetic"][ind].append(r)
            print(ind, n, json.dumps({k: v for k, v in r.items() if k not in ("estPromptTokens",)}), flush=True)
    if a.real:
        results["real"] = real(a.real, a.project, a.run, sizes)
        for r in results["real"]:
            print("real", json.dumps({k: v for k, v in r.items() if k not in ("estPromptTokens",)}), flush=True)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
