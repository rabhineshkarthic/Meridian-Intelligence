"""Modular workflow: planning, bounded tasks, checkpoints, resume and cost safety. Offline: the model is replaced by a
scripted stand-in that quotes the passages it is given (so citation verification runs on real document text) and can be
told to fail, cut off, over-produce or return malformed output for a particular task.

Two research domains: a synthetic US EV market (written below) and the synthetic Nordic heat-pump samples.
All documents are fictional test fixtures; no figure here is real market data.
"""
from __future__ import annotations

import html
import json
import re
import uuid

import pytest

from tests.conftest import SAMPLE_DOCS, upload, wait_for_run

PASSAGE = re.compile(r'<passage id="(D\d+-\d+)" location="[^"]*">(.*?)</passage>', re.S)

EV_DOCS = {
    "cox-q3-2026.md": ("Cox Automotive / Kelley Blue Book", "United States", """# Cox Automotive Q3 2026 EV Sales Report (synthetic test document)

## Total
US EV sales reached 262,649 units in Q3 2026, up 6.1% from the previous quarter, according to this synthetic report.

## Tesla
Tesla sold 120,000 EVs in the United States in Q3 2026 and remained the market leader among EV brands.

## General Motors
General Motors sold 40,000 EVs in the United States in Q3 2026, ranking second among EV brands.

## Ford
Ford sold 20,000 EVs in the United States in Q3 2026 as it cut prices on its electric models.

## Prices
The average transaction price of a new EV was $55,000 in Q3 2026, while incentives averaged 12% of the price.

## Discounts
Discounts and incentives on EVs rose in Q3 2026 as automakers cut prices to stimulate demand.
"""),
    "kbb-brands-q3-2026.md": ("Kelley Blue Book", "United States", """# Kelley Blue Book Q3 2026 brand report (synthetic test document)

## Hyundai
Hyundai sold 15,000 EVs in the United States in Q3 2026, gaining share among mainstream brands.

## Affordability
Mainstream EV prices fell below $45,000 for several models in Q3 2026, improving affordability for buyers.

## Competition
Competition intensified in 2026 as rival manufacturers launched cheaper models against the market leader.
"""),
    "eia-q3-2026.md": ("U.S. Energy Information Administration", "United States", """# EIA electrified vehicle sales (synthetic test document)

## Share
Battery electric vehicles accounted for 6.4% of US light-duty vehicle sales in Q3 2026, down from the previous year.

## Hybrids
Hybrid sales rose to 14.2% of US light-duty vehicle sales in Q3 2026, growing faster than electric vehicle sales.
"""),
    "pew-2026.md": ("Pew Research Center", "United States", """# Pew Research survey on EV interest (synthetic test document)

## Interest
In the 2026 survey, 29% of US adults said they were likely to consider an electric vehicle for their next purchase.

## Barriers
Consumers most often cited charging access and purchase price as barriers to buying an EV in the 2026 survey.

## Hybrids
Interest in hybrids exceeded interest in electric vehicles among US consumers surveyed in 2026.
"""),
    "tesla-q3-2026.md": ("Tesla, Inc.", "Company-wide (global operations)", """# Tesla Q3 2026 update (synthetic test document)

## Deliveries
Tesla delivered 497,000 vehicles globally in Q3 2026, while rivals reported lower EV deliveries.

## Revenue
Tesla reported total revenues of 28,000 million dollars in Q3 2026, with automotive revenue lower than a year earlier.
"""),
    "epa-2026.md": ("U.S. Environmental Protection Agency", "United States", """# Federal policy changes (synthetic test document)

## Credit
The federal clean vehicle tax credit ended for vehicles acquired after September 30, 2025, under the new law.

## Standards
The EPA rescinded federal greenhouse gas emissions standards for light-duty vehicles in 2026.

## Infrastructure
State policy and charging infrastructure funding remain uncertain after the federal changes in 2026.
"""),
}
PB_DOCS = {
    "panel-2025.md": ("Retail Panel Europe", "France", """# French plant-based drinks retail panel 2025 (synthetic test document)

## Market
Retail sales of plant-based drinks in France reached 412 million euros in 2025, up 7% on 2024, according to this synthetic panel.

## Avenly
Avenly recorded retail sales of 118 million euros in France in 2025 and remained the category leader among brands.

## Grainfield
Grainfield recorded retail sales of 64 million euros in France in 2025, gaining share from private labels.

## Private label
Private-label brands held 31% of plant-based drink sales by value in France in 2025, down from 34% in 2024.
"""),
    "survey-2025.md": ("Consumer Lens Institute", "France", """# Consumer survey on plant-based drinks (synthetic test document)

## Usage
In 2025, 38% of French adults said they buy plant-based drinks at least monthly, up from 33% in 2023.

## Barriers
Consumers most often cited taste and price as barriers to buying plant-based drinks more often in the 2025 survey.

## Preferences
Shoppers who buy oat drinks said they prefer products with short ingredient lists, and respondents valued organic labels.
"""),
    "prices-2025.md": ("Shelf Price Monitor", "France", """# Shelf price monitor (synthetic test document)

## Average price
The average shelf price of a litre of oat drink was 2.45 euros in France in 2025, 2.1 times the price of dairy milk.

## Discounts
Retailers increased discounts and promotions on plant-based drinks in 2025, and private-label prices stayed cheaper than brands.

## Premium
Premium organic plant-based drinks were priced 40% above standard products, limiting affordability for many shoppers.
"""),
    "avenly-2025.md": ("Avenly Group", "Company-wide (global operations)", """# Avenly annual results 2025 (synthetic test document)

## Revenue
Avenly reported group revenue of 640 million euros in 2025, with France its second-largest market.

## Competition
Avenly said competition intensified as rival brands and private-label manufacturers launched cheaper oat drinks.
"""),
    "rules-2025.md": ("European Food Policy Watch", "European Union", """# Labelling rules (synthetic test document)

## Labelling
The EU regulation on dairy terms prohibits plant-based products from using names such as milk under the law.

## Tax
France proposed a lower VAT rate for plant-based staples in 2025, a policy that would reduce consumer prices.

## Standards
New sustainability labelling standards and packaging rules will apply to drinks manufacturers from 2027 under EU legislation.
"""),
}
PB_QUESTION = "How is the French plant-based drinks market developing, and what consumer, price, competitive and regulatory factors matter for brands?"
EV_QUESTION = "How is the US electric vehicle market evolving in 2026, and what consumer demand, competitive dynamics, prices and policy changes should manufacturers consider?"
HP_QUESTION = "How is competition in the heat pump market changing, and what do homeowners say about demand and prices?"


def _q(text: str, n: int = 12) -> str:
    return " ".join(html.unescape(text).split()[:n])


