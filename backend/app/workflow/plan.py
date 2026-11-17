"""Deterministic planner (module 1, free): which analytical modules the research question needs, what evidence the selected
documents hold for each, and the bounded tasks, request count and maximum cost of the workflow. Nothing is sent to Anthropic.

A module is relevant when the question asks about it, when it is core to any market-intelligence question (market
performance, cross-source checks, strategy, executive synthesis), or when the documents hold substantial evidence on it.
A relevant module whose documents hold too little evidence is marked "insufficient evidence" and no request is sent for it.
The analyst can add or remove modules before approving.

Focus areas (Meridian Intelligence): when the analyst selects focus areas, they alone decide which modules run. Each focus
area maps to its modules; a module of an unselected area is "not selected" (never sent, never reported as failed). The only
other tasks are supporting ones, each disclosed in the plan with its reason: the free source check, the executive summary
that writes the report, a cross-source check of the selected findings, and (Strategy without any evidence area) one
bounded strategic evidence scan.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app import budget, retrieval
from app.insight_checks import independent_sources
from app.llm.prompt import PromptDocument, render_documents
from app.workflow import tasks as T


@dataclass(frozen=True)
class Module:
    key: str
    label: str
    core: bool = False
    asks: str = ""        # the research question asks about this module (regular expression)
    vocab: str = ""       # topic vocabulary for retrieval and evidence counting: generic business terms, any industry
    focus: str = ""       # what the module's findings cover (given to the model)
    category: str = ""    # finding category recorded for the module's findings
    focus_only: bool = False  # planned only from focus-area selections (never by the question-based planner)


MODULES: list[Module] = [
    Module("sources", "Source understanding and coverage", core=True),
    Module("market", "Market size, performance and trends", core=True,
           asks=r"market|sales|size|grow|perform|trend|evolv|demand|adoption|outlook|volume|share",
           vocab="sales sold units volume revenue revenues share market quarter quarterly annual year growth grew decline declined fell rose "
                 "record size demand shipments registrations adoption penetration segment forecast outlook trend increase decrease spending contracts deployments installations",
           focus="market size, sales or volumes, market shares, growth rates and performance over time, and the trends the documents report",
           category="Market"),
    Module("competitors", "Competitor analysis and benchmarking",
           asks=r"compet|rival|player|manufacturer|maker|brand|compan|landscape|benchmark|incumbent|leader|vendor|supplier|firm",
           vocab="competitor competitors competition competitive rival rivals brand brands manufacturer manufacturers company companies player "
                 "players leader leading entrant entrants launch lineup portfolio share gaining ranking incumbent deliveries revenue margin private label "
                 "category challenger acquired acquisition merger partnership entered entry exited lost gained won listing listings expanded rival"),
    Module("consumers", "Consumer demand and purchasing behaviour",
           asks=r"consumer|customer|buyer|shopper|demand|adopt|purchas|behavio|preference|survey|user|patient|client|homeowner|household|resident|adults|public",
           vocab="consumer consumers customer customers buyer buyers survey respondents shoppers homeowners households intent consider consideration preference "
                 "preferences prefer reluctance barrier barriers satisfaction purchase purchasing buy buying bought behaviour behavior awareness loyalty "
                 "interest likely willing intend adults people usage respondents criteria criterion",
           focus="customer or consumer demand, purchase intent, preferences, barriers and purchasing behaviour", category="Consumer"),
    Module("pricing", "Pricing and value positioning",
           asks=r"pric|cost|afford|value|margin|premium|discount|incentive",
           vocab="price prices pricing priced affordability affordable cost costs transaction discount discounts incentive incentives premium "
                 "value expensive cheaper cheapest margin lease leasing subscription msrp promotion promotions shelf euros dollars pounds average rate rates tender",
           focus="prices and price changes, affordability, discounts and incentives as they affect buyers, and the value positioning of products or companies",
           category="Pricing"),
    Module("regulation", "Regulation and external factors",
           asks=r"regulat|polic|law|legislat|government|tax|tariff|subsid|incentive|external|macro|supply|infrastructure|technolog",
           vocab="policy policies regulation regulatory rule rules standard standards law act mandate federal state government agency tax "
                 "credit credits subsidy tariff tariffs emissions compliance repeal legislation infrastructure supply chain technology "
                 "battery inflation interest rates ban banned require requirement mandatory amendment regulator authority directive labelling disclosure audit",
           focus="regulation, policy and government action, and external factors (technology, supply chain, infrastructure, macroeconomics) affecting the market",
           category="Regulation"),
    Module("product", "Product and customer experience", focus_only=True,
           asks=r"product|quality|portfolio|innovat|experience|service|feature|design|custom",
           vocab="product products quality portfolio range menu innovation innovative launch launched feature features design customization "
                 "customisation personalised personalized service experience complaints complaint review reviews rating ratings satisfaction wait "
                 "speed app digital delivery store stores staff support reliability defect returns warranty promise promised expectations offering",
           focus="product quality, product portfolio, differentiation, innovation, customisation, service quality and customer experience, and "
                 "gaps between what companies promise and what customers report",
           category="Product"),
    Module("strategyscan", "Strategic evidence scan (supports Strategy)", focus_only=True,
           vocab="strategy strategic plan plans priority priorities growth invest investment investments expansion opportunity opportunities "
                 "threat threats strength strengths weakness weaknesses initiative initiatives transformation turnaround margin performance "
                 "outlook guidance target targets reinvention restructuring partnership partnerships",
           focus="strategic position as the documents report it: performance drivers, strengths, weaknesses, opportunities, threats, "
                 "investments and business choices",
           category="Strategy"),
    Module("crosssource", "Cross-source agreements, contradictions and evidence gaps", core=True),
    Module("strategy", "Strategic implications, opportunities, threats and recommendations", core=True),
    Module("executive", "Executive intelligence synthesis", core=True),
]
BY_KEY = {m.key: m for m in MODULES}

# Broader wording for focused analyses (the seven focus areas). Analyses without a focus selection keep the original
# wording, so their planning and passage selection are unchanged.
FOCUS_OVERRIDES: dict[str, dict] = {
    "consumers": dict(
        vocab=BY_KEY["consumers"].vocab + " segment segments motivation motivations expectations dissatisfaction habits visits frequency",
        focus="consumer preferences, purchase motivations, satisfaction and dissatisfaction, customer segments, behaviours, purchase intent, "
              "barriers and changing expectations"),
    "pricing": dict(
        asks=BY_KEY["pricing"].asks + "|position|loyal",
        vocab=BY_KEY["pricing"].vocab + " loyalty rewards sensitivity positioning perceived",
        focus="pricing strategy, prices and price changes, relative prices, perceived value, premium versus value positioning, promotions and "
              "discounts, loyalty programmes, price sensitivity and price-related competitive differentiation"),
    "regulation": dict(
        label="Risks, regulation and external factors",
        asks=BY_KEY["regulation"].asks + "|risk|threat|uncertain",
        vocab=BY_KEY["regulation"].vocab + " risk risks threat threats uncertainty uncertain volatility exposure litigation lawsuit headwind "
              "headwinds disruption shortage downturn debt liquidity impairment cyber",
        focus="risks: regulatory, financial, operational, strategic and market risks, uncertainties and threats, and external factors (policy, "
              "technology, supply chain, infrastructure, macroeconomics) affecting the market",
        category="Risk"),
    # Strategy without an evidence area: the scan looks for strategic evidence in the broad business vocabulary of every
    # area (performance, customers, prices, competition, risks), within one task's passage budget.
    "strategyscan": dict(vocab=" ".join(BY_KEY[k].vocab for k in ("strategyscan", "market", "competitors", "consumers", "pricing", "regulation"))),
}


def module_for(key: str, focused: bool) -> Module:
    """The module as planned: with the focus-area wording when the analysis has a focus selection."""
    m = BY_KEY[key]
    return replace(m, **FOCUS_OVERRIDES[key]) if focused and key in FOCUS_OVERRIDES else m
TOPIC_MODULES = ("market", "consumers", "pricing", "regulation", "product", "strategyscan")
EVIDENCE_MODULES = (*TOPIC_MODULES, "competitors")


@dataclass(frozen=True)
class FocusArea:
    key: str
    label: str
    purpose: str
    modules: tuple[str, ...]


# The seven focus areas the analyst chooses from. Generic: nothing here is specific to one company or industry.
FOCUS_AREAS: list[FocusArea] = [
    FocusArea("competitors", "Competitors", "Competitive positioning, company comparison, strengths, weaknesses, innovation, differentiation "
              "and strategic moves.", ("competitors",)),
    FocusArea("trends", "Market trends", "Market size, growth, demand patterns, emerging developments, structural trends and industry evolution.",
              ("market",)),
    FocusArea("risks", "Risks", "Regulatory, financial, operational, strategic and market risks; uncertainties, conflicting evidence and threats.",
              ("regulation", "crosssource")),
    FocusArea("strategy", "Strategy", "Strategic opportunities, implications, business choices and actionable, evidence-based recommendations.",
              ("strategy",)),
    FocusArea("consumer", "Consumer perspective", "Consumer preferences, purchase motivations, satisfaction, dissatisfaction, customer segments, "
              "behaviours and changing expectations.", ("consumers",)),
    FocusArea("product", "Product & customer experience", "Product quality, portfolio, differentiation, innovation, customisation, service "
              "quality, customer experience and gaps between company promises and customer feedback.", ("product",)),
    FocusArea("pricing", "Pricing & positioning", "Pricing strategy, relative prices, perceived value, premium versus value positioning, "
              "promotion, loyalty, price sensitivity and price-related competitive differentiation.", ("pricing",)),
]
FOCUS_BY_KEY = {f.key: f for f in FOCUS_AREAS}
FOCUS_KEYS = tuple(f.key for f in FOCUS_AREAS)


def focus_modules(focus: list[str]) -> tuple[list[str], dict[str, str]]:
    """(modules to run, {supporting module: why it runs although no selected area names it}) for a focus selection."""
    selected = [m for f in FOCUS_AREAS if f.key in focus for m in f.modules]
    evidence = [m for m in selected if m in EVIDENCE_MODULES]
    support: dict[str, str] = {}
    if "strategy" in selected and not evidence:
        support["strategyscan"] = ("Strategy needs evidence to build on and no evidence area is selected, so one bounded scan of the documents "
                                   "for strategic evidence (performance drivers, strengths, weaknesses, opportunities, threats) runs first.")
        evidence = ["strategyscan"]
    if "crosssource" not in selected and any(m in TOPIC_MODULES for m in evidence):
        support["crosssource"] = "Checks agreement, contradictions and gaps between the sources behind the selected findings."
    support["executive"] = "Writes the executive summary of the selected areas: the report needs it."
    mods = list(dict.fromkeys(selected + list(support)))
    return mods, {k: v for k, v in support.items() if k not in selected}


def focus_scope(focus: list[str] | None) -> dict | None:
    """The scope recorded with a run and shown in its report: selected areas and the areas this analysis does not assess."""
    if focus is None:
        return None
    return {"selected": [{"key": f.key, "label": f.label, "purpose": f.purpose} for f in FOCUS_AREAS if f.key in focus],
            "notSelected": [{"key": f.key, "label": f.label} for f in FOCUS_AREAS if f.key not in focus]}

MIN_PASSAGES = 3          # fewer relevant passages than this: insufficient evidence, no request is sent
SUBSTANTIAL_PASSAGES = 8  # this many, from two or more documents, makes an unasked module relevant
SECOND_BATCH_SHARE = 1.3  # a topic whose relevant passages exceed its budget by this factor gets a second batch


_WORDS: dict[str, frozenset] = {}


def _hits(vocab: set[str], text: str) -> int:
    """Distinct vocabulary terms a passage uses; a term of five letters or more also matches its longer forms
    (consider: considering, considered), so the count does not depend on one industry's wording."""
    words = _WORDS.get(text)
    if words is None:
        words = frozenset(retrieval.terms(text))
        if len(_WORDS) > 50_000:
            _WORDS.clear()
        _WORDS[text] = words
    prefixes = {w[:5] for w in words}
    return sum(1 for v in vocab if v in words or (len(v) >= 5 and v[:5] in prefixes and any(w.startswith(v) for w in words)))


