"""Analysis engine contracts (offline, scripted model): competitor profiles and roles, companies named but not assessed,
forecasts and definitions, revisions versus contradictions, company- versus brand-level figures, and structured
recommendations linked to findings and benchmark cells. Synthetic fixtures; no output here is real AI output."""
from __future__ import annotations

import json
import re

from tests.test_workflow import EV_QUESTION, PB_DOCS, PB_QUESTION, _q, ev_project, finish, start, wf  # noqa: F401


def _rec(**k):
    return {"key": "", "title": "", "text": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": [], **k}


def test_profiles_are_verified_and_unassessed_companies_are_listed_not_compared(wf):
    client, make = wf
    m = make("ev")
    base_roster = m._roster

    def roster(self, xml, task):
        out = base_roster(xml, task)
        out["records"].append(_rec(kind="competitor", key="Rivian", title="Rivian", text="Named once; no figures in the passages.", tags=["assessed=no"]))
        return json.dumps(out), 900, False

    def profiles(self, xml, task):
        out = self._profiles(xml, task)
        out["records"].append(_rec(kind="profile", key="Tesla", title="Pricing position", text="Invented claim.", cites=["D1-1 | supports | words that are not in the passage"]))
        out["records"].append(_rec(kind="profile", key="Unknown Co", title="Strengths", text="Not an identified company.", cites=[]))
        return json.dumps(out), 900, False

    m.script["roster"] = roster
    m.script["profiles"] = profiles
    pid, ids = ev_project(client)
    run = finish(client, start(client, pid, ids, EV_QUESTION, 0.25)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    assert run["outcome"] == "complete", run["stage"]
    names = {c["name"] for c in p["competitors"]}
    assert "Rivian" not in names and p["benchmark"]["notAssessed"] == [{"company": "Rivian", "reason": "Named once; no figures in the passages."}]
    prof = {c["name"]: c.get("profile", []) for c in p["competitors"]}
    assert any(prof.values()) and all(x["evidence"] for v in prof.values() for x in v)
    assert not any(x["text"] == "Invented claim." for v in prof.values() for x in v)  # unverifiable quotation: dropped
    dropped = {d["title"]: d["reason"] for d in p["analysis"]["validation"]["dropped"] if d["kind"] == "profile"}
    assert any("not one of the identified companies" in r for r in dropped.values())
    mods = {x["key"]: x for x in p["workflow"]["modules"]}
    assert mods["competitors"]["counts"]["profiles"] >= 1 and any("not assessed" in n for n in mods["competitors"]["notes"])
    # The strategy task received benchmark cell IDs and the verified profiles.
    strat = next(c for c in m.calls if c["kind"] == "strategy")["xml"]
    assert re.search(r"M1\.\d+:", strat) and "<competitor_profiles>" in strat and "Strategy and moves" in strat


def test_forecasts_definitions_and_revisions_are_kept_distinct(wf):
    client, make = wf
    m = make("ev")
    base_topic = m._topic

    def topic(self, xml, task):
        out = base_topic(xml, task)
        if out["records"]:
            out["records"][0]["tags"] += ["nature=forecast", "definition=battery-electric only"]
        return json.dumps(out), 900, False

    def cross(self, xml, task):
        ps = self.passages(xml)
        a = ps[0]
        b = next(p for p in ps if p[0].split("-")[0] != a[0].split("-")[0])
        return json.dumps({"evidence_gaps": [], "records": [
            _rec(kind="contradiction", key="X1", title="Quarterly total revised", text="438,487 units.", detail="434,279 units.", extra="Same quarter.",
                 tags=["type=revision", "comparable=yes", "severity=Low", "assessment=A later report revised the figure."],
                 cites=[f"{a[0]} | {_q(a[1])}", f"{b[0]} | {_q(b[1])}"]),
            _rec(kind="contradiction", key="X2", title="Different counts", text="A.", detail="B.", extra="Definitions differ.",
                 tags=["type=definition", "comparable=no", "severity=Low", "assessment=One includes hybrids."],
                 cites=[f"{a[0]} | {_q(a[1])}", f"{b[0]} | {_q(b[1])}"])]}), 900, False

    m.script["topic:market"] = topic
    m.script["cross"] = cross
    pid, ids = ev_project(client)
    finish(client, start(client, pid, ids, EV_QUESTION, 0.25)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    fc = [f for f in p["findings"] if f.get("nature") == "forecast"]
    assert fc and fc[0]["definition"] == "battery-electric only" and any(c["kind"] == "forecast" for c in fc[0]["checks"])
    # Neither is a contradiction: both are listed as source differences, with their kind, and kept out of the conflict list.
    assert p["contradictions"] == []
    assert {x["title"]: x["category"] for x in p["sourceDifferences"]} == {"Quarterly total revised": "revision", "Different counts": "definition"}
    mods = {x["key"]: x for x in p["workflow"]["modules"]}
    assert mods["crosssource"]["counts"]["contradictions"] == 0 and mods["crosssource"]["counts"]["revisions"] == 1
    strat = next(c for c in m.calls if c["kind"] == "strategy")["xml"]
    assert "definition: battery-electric only" in strat and "forecast" in strat and "(revision)" in strat


def test_brand_level_and_company_level_figures_are_never_compared():
    from app.workflow import merge
    from app.llm.prompt import PromptDocument, PromptPassage

    text = "Alpha Group sold 500 units in Q3 2026 in Europe. The Beta brand sold 300 units in Q3 2026 in Europe. Gamma Group sold 450 units in Q3 2026 in Europe."
    docs = [PromptDocument(id="D1", title="t", filename="f", type="d", date="", publisher="p", passages=[PromptPassage("D1-1", "¶", text)])]
    comps = [{"id": f"C{i}", "name": n} for i, n in enumerate(("Alpha Group", "Beta", "Gamma Group"), start=1)]
    fact = lambda co, v, lvl: (_rec(kind="fact", key="Sales", title=co, text="x", tags=[f"value={v}", "unit=units", "period=Q3 2026", "geography=Europe", f"level={lvl}"],  # noqa: E731
                                   cites=[f"D1-1 | supports | {co if co != 'Beta' else 'The Beta brand'} sold {v} units in Q3 2026 in Europe"]), {"key": "competitors.facts.1"})
    bench, _, _ = merge.benchmark([fact("Alpha Group", 500, "company"), fact("Beta", 300, "brand"), fact("Gamma Group", 450, "company")], [],
                                  [{"name": "Sales", "unit": "units", "direction": "higher"}], comps, docs, [], {"D1-1": text})
    assert len(bench["groups"]) == 1 and {c["company"] for c in bench["groups"][0]["cells"]} == {"Alpha Group", "Gamma Group"}
    assert bench["groups"][0]["level"] == "company"
    assert any(x["company"] == "Beta" and "brand level" in x["reason"] for x in bench["notComparable"])


def test_recommendations_carry_owner_risks_validation_and_competitor_evidence(wf):
    client, make = wf
    m = make("ev")

    def strategy(self, xml, task):
        ids = re.findall(r"- (F\d+) \[", xml)
        cells = re.findall(r"- (M\d+\.\d+):", xml)
        return json.dumps({"records": [
            _rec(kind="implication", key="I1", title="Pressure", text="Meaning.", tags=["type=threat", "area=Pricing", "horizon=Near term"], links=ids[:1]),
            _rec(kind="implication", key="I2", title="Opening", text="Meaning.", tags=["type=opportunity", "area=Product strategy", "horizon=Mid term"], links=ids[1:2]),
            _rec(kind="recommendation", key="R1", title="Launch a sub-EUR 30k model in 2027", text="Rationale.", detail="Sequence after supplier agreement.",
                 extra="Rests on one publisher; prices may fall further.", tags=["priority=High", "horizon=Mid term", "owner=Product leadership", f"validate=Second source for {ids[0]}"],
                 links=ids[:2] + cells[:1] + ["M9.9"]),
            _rec(kind="recommendation", key="R2", title="Monitor market trends closely", text="Generic.", tags=["priority=Low", "horizon=Near term"], links=ids[:1]),
            _rec(kind="open_question", key="Q1", title="How durable is demand?", text="Unresolved.", detail="More data.", tags=["priority=High", "type=uncertainty"]),
        ]}), 900, False

    m.script["strategy"] = strategy
    pid, ids = ev_project(client)
    finish(client, start(client, pid, ids, EV_QUESTION, 0.25)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    r1, r2 = p["recommendationDetails"]
    assert r1["owner"] == "Product leadership" and r1["risks"].startswith("Rests on one publisher") and r1["implementation"].startswith("Sequence")
    assert r1["validate"].startswith("Second source") and r1["cellIds"] and "M9.9" not in r1["cellIds"]
    assert not any(c["kind"] in ("generic", "no_owner", "no_risks") for c in r1["checks"])
    assert {c["kind"] for c in r2["checks"]} >= {"generic", "no_owner", "no_risks"}  # flagged, not dropped or rewritten


def test_company_roles_are_industry_neutral():
    from app.workflow.merge import company_role

    assert company_role(_rec(tags=["type=competitor"]))[0] == "Competitor"
    assert company_role(_rec(tags=["type=automaker"]))[0] == "Competitor"  # earlier runs' wording
    assert company_role(_rec(text="Botanix Labs sells clean serums through pharmacies."))[0] == "Competitor"
    assert company_role(_rec(text="An ingredient supplier to several skincare brands."))[0] == "Supplier"
    assert company_role(_rec(tags=["type=customer"]))[0] == "Customer"


def test_plant_based_domain_produces_profiles_without_automotive_vocabulary(wf):
    client, make = wf
    m = make("pb")
    pid = client.post("/api/projects", json={"name": "PB", "scope": ["France"], "question": PB_QUESTION}).json()["id"]
    for name, (pub, region, text) in PB_DOCS.items():
        sid = client.post(f"/api/projects/{pid}/sources", files=[("files", (name, text.encode(), "text/markdown"))]).json()["accepted"][0]["id"]
        client.patch(f"/api/projects/{pid}/sources/{sid}", json={"publisher": pub, "region": region})
    ids = [f"D{i}" for i in range(1, len(PB_DOCS) + 1)]
    run = finish(client, start(client, pid, ids, PB_QUESTION, 0.25)["run"]["id"])
    p = client.get(f"/api/projects/{pid}").json()
    assert run["status"] == "completed"
    assert all(c.get("role") != "Supplier" for c in p["competitors"] if c["name"] in ("Avenly", "Grainfield"))
    assert any(c.get("profile") for c in p["competitors"])
    prof_task = next(c for c in m.calls if c["kind"] == "profiles")
    assert "Avenly" in prof_task["task"] and "automaker" not in prof_task["task"].lower()