class Model:
    """Scripted stand-in for Claude, per task kind. `script[key]` overrides one task: a callable returning
    (text, usage_out_tokens, cut_off) or raising LLMError; keys match the task's kind or "topic:<focus word>"."""

    def __init__(self, companies, metrics, fact_rules):
        self.companies, self.metrics, self.fact_rules = companies, metrics, fact_rules
        self.calls: list[dict] = []
        self.counts: list[str] = []
        self.script: dict = {}
        self.prompt_tokens = 2000
        self.findings_per_topic = 3

    def _which(self, kind, task):
        if kind.key == "topic":
            m = re.search(r"Focus: (\w+)", task)
            return f"topic:{m.group(1).lower() if m else ''}"
        return kind.key

    def count(self, xml, task, model, kind):
        self.counts.append(self._which(kind, task))
        s = self.script.get("count:" + self._which(kind, task))
        if s:
            return s()
        return self.prompt_tokens

    def call(self, xml, task, model, kind):
        from app.llm.anthropic_client import Usage

        which = self._which(kind, task)
        self.calls.append({"which": which, "kind": kind.key, "xml": xml, "task": task})
        if which in self.script or kind.key in self.script:
            text, out, cut = (self.script.get(which) or self.script[kind.key])(self, xml, task)
            return text, Usage(input_tokens=self.prompt_tokens, output_tokens=out), cut
        data = getattr(self, "_" + kind.key)(xml, task)
        return json.dumps(data), Usage(input_tokens=self.prompt_tokens, output_tokens=1500), False

    # ── default outputs ──
    def passages(self, xml):
        return [(pid, html.unescape(t)) for pid, t in PASSAGE.findall(xml)]

    def _topic(self, xml, task, n=None):
        ps = self.passages(xml)
        n = n or self.findings_per_topic
        recs = []
        for i, (pid, t) in enumerate(ps[:n], start=1):
            year = (re.findall(r"(?:19|20)\d\d", t) or ["Not stated"])[0]
            q = re.search(r"Q[1-4] 20\d\d", t)
            other = next(((p2, t2) for p2, t2 in ps if p2.split("-")[0] != pid.split("-")[0]), None)
            cites = [f"{pid} | supports | {_q(t)}"] + ([f"{other[0]} | supports | {_q(other[1])}"] if other and i == 1 else [])
            recs.append({"kind": "finding", "key": f"F{i}", "title": f"Finding from {pid}", "text": t.split(". ")[0].rstrip(".") + ".",
                         "detail": "Why it matters (scripted).", "extra": "",
                         "tags": ["impact=High" if i == 1 else "impact=Medium", f"period={q.group(0) if q else year}", "scope=United States", "metric=none"],
                         "links": [c for c in self.companies if c in t], "cites": cites})
        if "at most 2 trends" in task and recs:
            recs.append({"kind": "trend", "key": "T1", "title": "Scripted trend", "text": "A reported pattern.", "detail": "", "extra": "",
                         "tags": ["direction=Emerging", "horizon=Not stated"], "links": ["F1"], "cites": [recs[0]["cites"][0]]})
        return {"status": "ok", "evidence_gaps": ["Scripted gap"], "records": recs}

    def _roster(self, xml, task):
        recs = []
        for c in self.companies:
            hit = next(((pid, t) for pid, t in self.passages(xml) if c in t), None)
            if hit:
                recs.append({"kind": "competitor", "key": c, "title": c, "text": f"{c} facts.", "detail": "", "extra": "",
                             "tags": ["segment=Not stated", "hq=Not stated"], "links": [], "cites": [f"{hit[0]} | supports | {_q(hit[1])}"]})
        return {"metrics": self.metrics, "records": recs}

    def _profiles(self, xml, task):
        companies = [c.strip() for c in re.search(r"Companies: (.*?)\.\n", task).group(1).split(";")]
        recs = []
        for c in companies:
            hit = next(((pid, t) for pid, t in self.passages(xml) if c in t), None)
            if hit:
                s = next(x for x in re.split(r"(?<=\.)\s+", hit[1]) if c in x)
                recs.append({"kind": "profile", "key": c, "title": "Strategy and moves", "text": s, "detail": "", "extra": "", "tags": [], "links": [],
                             "cites": [f"{hit[0]} | supports | {_q(s, 12)}"]})
        return {"records": recs}

    def _facts(self, xml, task):
        companies = [c.strip() for c in re.search(r"Companies: (.*?)\.\n", task).group(1).split(";")]
        recs, missing = [], []
        for c in companies:
            for metric, (kw, unit) in self.fact_rules.items():
                hit = None
                for pid, t in self.passages(xml):
                    for s in re.split(r"(?<=\.)\s+", t):
                        if c in s and re.search(kw, s):
                            nums = [x for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s) if not re.fullmatch(r"(?:19|20)\d\d", x)]
                            if nums:
                                hit = (pid, s, nums[0])
                                break
                    if hit:
                        break
                if not hit:
                    missing.append(f"{c} | {metric}")
                    continue
                pid, s, num = hit
                q = re.search(r"Q[1-4] 20\d\d", s) or re.search(r"\b20\d\d\b", s)
                geo = next((g for g in ("United States", "France") if g in s), "Global")
                recs.append({"kind": "fact", "key": metric, "title": c, "text": s, "detail": "", "extra": "",
                             "tags": [f"value={num.replace(',', '')}", f"unit={unit}", f"period={q.group(0) if q else 'Not stated'}", f"geography={geo}",
                                      "basis=units sold"], "links": [], "cites": [f"{pid} | supports | {_q(s, 14)}"]})
        return {"missing": missing, "records": recs}

    def _insights(self, xml, task):
        ids = re.findall(r"- (M\d+\.\d+):", html.unescape(xml))
        return {"records": [{"kind": "insight", "key": "N1", "title": "Leader ahead", "text": "The leader sells more than the next company.",
                             "detail": "", "extra": "", "tags": [], "links": ids[:2], "cites": []}]}

    def _cross(self, xml, task):
        ps = self.passages(xml)
        a = ps[0]
        b = next((p for p in ps if p[0].split("-")[0] != a[0].split("-")[0]), None)
        recs = []
        if b:
            recs.append({"kind": "connection", "key": "K1", "title": "Sources agree", "text": "Two documents corroborate.", "detail": "", "extra": "",
                         "tags": ["type=corroborates", "strength=Medium"], "links": [], "cites": [f"{a[0]} | {_q(a[1])}", f"{b[0]} | {_q(b[1])}"]})
        return {"evidence_gaps": ["Long-run demand beyond 2026"], "records": recs}

    def _strategy(self, xml, task):
        # Finding keys, or (a competitor-only analysis has no findings) benchmark cell IDs, as the contract allows.
        ids = re.findall(r"- (F\d+) \[", html.unescape(xml)) or re.findall(r"- (M\d+\.\d+):", html.unescape(xml))
        R = lambda **k: {"key": "", "title": "", "text": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": [], **k}  # noqa: E731
        return {"records": [
            R(kind="implication", key="I1", title="Price pressure", text="Meaning.", tags=["type=threat", "area=Pricing", "horizon=Near term"], links=ids[:2]),
            R(kind="implication", key="I2", title="Hybrid opening", text="Meaning.", tags=["type=opportunity", "area=Product strategy", "horizon=Mid term"], links=ids[1:3]),
            R(kind="recommendation", key="R1", title="Protect share with targeted pricing", text="Because of the findings.", tags=["priority=High", "horizon=Near term"], links=ids[:2]),
            R(kind="recommendation", key="R2", title="Unfounded action", text="No finding behind it.", tags=["priority=Low"], links=["F999"]),
            R(kind="recommendation", key="R3", title="Hedge with hybrid line-ups", text="Because of the findings.", tags=["priority=Medium", "horizon=Mid term"], links=ids[1:3]),
            R(kind="open_question", key="Q1", title="How durable is demand?", text="Unresolved.", detail="More data.", tags=["priority=High", "type=uncertainty"]),
        ]}

    def _executive(self, xml, task):
        return {"takeaway": "The market is shifting (scripted).", "executive_summary": "Scripted summary citing [F1].", "limitations": "None."}


@pytest.fixture
def wf(client, monkeypatch):
    from app import config
    from app.workflow import orchestrator

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    monkeypatch.setenv("MERIDIAN_MAX_COST_PER_ANALYSIS_USD", "0.33")
    config.reload_settings()
    from app.llm import anthropic_client

    monkeypatch.setattr(anthropic_client, "_send", lambda *a, **k: pytest.fail("the workflow must go through the scripted model"))
    monkeypatch.setattr(anthropic_client, "count_prompt_tokens", lambda *a, **k: pytest.fail("the workflow must go through the scripted model"))

    def make(domain="ev"):
        if domain == "ev":
            m = Model(["Tesla", "General Motors", "Ford", "Hyundai"], ["EV sales | units | higher", "Revenue | USD million | higher"],
                      {"EV sales": (r"\bsold\b", "units"), "Revenue": (r"revenues?", "USD million")})
        elif domain == "pb":
            m = Model(["Avenly", "Grainfield"], ["Retail sales | EUR million | higher", "Revenue | EUR million | higher"],
                      {"Retail sales": (r"retail sales of", "EUR million"), "Revenue": (r"revenue", "EUR million")})
        else:
            m = Model(["Thermira", "Kaldvik", "Solenne"], ["Brand recognition | % | higher"], {"Brand recognition": (r"recogni", "%")})
        monkeypatch.setattr(orchestrator, "_call", m.call)
        monkeypatch.setattr(orchestrator, "_count", m.count)
        return m
    return client, make


def ev_project(client, docs=None, name="EV test", scope=("United States",), question=None):
    docs = docs or EV_DOCS
    pid = client.post("/api/projects", json={"name": name, "scope": list(scope), "question": question or EV_QUESTION, "allowDuplicateName": True}).json()["id"]
    for name, (pub, region, text) in docs.items():
        r = client.post(f"/api/projects/{pid}/sources", files=[("files", (name, text.encode(), "text/markdown"))])
        assert r.status_code == 201, r.text
        assert r.json()["accepted"], r.text
        sid = r.json()["accepted"][0]["id"]
        patch = {"publisher": pub, "region": region}
        if name.startswith("kbb"):
            patch["origin"] = "Cox Automotive"  # a brand of the same research group: not independent of the Cox report
        client.patch(f"/api/projects/{pid}/sources/{sid}", json=patch)
    return pid, [f"D{i}" for i in range(1, len(docs) + 1)]


def hp_project(client):
    pid = client.post("/api/projects", json={"name": "Heat pumps", "scope": ["Nordics", "Germany"], "question": HP_QUESTION}).json()["id"]
    assert upload(client, pid, *SAMPLE_DOCS).status_code == 201
    for sid, region, pub in (("D1", "Nordics", "Nordic Heat Review"), ("D2", "Company-wide (global operations)", "Thermira"), ("D3", "Germany", "Wärmeblick Research")):
        client.patch(f"/api/projects/{pid}/sources/{sid}", json={"region": region, "publisher": pub})
    return pid, ["D1", "D2", "D3"]


def start(client, pid, ids, question, amount, key=None, modules=None):
    body = {"question": question, "sourceIds": ids, "confirmedMaxCostUsd": amount, "idempotencyKey": key or uuid.uuid4().hex}
    if modules is not None:
        body["modules"] = modules
    r = client.post(f"/api/projects/{pid}/workflow", json=body)
    assert r.status_code == 202, r.text
    return r.json()


def finish(client, run_id):
    import time

    end = time.time() + 30
    while time.time() < end:
        r = client.get(f"/api/runs/{run_id}").json()
        if r["status"] in ("completed", "failed"):
            return r
        time.sleep(0.05)
    raise AssertionError("workflow did not finish")


def tasks(client, run_id):
    return {t["key"]: t for t in client.get(f"/api/runs/{run_id}/workflow").json()["tasks"]}


def modules(client, run_id):
    return {m["key"]: m for m in client.get(f"/api/runs/{run_id}/workflow").json()["modules"]}


def ledger(run_id):
    from app import db

    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM spend_ledger WHERE run_id=? ORDER BY created_at", (run_id,))]


# ── Planning ──────────────────────────────────────────────────────────────────


def test_plan_is_free_explains_relevance_and_covers_two_domains(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    p = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids}).json()
    mods = {x["key"]: x for x in p["modules"]}
    assert m.calls == [] and m.counts == []  # planning sends nothing
    assert all(mods[k]["status"] == "planned" for k in ("market", "competitors", "pricing", "regulation", "crosssource", "strategy", "executive"))
    assert any("asks about it" in r for r in mods["competitors"]["reasons"])
    assert mods["sources"]["coverage"]["documents"] == 6
    # Cox and its KBB brand count as one independent source: 6 documents, 5 independent organisations.
    assert mods["sources"]["coverage"]["independentSources"] == 5
    keys = [t["key"] for t in p["tasks"]]
    assert keys[:4] == ["market", "consumers", "pricing", "regulation"] and "competitors.roster" in keys and keys[-1] == "executive"
    assert p["requests"] == len(keys) and p["maxCostUsd"] == pytest.approx(sum(t["estMaxCostUsd"] for t in p["tasks"]), abs=1e-6)
    assert p["maxCostUsd"] < 0.33 and all(t["maxOutputTokens"] <= 8000 for t in p["tasks"])  # small, bounded tasks

    client2 = client
    pid2, ids2 = hp_project(client2)
    p2 = client2.post(f"/api/projects/{pid2}/workflow/plan", json={"question": "Which heat pump brands do German homeowners recognise?", "sourceIds": ids2}).json()
    mods2 = {x["key"]: x for x in p2["modules"]}
    assert mods2["competitors"]["status"] == "planned"
    # The three short samples hold only two consumer passages: relevant (asked about) but insufficient, so nothing is sent for it.
    assert mods2["consumers"]["status"] == "insufficient" and "no request is sent" in mods2["consumers"]["reasons"][-1]
    assert mods2["regulation"]["status"] in ("not_applicable", "insufficient")  # not asked, little evidence: no request planned
    assert not any(t["module"] == "regulation" for t in p2["tasks"])