def relevant_passages(docs: list[PromptDocument], vocab: str) -> list[tuple[str, str]]:
    """(document, passage) pairs that use at least two distinct terms of the module's vocabulary."""
    v = set(retrieval.terms(vocab))
    return [(d.id, p.id) for d in docs for p in d.passages if _hits(v, p.text) >= 2]


def _coverage(docs: list[PromptDocument], vocab: str, groups: dict[str, str | None]) -> dict:
    hits = relevant_passages(docs, vocab)
    ids = sorted({d for d, _ in hits}, key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)
    ind = independent_sources(ids, groups)
    hit_set = set(hits)
    tokens = sum(retrieval.passage_cost(p) for d in docs for p in d.passages if (d.id, p.id) in hit_set)
    return {"passages": len(hits), "documents": len(ids), "independentSources": ind["independent"], "documentIds": ids,
            "sourceGroups": ind["groups"], "tokens": tokens}


def _task_estimate(model: str, kind: T.Kind, documents_xml: str, task: str) -> dict:
    prompt = budget.estimate_prompt_tokens(kind.system, documents_xml, task, kind.schema) + kind.context_tokens
    if not documents_xml:
        prompt += kind.passage_tokens
    c = budget.max_cost_usd(model, prompt, kind.max_tokens)
    return {"estPromptTokens": prompt, "maxOutputTokens": kind.max_tokens, "estMaxCostUsd": c["maxCostUsd"], "longContext": c["longContext"]}