def test_analyst_can_remove_and_add_modules(wf):
    client, make = wf
    make("ev")
    pid, ids = ev_project(client)
    p = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": EV_QUESTION, "sourceIds": ids,
                                                                "modules": ["market", "competitors", "crosssource", "strategy", "executive"]}).json()
    mods = {x["key"]: x for x in p["modules"]}
    assert mods["pricing"]["status"] == "excluded" and not any(t["module"] == "pricing" for t in p["tasks"])


# ── Complete runs in two domains ──────────────────────────────────────────────


def test_full_ev_workflow_produces_every_section_with_like_for_like_benchmark(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    assert run["status"] == "completed" and run["outcome"] == "complete", run.get("stage")
    p = client.get(f"/api/projects/{pid}").json()
    by_module = {}
    for f in p["findings"]:
        by_module.setdefault(f["module"], []).append(f)
    assert set(by_module) >= {"market", "consumers", "pricing", "regulation"}
    assert all(f["evidenceStatus"] != "insufficient" for f in p["findings"])
    # Benchmark: one like-for-like comparison (EV sales, units, Q3 2026, United States) across four companies from two batches.
    g = p["benchmark"]["groups"]
    assert len(g) == 1 and g[0]["metric"] == "EV sales" and {c["company"] for c in g[0]["cells"]} == {"Tesla", "General Motors", "Ford", "Hyundai"}
    assert next(c for c in g[0]["cells"] if c["company"] == "Tesla")["position"] == "advantage"
    # Tesla's revenue has no counterpart: shown as not comparable, with the reason.
    nc = p["benchmark"]["notComparable"]
    assert any(x["metric"] == "Revenue" and "no other company" in x["reason"] for x in nc)
    assert p["themes"] and p["matrix"]  # also visible in the existing comparison views
    assert p["insightDetails"] and p["landscapeInsights"]
    assert p["connections"] and p["recommendationDetails"] and p["implications"] and p["takeaway"]
    assert [r["title"] for r in p["recommendationDetails"]] == ["Protect share with targeted pricing", "Hedge with hybrid line-ups"]  # F999: dropped
    assert all(len(r["findingIds"]) >= 1 for r in p["recommendationDetails"])
    wfm = {x["key"]: x for x in p["workflow"]["modules"]}
    assert all(wfm[k]["status"] in ("verified", "limited") for k in ("market", "competitors", "consumers", "pricing", "regulation", "crosssource", "strategy", "executive"))
    assert p["analysis"]["completeness"]["outcome"] == "complete"
    # Cost: per-task actuals sum to the ledger; one approval, recorded within it.
    d = client.get(f"/api/runs/{run['id']}/workflow").json()
    sent = [t for t in d["tasks"] if t["attempts"]]
    assert len(sent) == len(m.calls)
    led = ledger(run["id"])
    assert len(led) == 1 and led[0]["status"] == "recorded" and led[0]["amount_usd"] == pytest.approx(d["costUsd"], abs=1e-6) and led[0]["amount_usd"] <= 0.2
    assert all(t["maxCostUsd"] and t["costUsd"] <= t["maxCostUsd"] + 1e-9 for t in sent)
    # Facts batch 2 covered the fourth company; at most two batches exist (six companies, three per batch).
    ts = tasks(client, run["id"])
    assert ts["competitors.facts.2"]["companies"] == ["Hyundai"] and "competitors.facts.3" not in ts


def test_heat_pump_domain_runs_the_same_workflow(wf):
    client, make = wf
    m = make("hp")
    pid, ids = hp_project(client)
    run = finish(client, start(client, pid, ids, HP_QUESTION, 0.2)["run"]["id"])
    assert run["status"] == "completed"
    p = client.get(f"/api/projects/{pid}").json()
    assert p["findings"] and {c["name"] for c in p["competitors"]} >= {"Thermira", "Kaldvik"}
    # No EV vocabulary leaks into the prompts of a heat-pump analysis.
    assert not any(re.search(r"\b(EV|electric vehicle|NEVI|charging)\b", c["task"]) for c in m.calls)
    mods = {x["key"]: x for x in p["workflow"]["modules"]}
    assert mods["regulation"]["status"] in ("not_applicable", "insufficient")


# ── Bounded output contracts ──────────────────────────────────────────────────


def test_cut_off_response_keeps_complete_records_and_is_resumable(wf):
    client, make = wf
    m = make("ev")

    def cut(model, xml, task):
        full = json.dumps(model._topic(xml, task, n=3))
        return full[: full.index('"F3"') - 20], 6500, True  # break inside the third finding
    m.script["topic:market"] = cut
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    ts = tasks(client, run["id"])
    assert ts["market"]["status"] == "partial" and "2 complete record(s)" in " ".join(ts["market"]["problems"])
    p = client.get(f"/api/projects/{pid}").json()
    assert len([f for f in p["findings"] if f["module"] == "market"]) == 2  # kept unchanged; the cut-off record is discarded
    assert {x["key"]: x for x in p["workflow"]["modules"]}["market"]["status"] == "incomplete"  # cut off: kept, but resumable
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={}).json()
    assert "market" in [t["key"] for t in rp["tasks"]]


def test_oversized_and_malformed_outputs_are_reported_not_repaired(wf):
    client, make = wf
    m = make("ev")
    m.script["topic:prices"] = lambda model, xml, task: (json.dumps({**model._topic(xml, task, n=6), "records": model._topic(xml, task, n=6)["records"]
                                                                       + [{"kind": "competitor", "key": "X", "title": "X", "text": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": []},
                                                                          {"kind": "finding", "title": "missing fields"}]}), 2000, False)
    m.script["topic:customer"] = lambda model, xml, task: ("I cannot produce JSON for this.", 300, False)
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    ts = tasks(client, run["id"])
    probs = " ".join(ts["pricing"]["problems"])
    assert "did not match the record shape" in probs and "does not produce" in probs
    p = client.get(f"/api/projects/{pid}").json()
    pricing = [f for f in p["findings"] if f["module"] == "pricing"]
    assert len(pricing) >= 3  # every valid record kept (the passages allow at most this many)
    assert ts["consumers"]["status"] == "failed" and ts["consumers"]["costUsd"] > 0  # billed, nothing usable, not retried
    assert sum(1 for c in m.calls if c["which"] == "topic:customer") == 1
    assert {x["key"]: x for x in p["workflow"]["modules"]}["consumers"]["status"] == "failed"
    assert run["outcome"] == "incomplete"


def test_more_findings_than_allowed_are_all_kept_and_flagged(wf):
    client, make = wf
    m = make("ev")
    m.findings_per_topic = 6
    pid, ids = ev_project(client)
    # Give the market task more passages than four findings need.
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    ts = tasks(client, run["id"])
    over = [k for k, t in ts.items() if any("against a maximum of 4" in x for x in t["problems"])]
    assert over, "a task returning more than 4 findings is reported"
    p = client.get(f"/api/projects/{pid}").json()
    assert len([f for f in p["findings"] if f.get("module") == "market"]) > 4  # kept, not truncated
    assert len(p["priorityFindings"]) <= 12  # only a bounded subset feeds synthesis


# ── Dependencies, failure isolation, resume ───────────────────────────────────


def _drop(kind):
    from app.llm.anthropic_client import LLMError

    def f(model, xml, task):
        raise LLMError(kind, f"simulated {kind}")
    return f


def test_failed_benchmark_keeps_other_modules_and_resume_completes_without_recharging(wf):
    client, make = wf
    m = make("ev")
    m.script["roster"] = _drop("connection")  # no usage returned: billing uncertain
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    ts = tasks(client, run["id"])
    assert ts["competitors.roster"]["status"] == "uncertain" and ts["competitors.roster"]["countedAtMax"]
    assert ts["competitors.facts.1"]["status"] == "skipped" and ts["competitors.insights"]["status"] == "skipped"
    assert all(ts[k]["status"] == "completed" for k in ("market", "consumers", "pricing", "regulation", "crosssource", "strategy", "executive"))
    p = client.get(f"/api/projects/{pid}").json()
    mods = {x["key"]: x for x in p["workflow"]["modules"]}
    assert mods["competitors"]["status"] == "failed" and run["outcome"] == "incomplete"
    assert "Competitor analysis and benchmarking" in p["analysis"]["completeness"]["missing"]
    first_ids = [f["id"] for f in p["findings"]]
    # Uncertain task counted at its exact maximum in the ledger; never re-sent automatically.
    assert sum(1 for c in m.calls if c["kind"] == "roster") == 1
    led = ledger(run["id"])
    assert led[0]["amount_usd"] == pytest.approx(sum(t["costUsd"] for t in ts.values()), abs=1e-6)
    assert ts["competitors.roster"]["costUsd"] == pytest.approx(ts["competitors.roster"]["maxCostUsd"])

    # Resume plan: uncertain tasks are excluded unless explicitly included.
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={}).json()
    assert "competitors.roster" not in [t["key"] for t in rp["tasks"]] and rp["uncertainTasks"] == ["competitors.roster"]
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={"includeUncertain": True}).json()
    keys = [t["key"] for t in rp["tasks"]]
    assert keys[:3] == ["competitors.roster", "competitors.facts.1", "competitors.facts.2"] and "market" not in keys
    assert "strategy" in keys and "executive" in keys  # refresh of synthesis whose inputs change
    del m.script["roster"]
    before = len(m.calls)
    r = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"includeUncertain": True, "confirmedMaxCostUsd": rp["maxCostUsd"],
                                                                     "idempotencyKey": "resume-" + uuid.uuid4().hex})
    assert r.status_code == 202, r.text
    run2 = finish(client, run["id"])
    sent = [c["which"] for c in m.calls[before:]]
    assert not any(s.startswith("topic:") for s in sent)  # completed paid tasks are never sent again
    assert run2["outcome"] == "complete"
    p2 = client.get(f"/api/projects/{pid}").json()
    assert [f["id"] for f in p2["findings"]] == first_ids  # stable IDs: earlier review decisions stay attached
    assert p2["benchmark"]["groups"]
    led = ledger(run["id"])
    assert len(led) == 2 and all(x["status"] == "recorded" for x in led)
    total = sum(x["amount_usd"] for x in led)
    assert total <= 0.33 and client.get(f"/api/runs/{run['id']}").json()["billing"]["approvals"] == 2