def select_topic(docs: list[PromptDocument], question: str, module: Module, geography: list[str], exclude: set[str] | None = None,
                 budget_tokens: int | None = None, groups: dict[str, str | None] | None = None, report: list | None = None) -> list[PromptDocument]:
    pool = [PromptDocument(id=d.id, title=d.title, filename=d.filename, type=d.type, date=d.date, publisher=d.publisher,
                           passages=[p for p in d.passages if p.id not in (exclude or set())], scope=d.scope) for d in docs]
    pool = [d for d in pool if d.passages]
    if not pool:
        return []
    sel, rep = retrieval.select_facets(pool, question, budget_tokens or T.KINDS["topic"].passage_tokens, {module.key: 1.0}, geography,
                                       facets={module.key: module.vocab}, company_terms="", groups=groups)
    if report is not None:
        report.append(rep)
    return sel


def plan(docs: list[PromptDocument], question: str, geography: list[str], groups: dict[str, str | None], model: str,
         chosen: list[str] | None = None, focus: list[str] | None = None) -> dict:
    """The workflow plan. `chosen`: module keys the analyst selected (None = the planner's own choice). `focus`: the focus
    areas the analyst selected; when given, they alone decide the modules (see the module docstring)."""
    q = question.lower()
    modules: list[dict] = []
    task_list: list[dict] = []
    all_ind = independent_sources([d.id for d in docs], groups)
    support: dict[str, str] = {}
    if focus is not None:
        chosen, support = focus_modules(focus)
    owner = {m: f.label for f in FOCUS_AREAS for m in f.modules}
    for m in (module_for(x.key, focus is not None) for x in MODULES):
        reasons: list[str] = []
        cov = None
        if m.focus_only and (focus is None or m.key not in chosen):
            if focus is not None and m.key == "product":
                modules.append({"key": m.key, "label": m.label, "paid": True, "status": "not_selected", "reasons": ["Not selected: this analysis does not assess it."],
                                "coverage": None, "tasks": []})
            continue
        if focus is not None and m.key != "sources":
            if m.key not in chosen:
                modules.append({"key": m.key, "label": m.label, "paid": True, "status": "not_selected",
                                "reasons": ["Not selected: this analysis does not assess it."], "coverage": None, "tasks": []})
                continue
            cov = _coverage(docs, m.vocab, groups) if m.key in EVIDENCE_MODULES else None
            if m.key in support:
                reasons.append("Supporting task: " + support[m.key])
            else:
                reasons.append(f"Selected focus area: {owner.get(m.key, m.label)}.")
            status = "planned"
            if cov is not None and cov["passages"] == 0:
                status = "insufficient"
                reasons.append("No passage of the selected documents addresses it: no request is sent.")
            elif cov is not None and cov["passages"] < MIN_PASSAGES:
                reasons.append(f"Only {cov['passages']} relevant passage(s) in the selected documents: the result may be thin.")
            modules.append({"key": m.key, "label": m.label, "paid": True, "status": status, "reasons": reasons, "coverage": cov, "tasks": [],
                            "supporting": m.key in support, "focusArea": None if m.key in support else owner.get(m.key)})
            continue
        if m.key == "sources":
            modules.append({"key": m.key, "label": m.label, "paid": False, "status": "planned",
                            "reasons": ["Always run: geography, publisher independence and topic coverage are checked locally at no cost."],
                            "coverage": {"documents": len(docs), "independentSources": all_ind["independent"], "sourceGroups": all_ind["groups"]},
                            "tasks": []})
            continue
        if m.key in EVIDENCE_MODULES:
            cov = _coverage(docs, m.vocab, groups)
            hit = re.search(m.asks, q) if m.asks else None
            if hit:
                reasons.append(f"The research question asks about it (“{hit.group(0)}…”).")
            if m.core:
                reasons.append("Core to any market-intelligence question.")
            if cov["passages"] >= SUBSTANTIAL_PASSAGES and cov["documents"] >= 2:
                reasons.append(f"The documents hold substantial evidence on it ({cov['passages']} passages in {cov['documents']} documents).")
            relevant = bool(hit or m.core or (cov["passages"] >= SUBSTANTIAL_PASSAGES and cov["documents"] >= 2))
            status = "planned" if relevant else "not_applicable"
            if relevant and cov["passages"] < MIN_PASSAGES:
                status = "insufficient"
                reasons.append(f"Only {cov['passages']} relevant passage(s) in the selected documents (minimum {MIN_PASSAGES}): no request is sent.")
            if not relevant:
                reasons.append("Not asked about, and the documents hold little evidence on it.")
        else:
            status, relevant = "planned", True
            reasons.append({"crosssource": "Checks agreement, contradictions and gaps between sources for every finding.",
                            "strategy": "Turns verified findings into opportunities, threats and prioritised recommendations.",
                            "executive": "Summarises the verified results and discloses which areas are incomplete."}[m.key])
        if chosen is not None:
            if m.key in chosen and status in ("not_applicable", "insufficient"):
                reasons.append("Included by the analyst" + (" despite limited evidence." if status == "insufficient" else "."))
                status = "planned"
            elif m.key not in chosen and status == "planned":
                status, reasons = "excluded", reasons + ["Excluded by the analyst."]
        modules.append({"key": m.key, "label": m.label, "paid": True, "status": status, "reasons": reasons, "coverage": cov, "tasks": []})

    planned = {x["key"] for x in modules if x["status"] == "planned"}
    evidence_planned = [k for k in EVIDENCE_MODULES if k in planned]
    for x in modules:  # synthesis modules need at least one evidence module
        if x["key"] in ("crosssource", "strategy", "executive") and x["status"] == "planned" and not evidence_planned:
            if focus is not None:
                x["status"] = "insufficient"
                x["reasons"].append("None of the selected areas has evidence in the selected documents, so there is nothing to synthesise.")
                continue
            x["status"] = "insufficient"
            x["reasons"].append("No evidence module is planned, so there is nothing to synthesise.")
    planned = {x["key"] for x in modules if x["status"] == "planned"}

    seq = 0
    unused: dict[str, dict] = {}  # documents with relevant passages that no task received (they did not fit the limits)

    def add(key: str, module: str, kind: str, label: str, params: dict, documents: list[PromptDocument] | None, task_text: str, dynamic: str = ""):
        nonlocal seq
        seq += 1
        k = T.KINDS[kind]
        xml = render_documents(documents) if documents else ""
        est = _task_estimate(model, k, xml, task_text)
        if documents:
            params = {**params, "passageIds": sorted(p.id for d in documents for p in d.passages), "documentIds": [d.id for d in documents]}
        task_list.append({"key": key, "module": module, "kind": kind, "label": label, "seq": seq, "params": params, "dynamic": dynamic, **est})
        next(x for x in modules if x["key"] == module)["tasks"].append(key)

    for mk in TOPIC_MODULES:
        if mk not in planned:
            continue
        m = module_for(mk, focus is not None)
        cov = next(x for x in modules if x["key"] == mk)["coverage"]
        batches = 2 if mk == "market" and cov["tokens"] > SECOND_BATCH_SHARE * T.KINDS["topic"].passage_tokens else 1
        used: set[str] = set()
        reps: list[dict] = []
        for b in range(1, batches + 1):
            sel = select_topic(docs, question, m, geography, used, groups=groups, report=reps)
            used |= {p.id for d in sel for p in d.passages}
            params = {"focus": m.focus, "category": m.category, "batch": [b, batches], "trends": mk == "market"}
            text = T.topic_task(question, m.focus, m.category, T.KINDS["topic"].max_records, mk == "market", (b, batches), [d.id for d in sel])
            add(f"{mk}.{b}" if batches > 1 else mk, mk, "topic", m.label + (f" (batch {b} of {batches})" if batches > 1 else ""), params, sel, text)
        for r in reps:
            for x in r.get("unrepresented") or []:
                unused.setdefault(x["sourceId"], {**x, "module": m.label})

    if "competitors" in planned:
        m = BY_KEY["competitors"]
        sel, rep = retrieval.select_facets(docs, question, T.KINDS["roster"].passage_tokens, {"competitors": 1.0}, geography,
                                           facets={"competitors": m.vocab}, company_terms="", groups=groups)
        for x in rep.get("unrepresented") or []:
            unused.setdefault(x["sourceId"], {**x, "module": m.label})
        add("competitors.roster", "competitors", "roster", "Identify companies and comparison metrics", {}, sel,
            T.roster_task(question, [d.id for d in sel]))
        for b in range(1, T.MAX_FACT_BATCHES + 1):
            add(f"competitors.facts.{b}", "competitors", "facts", f"Benchmark facts, companies batch {b}", {"batch": b}, None,
                T.facts_task(question, ["Company A", "Company B", "Company C"], ["Metric | unit | higher"] * 6, []),
                dynamic=f"Sent only if at least {(b - 1) * T.COMPANIES_PER_FACT_BATCH + 1} companies are identified; its passages are selected for those companies.")
        add("competitors.profiles", "competitors", "profiles", "Competitor profiles: products, pricing, strategy, strengths and weaknesses", {}, None,
            T.profiles_task(question, ["Company A", "Company B", "Company C", "Company D", "Company E", "Company F"], []),
            dynamic="Sent once companies are identified; its passages are selected for those companies.")
        add("competitors.insights", "competitors", "insights", "Landscape insights from the verified benchmark", {}, None,
            T.context_task(question, ""), dynamic="Sent only if at least one like-for-like comparison is verified.")
    if "crosssource" in planned:
        add("crosssource", "crosssource", "cross", "Agreements, contradictions and gaps across sources", {}, None, T.context_task(question, ""),
            dynamic="Receives the verified findings and the passages they cite.")
    if "strategy" in planned:
        add("strategy", "strategy", "strategy", "Implications, opportunities, threats and recommendations", {}, None, T.context_task(question, ""),
            dynamic="Needs at least 3 verified findings from at least 2 modules.")
    if "executive" in planned:
        add("executive", "executive", "executive", "Executive synthesis", {}, None, T.context_task(question, ""),
            dynamic="Needs at least one verified finding.")

    max_cost = round(sum(t["estMaxCostUsd"] for t in task_list), 6)
    sent_docs = {x for t in task_list for x in (t["params"].get("documentIds") or [])}
    unused_relevant = [v for k, v in unused.items() if k not in sent_docs]
    scope = focus_scope(focus)
    deliverables = None
    if focus is not None:
        deliverables = [f"{f['label']}: findings with verified citations" + (" and a like-for-like benchmark with company profiles" if f["key"] == "competitors"
                        else " and recommendations with priorities, owners and open questions" if f["key"] == "strategy"
                        else " and conflicting evidence between sources" if f["key"] == "risks" else "") for f in scope["selected"]]
        deliverables.append("Executive summary and Intelligence Brief (PDF) covering the selected areas only")
    return {"version": T.WORKFLOW_VERSION, "question": question, "geography": geography, "modules": modules, "tasks": task_list,
            "focus": scope, "deliverables": deliverables,
            "repairMaxCostUsd": round(max_cost + sum(t["estMaxCostUsd"] for t in task_list), 6),
            "requests": len(task_list), "maxCostUsd": max_cost, "longContext": any(t["longContext"] for t in task_list),
            "documents": len(docs), "independentSources": all_ind["independent"], "unusedRelevant": unused_relevant}