def test_strategy_is_insufficient_without_enough_findings_and_independent_modules_continue(wf):
    client, make = wf
    m = make("ev")
    no = lambda model, xml, task: (json.dumps({"status": "no_evidence", "evidence_gaps": ["none"], "records": []}), 200, False)  # noqa: E731
    for k in ("topic:market", "topic:customer", "topic:prices"):
        m.script[k] = no
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    ts = tasks(client, run["id"])
    assert ts["market"]["status"] == "insufficient" and ts["regulation"]["status"] == "completed"
    assert ts["strategy"]["status"] == "insufficient" and "at least 3 verified findings" in ts["strategy"]["note"]
    assert ts["executive"]["status"] == "completed"  # only needs one verified finding
    assert not any(c["kind"] == "strategy" for c in m.calls)
    mods = modules(client, run["id"])
    assert mods["market"]["status"] == "insufficient" and mods["strategy"]["status"] == "insufficient"
    assert run["outcome"] == "complete"  # every module ran or reported insufficient evidence; nothing was invented


def test_timeout_is_uncertain_counted_at_maximum_and_never_resent(wf):
    client, make = wf
    m = make("ev")
    m.script["topic:regulation"] = _drop("timeout")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    ts = tasks(client, run["id"])
    t = ts["regulation"]
    assert t["status"] == "uncertain" and t["costUsd"] == pytest.approx(t["maxCostUsd"]) and "uncertain" in t["note"]
    assert sum(1 for c in m.calls if c["which"] == "topic:regulation") == 1
    led = ledger(run["id"])[0]
    assert led["amount_usd"] == pytest.approx(sum(x["costUsd"] for x in ts.values()), abs=1e-6)


def test_not_billed_error_costs_nothing(wf):
    client, make = wf
    m = make("ev")
    m.script["topic:regulation"] = _drop("rate_limit")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    t = tasks(client, run["id"])["regulation"]
    assert t["status"] == "failed" and t["costUsd"] == 0 and not t["countedAtMax"]


# ── Duplicate requests and budgets ────────────────────────────────────────────


def test_duplicate_start_and_resume_requests_never_duplicate_paid_work(wf):
    client, make = wf
    m = make("ev")
    m.script["topic:regulation"] = _drop("rate_limit")
    pid, ids = ev_project(client)
    key = "same-approval-" + uuid.uuid4().hex
    a = start(client, pid, ids, EV_QUESTION, 0.2, key=key)
    run = finish(client, a["run"]["id"])
    b = start(client, pid, ids, EV_QUESTION, 0.2, key=key)
    assert b["duplicate"] and b["run"]["id"] == run["id"] and len(ledger(run["id"])) == 1
    calls = len(m.calls)
    del m.script["topic:regulation"]
    rk = "resume-" + uuid.uuid4().hex
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={"refresh": False}).json()
    assert [t["key"] for t in rp["tasks"]] == ["regulation"]
    r1 = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": rp["maxCostUsd"], "idempotencyKey": rk, "refresh": False})
    r2 = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": rp["maxCostUsd"], "idempotencyKey": rk, "refresh": False})
    assert r1.status_code == 202 and r2.status_code == 202 and r2.json()["duplicate"]
    finish(client, run["id"])
    assert len(m.calls) == calls + 1 and len(ledger(run["id"])) == 2
    # A different key while nothing is left to resume: refused, nothing reserved.
    r3 = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": 0.01, "idempotencyKey": "other-" + uuid.uuid4().hex, "refresh": False})
    assert r3.status_code == 409 and len(ledger(run["id"])) == 2


def test_concurrent_resume_of_a_running_workflow_is_refused(wf):
    client, make = wf
    m = make("ev")
    m.script["topic:regulation"] = _drop("rate_limit")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    from app import db

    with db.connect() as conn:  # the run is (still) running
        conn.execute("UPDATE runs SET status='running' WHERE id=?", (run["id"],))
    r = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": 0.02, "idempotencyKey": "k-" + uuid.uuid4().hex})
    assert r.status_code == 409 and len(ledger(run["id"])) == 1


def test_budget_exhaustion_stops_tasks_within_the_approval_and_cap_limits_resume(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    # Each task's exact maximum is about $0.0035-0.0042 at 2,000 prompt tokens; approve enough for only a few.
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.012)["run"]["id"])
    ts = tasks(client, run["id"])
    budget_tasks = [k for k, t in ts.items() if t["status"] == "budget"]
    assert budget_tasks and run["outcome"] == "incomplete"
    led = ledger(run["id"])[0]
    assert led["amount_usd"] <= 0.012 and sum(t["costUsd"] for t in ts.values()) <= 0.012
    assert len(m.calls) == sum(1 for t in ts.values() if t["attempts"])
    # Resume above what the per-analysis cap leaves for this run is refused before anything is reserved.
    r = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": 0.33, "idempotencyKey": "k-" + uuid.uuid4().hex})
    assert r.status_code == 422 and "per-analysis cap" in r.json()["detail"] and len(ledger(run["id"])) == 1
    # Above the per-analysis cap at start: refused, nothing sent.
    body = {"question": EV_QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.34, "idempotencyKey": uuid.uuid4().hex}
    assert client.post(f"/api/projects/{pid}/workflow", json=body).status_code == 422


def test_overall_safeguard_refuses_a_workflow_that_does_not_fit(wf, monkeypatch):
    client, make = wf
    m = make("ev")
    from app import config

    monkeypatch.setenv("MERIDIAN_BUDGET_USD", "0.01")
    config.reload_settings()
    pid, ids = ev_project(client)
    body = {"question": EV_QUESTION, "sourceIds": ids, "confirmedMaxCostUsd": 0.05, "idempotencyKey": uuid.uuid4().hex}
    r = client.post(f"/api/projects/{pid}/workflow", json=body)
    assert r.status_code == 402 and m.calls == [] and m.counts == []


# ── Restart recovery ──────────────────────────────────────────────────────────


def test_restart_while_a_task_is_in_flight_counts_it_at_maximum_and_never_resends(wf, monkeypatch):
    client, make = wf
    m = make("ev")
    from app.workflow import orchestrator

    real = m.call

    def crash(xml, task, model, kind):
        if kind.key == "topic" and "Focus: regulation" in task:
            raise SystemExit  # the process dies mid-request (not an LLMError, not an Exception)
        return real(xml, task, model, kind)
    monkeypatch.setattr(orchestrator, "_call", crash)
    monkeypatch.setattr(orchestrator, "_spawn", lambda run_id, auth_id, project_id, refresh_keys=None: None)  # run inline below
    pid, ids = ev_project(client)
    out = start(client, pid, ids, EV_QUESTION, 0.2)
    run_id = out["run"]["id"]
    from app import db

    with db.connect() as conn:
        auth = conn.execute("SELECT id FROM workflow_auth WHERE run_id=?", (run_id,)).fetchone()["id"]
    with pytest.raises(SystemExit):
        orchestrator.execute(run_id, auth, [])
    ts = tasks(client, run_id)
    assert ts["regulation"]["status"] == "sending" and ts["market"]["status"] == "completed"
    orchestrator.recover()  # what the backend does on start-up
    ts = tasks(client, run_id)
    assert ts["regulation"]["status"] == "uncertain" and ts["regulation"]["costUsd"] == pytest.approx(ts["regulation"]["maxCostUsd"])
    assert ts["competitors.roster"]["status"] == "planned"  # queued work returns to "not started", nothing is sent
    led = ledger(run_id)[0]
    assert led["status"] == "recorded" and led["amount_usd"] == pytest.approx(sum(t["costUsd"] for t in ts.values()), abs=1e-6)
    r = client.get(f"/api/runs/{run_id}").json()
    assert r["status"] == "completed" and r["outcome"] == "incomplete"
    calls = len(m.calls)
    orchestrator.recover()  # idempotent
    assert len(m.calls) == calls and len(ledger(run_id)) == 1


# ── Evidence quality ──────────────────────────────────────────────────────────


def test_single_source_period_and_independence_checks(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    singles = [f for f in p["findings"] if any(c["kind"] == "single_source" for c in f["checks"])]
    assert singles and all(f["independence"]["independent"] == 1 for f in singles)
    # A finding citing the Cox report and its KBB brand: two documents, one independent source.
    cox = [f for f in p["findings"] if {"D1", "D2"} <= {g for x in f["independence"]["groups"] for g in x["sourceIds"]}]
    for f in cox:
        assert f["independence"]["documents"] >= 2 and f["independence"]["independent"] < f["independence"]["documents"]
    src = {s["id"]: s for s in p["sources"]}
    assert src["D2"]["independenceGroup"] == "Cox Automotive" and src["D1"]["independenceGroup"] == "Cox Automotive"


def test_missing_market_data_is_insufficient_and_not_sent(wf):
    client, make = wf
    m = make("hp")
    pid, ids = hp_project(client)
    p = client.post(f"/api/projects/{pid}/workflow/plan", json={"question": "What do homeowners say about installers?", "sourceIds": ["D3"]}).json()
    mods = {x["key"]: x for x in p["modules"]}
    insufficient = [k for k, v in mods.items() if v["status"] == "insufficient"]
    assert insufficient, "a relevant module with too few passages is marked insufficient"
    for k in insufficient:
        assert not any(t["module"] == k for t in p["tasks"]) and "no request is sent" in " ".join(mods[k]["reasons"]) or k in ("crosssource", "strategy", "executive")


def test_incompatible_competitor_metrics_are_not_compared(wf):
    client, make = wf
    m = make("ev")
    m.fact_rules = {"EV sales": (r"\bsold\b|\bdelivered\b", "units")}

    def mixed(model, xml, task):
        data = model._facts(xml, task)
        for r in data["records"]:  # Tesla's figure reported globally and for a different period
            if r["title"] == "Tesla":
                r["tags"] = [t if not t.startswith(("geography=", "period=")) else ("geography=Global" if t.startswith("geography=") else "period=FY2025") for t in r["tags"]]
        return json.dumps(data), 1200, False
    m.script["facts"] = mixed
    pid, ids = ev_project(client)
    finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    g = p["benchmark"]["groups"]
    assert g and all("Tesla" not in {c["company"] for c in x["cells"]} for x in g)
    assert any(x["company"] == "Tesla" and "no other company" in x["reason"] for x in p["benchmark"]["notComparable"])


def test_value_not_in_cited_passage_is_excluded_from_comparison(wf):
    client, make = wf
    m = make("ev")

    def wrong(model, xml, task):
        data = model._facts(xml, task)
        for r in data["records"]:
            if r["title"] == "Ford":
                r["tags"] = [("value=25000" if t.startswith("value=") else t) for t in r["tags"]]
        return json.dumps(data), 1200, False
    m.script["facts"] = wrong
    pid, ids = ev_project(client)
    finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    assert any(x["company"] == "Ford" and "value not found in the cited passage" in x["reason"] for x in p["benchmark"]["notComparable"])
    assert all("Ford" not in {c["company"] for c in x["cells"]} for x in p["benchmark"]["groups"])


def test_citation_failures_are_rejected_and_reported(wf):
    client, make = wf
    m = make("ev")

    def bad(model, xml, task):
        data = model._topic(xml, task)
        data["records"][0]["cites"] = ["D1-1 | supports | words that appear nowhere in this passage at all for sure"]
        return json.dumps(data), 1500, False
    m.script["topic:regulation"] = bad
    pid, ids = ev_project(client)
    finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    reg = [f for f in p["findings"] if f["module"] == "regulation"]
    assert any(f["evidenceStatus"] == "insufficient" and any(c["kind"] == "no_support" for c in f["checks"]) for f in reg)
    assert p["analysis"]["validation"]["rejected"]
    assert reg[0]["id"] not in p["priorityFindings"]  # unsupported findings never feed synthesis


# ── Preservation ──────────────────────────────────────────────────────────────


def test_team_app_cannot_use_the_workflow(monkeypatch, client):
    from app import config
    from app.workflow import orchestrator

    monkeypatch.setenv("MERIDIAN_FRIENDS_MODE", "true")
    config.reload_settings()
    with pytest.raises(orchestrator.WorkflowError) as e:
        orchestrator.make_plan("p_x", "How is the market changing?", ["D1"], "claude-haiku-5-5")
    assert e.value.status == 403


def test_earlier_single_pass_and_staged_runs_still_display(client, monkeypatch):
    """A saved single-pass run keeps its own completeness view; the workflow fields are simply absent."""
    pid = client.post("/api/projects", json={"name": "Old", "question": "How is competition in heat pumps changing?"}).json()["id"]
    assert upload(client, pid, *SAMPLE_DOCS).status_code == 201
    r = client.post(f"/api/projects/{pid}/analysis", json={"question": "How is competition in heat pumps changing?", "sourceIds": ["D1", "D2", "D3"], "provider": "mock"})
    wait_for_run(client, r.json()["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    assert p["findings"] and p["workflow"] is None and p["benchmark"] is None
    assert "independence" in p["findings"][0]


def test_plant_based_drinks_domain_completes_every_module(wf):
    client, make = wf
    m = make("pb")
    pid, ids = ev_project(client, PB_DOCS, "Plant-based drinks", ("France",), PB_QUESTION)
    run = finish(client, start(client, pid, ids, PB_QUESTION, 0.2)["run"]["id"])
    assert run["status"] == "completed" and run["outcome"] == "complete", run["stage"]
    p = client.get(f"/api/projects/{pid}").json()
    assert {f["module"] for f in p["findings"]} >= {"market", "consumers", "pricing", "regulation"}
    g = p["benchmark"]["groups"]
    assert len(g) == 1 and (g[0]["metric"], g[0]["geography"], g[0]["period"]) == ("Retail sales", "France", "2025")
    assert {c["company"] for c in g[0]["cells"]} == {"Avenly", "Grainfield"}
    assert not any(re.search(r"\b(EV|electric|vehicle|automaker)\b", c["task"] + c["xml"]) for c in m.calls)
    mods = {x["key"]: x["status"] for x in p["workflow"]["modules"]}
    assert all(mods[k] in ("verified", "limited") for k in ("market", "competitors", "consumers", "pricing", "regulation", "crosssource", "strategy", "executive"))


# ── Recovery when nothing was produced ────────────────────────────────────────


def test_run_where_every_task_fails_is_saved_visible_and_resumable(wf):
    client, make = wf
    m = make("ev")
    m.script["topic:market"] = _drop("timeout")  # the first task: billing uncertain
    for k in ("topic:customer", "topic:prices", "topic:regulation", "roster"):
        m.script[k] = _drop("rate_limit")  # rejected before processing: not billed
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    assert run["status"] == "failed" and run["outcome"] == "incomplete" and run["analysisMode"] == "workflow"
    # Visible: as the project's latest run, and through its workflow record (modules and tasks).
    p = client.get(f"/api/projects/{pid}").json()
    assert p["analysis"]["latestRun"]["id"] == run["id"] and p["analysis"]["latestRun"]["outcome"] == "incomplete"
    d = client.get(f"/api/runs/{run['id']}/workflow").json()
    assert {x["key"] for x in d["modules"]} >= {"market", "competitors", "strategy"} and d["tasks"]
    assert d["tasks"][0]["status"] == "uncertain"
    # Resume without acknowledging uncertain billing: the market task is not offered, and no dependent task is offered
    # merely to wait on it again.
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={}).json()
    keys = [t["key"] for t in rp["tasks"]]
    assert "market" not in keys and {"consumers", "pricing", "regulation", "competitors.roster"} <= set(keys)
    assert rp["uncertainTasks"] == ["market"]
    for k in ("topic:customer", "topic:prices", "topic:regulation", "roster"):
        del m.script[k]
    before = len(m.calls)
    r = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": rp["maxCostUsd"], "idempotencyKey": "r1-" + uuid.uuid4().hex})
    assert r.status_code == 202, r.text
    run2 = finish(client, run["id"])
    assert run2["status"] == "completed" and run2["outcome"] == "incomplete"  # market still uncertain: never resent without consent
    assert not any(c["which"] == "topic:market" for c in m.calls[before:])
    # Explicit acknowledgement re-sends it; the run then completes.
    del m.script["topic:market"]
    rp2 = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={"includeUncertain": True}).json()
    assert rp2["tasks"][0]["key"] == "market"
    r = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"includeUncertain": True, "confirmedMaxCostUsd": rp2["maxCostUsd"], "idempotencyKey": "r2-" + uuid.uuid4().hex})
    assert r.status_code == 202
    run3 = finish(client, run["id"])
    assert run3["outcome"] == "complete", [(k, v["status"], v["notes"]) for k, v in modules(client, run["id"]).items() if v["status"] in ("incomplete", "failed", "not_started")]
    assert len(ledger(run["id"])) == 3
    assert sum(1 for c in m.calls if c["which"] == "topic:market") == 2


def test_only_uncertain_tasks_left_offers_nothing_until_acknowledged(wf):
    client, make = wf
    m = make("ev")
    for k in ("topic:market", "topic:customer", "topic:prices", "topic:regulation", "roster"):
        m.script[k] = _drop("connection")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    assert run["status"] == "failed"
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={}).json()
    assert rp["tasks"] == [] and len(rp["uncertainTasks"]) == 5 and rp["waiting"]
    r = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": 0.05, "idempotencyKey": "x-" + uuid.uuid4().hex})
    assert r.status_code == 409 and len(ledger(run["id"])) == 1


# ── Contract shortfalls and cut-off dependencies (as in the first real run, R3) ─


def test_cut_off_roster_makes_benchmark_wait_and_the_run_incomplete(wf):
    client, make = wf
    m = make("ev")

    def cut(model, xml, task):
        full = json.dumps(model._roster(xml, task))
        i = full.index('{"kind": "competitor", "key": "General Motors"')
        return full[:i + 30], 7000, True  # only the first company is complete
    m.script["roster"] = cut
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    ts = tasks(client, run["id"])
    assert ts["competitors.roster"]["status"] == "partial"
    assert ts["competitors.facts.1"]["status"] == "skipped" and "incomplete" in ts["competitors.facts.1"]["note"]
    assert ts["competitors.facts.2"]["status"] == "skipped" and ts["competitors.insights"]["status"] == "skipped"
    mods = modules(client, run["id"])
    assert mods["competitors"]["status"] == "incomplete" and run["outcome"] == "incomplete"
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={}).json()
    keys = [t["key"] for t in rp["tasks"]]
    assert keys[:2] == ["competitors.roster", "competitors.facts.1"] and "crosssource" not in keys  # findings unchanged: no cross-source refresh


def test_strategy_without_recommendations_is_a_shortfall_not_complete(wf):
    client, make = wf
    m = make("ev")

    def no_recs(model, xml, task):
        data = model._strategy(xml, task)
        data["records"] = [r for r in data["records"] if r["kind"] == "implication"]
        return json.dumps(data), 2300, False
    m.script["strategy"] = no_recs
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    t = tasks(client, run["id"])["strategy"]
    assert t["status"] == "partial" and any("minimum of 2" in x for x in t["problems"])
    assert modules(client, run["id"])["strategy"]["status"] == "incomplete" and run["outcome"] == "incomplete"
    p = client.get(f"/api/projects/{pid}").json()
    assert p["implications"] and not p["recommendationDetails"]


def test_recheck_applies_current_contracts_to_a_saved_run_without_ai_calls(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    from app import db
    from app.workflow import orchestrator

    with db.connect() as conn:  # simulate a run saved before the minimum was enforced: strategy output without recommendations
        out = db.loads(conn.execute("SELECT output FROM run_tasks WHERE run_id=? AND key='strategy'", (run["id"],)).fetchone()[0])
        out["records"] = [r for r in out["records"] if r["kind"] != "recommendation"]
        conn.execute("UPDATE run_tasks SET output=? WHERE run_id=? AND key='strategy'", (db.dumps(out), run["id"]))
    calls, led = len(m.calls), ledger(run["id"])
    res = orchestrator.recheck(run["id"], "Test re-check.")
    assert res["outcome"] == "incomplete" and any("Implications" in c for c in res["changes"])
    assert len(m.calls) == calls and ledger(run["id"]) == led  # no AI call, no spending change
    p = client.get(f"/api/projects/{pid}").json()
    assert p["systemNotes"][0]["text"] == "Test re-check." and p["analysis"]["run"]["outcome"] == "incomplete"


def test_recommendations_must_link_to_verified_findings_to_count(wf):
    client, make = wf
    m = make("ev")

    def unlinked(model, xml, task):
        data = model._strategy(xml, task)
        for r in data["records"]:
            if r["kind"] == "recommendation":
                r["links"] = ["F999"]  # two recommendations returned, none linked to a verified finding
        return json.dumps(data), 2300, False
    m.script["strategy"] = unlinked
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    mods = modules(client, run["id"])
    assert mods["strategy"]["status"] == "incomplete" and run["outcome"] == "incomplete"
    assert any("at least 2 are required" in n for n in mods["strategy"]["notes"])
    assert client.get(f"/api/projects/{pid}").json()["recommendationDetails"] == []  # nothing invented


def test_roster_contract_structure():
    """The company-identification contract: same two-shape structure Claude Haiku 5.5 accepted for every other task."""
    from app.workflow import checks as C, tasks as T

    k = T.KINDS["roster"]
    s = k.schema
    assert set(s["properties"]) == {"metrics", "records"} and s["required"] == ["metrics", "records"] and s["additionalProperties"] is False
    ref = s["properties"]["records"]["items"].get("$ref", "")
    rec = s["$defs"][ref.rsplit("/", 1)[-1]] if ref else s["properties"]["records"]["items"]
    assert ref.endswith("/WRecord") and set(s["$defs"]) == {"WRecord"}
    assert set(rec["properties"]) == {"kind", "key", "title", "text", "detail", "extra", "tags", "links", "cites"}
    assert json.dumps(s).count('"type": "object"') == 2 and "enum" not in json.dumps(s)
    assert k.max_tokens == 7000 and C.LIMITS["competitor"] == 6 and T.MAX_FACT_BATCHES == 2
    R = lambda n: {"kind": "competitor", "key": n, "title": n, "text": f"{n} sold cars.", "detail": "", "extra": "", "tags": ["segment=EV"], "links": [], "cites": ["D1-1 | supports | x"]}
    ok = C.parse("roster", json.dumps({"metrics": ["EV sales | units | higher", "Share | % | higher"], "records": [R("A"), R("B")]}), k.model_cls, False)
    assert ok["usable"] and not ok["short"] and not ok["problems"]
    few = C.parse("roster", json.dumps({"metrics": ["EV sales | units | higher"], "records": [R("A")]}), k.model_cls, False)
    assert few["short"] and len(few["problems"]) == 2
    cut = C.parse("roster", json.dumps({"metrics": ["EV sales | units | higher", "Share | % | higher"], "records": [R("A"), R("B")]})[:-60], k.model_cls, True)
    assert cut["usable"] and cut["recovered"] and len(cut["data"]["records"]) == 1


def test_executive_is_not_refreshed_when_a_resumed_task_fails_again(wf):
    client, make = wf
    m = make("ev")
    m.script["roster"] = _drop("rate_limit")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={}).json()
    assert "executive" in [t["key"] for t in rp["tasks"]]
    before = len(m.calls)
    r = client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": rp["maxCostUsd"], "idempotencyKey": "e-" + uuid.uuid4().hex})
    assert r.status_code == 202
    finish(client, run["id"])
    sent = [c["kind"] for c in m.calls[before:]]
    assert sent == ["roster"]  # failed again: no company figures, no insights, no executive refresh, no retry
    t = tasks(client, run["id"])
    assert "Not refreshed" in t["executive"]["note"] and t["competitors.facts.1"]["status"] == "skipped"


def test_facts_with_the_wrong_kind_are_set_aside_and_the_task_stays_unfinished(wf):
    client, make = wf
    m = make("ev")

    def mislabel(model, xml, task):
        data = model._facts(xml, task)
        if "Tesla" in task:
            for r in data["records"]:
                r["kind"] = "finding"  # as Claude Haiku 5.5 did in R3: never relabelled
        return json.dumps(data), 2000, False
    m.script["facts"] = mislabel
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    t = tasks(client, run["id"])["competitors.facts.1"]
    assert t["status"] == "partial" and any("could be used" in p for p in t["problems"])
    assert modules(client, run["id"])["competitors"]["status"] == "incomplete" and run["outcome"] == "incomplete"
    from app import db
    with db.connect() as conn:  # the response is kept for audit
        h = db.loads(conn.execute("SELECT history FROM run_tasks WHERE run_id=? AND key='competitors.facts.1'", (run["id"],)).fetchone()[0])
    assert '"finding"' in h[-1]["rawText"]


def test_negative_values_in_table_rows_are_found():
    from app.workflow.checks import value_in_text

    assert value_in_text(-80.2, "Row: Ford | 6,047 | 30,612 | -80.2% | 22,653") and value_in_text(-4.8, "an EBIT loss of $(4.8) billion")
    assert not value_in_text(-80.3, "Row: Ford | -80.2%")


def test_summary_written_before_newer_results_is_out_of_date(wf):
    client, make = wf
    m = make("ev")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    from app import db
    from app.workflow import orchestrator

    with db.connect() as conn:  # strategy completed after the executive summary was written
        n = conn.execute("SELECT MAX(completed_order) FROM run_tasks WHERE run_id=?", (run["id"],)).fetchone()[0]
        conn.execute("UPDATE run_tasks SET completed_order=? WHERE run_id=? AND key='strategy'", (n + 1, run["id"]))
    res = orchestrator.recheck(run["id"], "test")
    mods = modules(client, run["id"])
    assert mods["executive"]["status"] == "incomplete" and any("Out of date" in x for x in mods["executive"]["notes"]) and res["outcome"] == "incomplete"


def test_suppliers_are_not_benchmarked_against_automakers(wf):
    client, make = wf
    m = make("ev")
    base = m._roster

    def roster(xml, task):
        d = base(xml, task)
        for r in d["records"]:
            if r["title"] == "Hyundai":
                r["text"] = "Hyundai is described here as a battery supplier to automakers (test)."
        return d
    m._roster = roster
    pid, ids = ev_project(client)
    finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    assert [s["name"] for s in p["benchmark"]["suppliers"]] == ["Hyundai"]
    assert all("Hyundai" not in {c["company"] for c in g["cells"]} for g in p["benchmark"]["groups"])
    assert {c["company"] for c in p["benchmark"]["groups"][0]["cells"]} == {"Tesla", "General Motors", "Ford"}


def test_refresh_is_skipped_when_inputs_are_unchanged(wf):
    client, make = wf
    m = make("ev")
    m.script["topic:regulation"] = _drop("rate_limit")
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.2)["run"]["id"])
    m.script["topic:regulation"] = lambda model, xml, task: (json.dumps({"status": "no_evidence", "evidence_gaps": [], "records": []}), 100, False)
    rp = client.post(f"/api/runs/{run['id']}/workflow/resume-plan", json={}).json()
    assert "strategy" in [t["key"] for t in rp["tasks"]] and "executive" in [t["key"] for t in rp["tasks"]]
    before = len(m.calls)
    client.post(f"/api/runs/{run['id']}/workflow/resume", json={"confirmedMaxCostUsd": rp["maxCostUsd"], "idempotencyKey": "u-" + uuid.uuid4().hex})
    finish(client, run["id"])
    sent = [c["which"] for c in m.calls[before:]]
    assert sent == ["topic:regulation"]  # no new finding: cross-source, strategy and executive inputs unchanged, nothing re-sent
    ts = tasks(client, run["id"])
    assert "inputs are unchanged" in ts["strategy"]["note"] and "inputs are unchanged" in ts["executive"]["note"]


def test_synthesis_tasks_never_see_their_own_status():
    from app.workflow import merge

    a = {"findings": [], "evidence": {}, "priorityFindings": [], "contradictions": [], "benchmark": None, "recommendationDetails": [], "implications": [],
         "workflow": {"modules": [{"key": k, "label": k.title(), "statusLabel": "Incomplete · resumable", "notes": ["Out of date"]} for k in ("market", "strategy", "executive")]}}
    s, e = merge.strategy_context(a), merge.executive_context(a)
    assert "- Strategy:" not in s and "- Market:" in s and "- Executive:" in s
    assert "- Executive:" not in e and "- Strategy:" in e
