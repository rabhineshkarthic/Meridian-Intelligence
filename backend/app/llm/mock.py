"""Offline mock provider for development and automated tests.

It calls no AI model. It picks sentences from the uploaded documents with simple
keyword heuristics and wraps them in the AnalysisOutput structure, so the full
pipeline (citation validation, storage, canvas, review, brief) can be exercised
without an API key. Results are labelled "Mock analysis" everywhere in the UI.
Enabled only when MERIDIAN_ALLOW_MOCK=true.
"""
from __future__ import annotations

import re
from collections import Counter

from app.llm.prompt import PromptDocument
from app.llm.schema import (
    AnalysisOutput,
    Citation,
    ClaimOut,
    ComparisonCellOut,
    CompetitorOut,
    ConnectionOut,
    ContradictionOut,
    FindingOut,
    ImplicationOut,
    OpenQuestionOut,
    TrendOut,
)

STOP = set(
    """a an and are as at be been but by can could did do does for from had has have how in into is it its may might more most
    not of on or our over such than that the their them then there these they this those to under was were what when where which
    while who will with would also about after against all any because before between both each few further other same some very
    should only own so too just new per year years market markets company companies""".split()
)
CAP_STOP = set(
    """The This That These Those There Their It Its In On At By For From And But Or If As With Our We They He She A An Of To
    January February March April May June July August September October November December Monday Tuesday Wednesday Thursday Friday
    Q1 Q2 Q3 Q4 However Meanwhile According Although Overall Table Figure Source Note Europe European EU Nordic Sweden Swedish
    Norway Finland Denmark Germany German Poland France UK US China Market Review Survey Results Synthetic""".split()
)
CATEGORY_HINTS = [
    ("Pricing", ("price", "pricing", "cost", "discount", "margin")),
    ("Regulation", ("regulat", "directive", "policy", "subsid", "tariff", "law", "compliance")),
    ("Supply chain", ("supply", "supplier", "sourcing", "raw material", "lithium", "logistic")),
    ("Technology", ("technolog", "battery", "software", "patent", "platform", "chemistry", "r&d")),
    ("Consumer", ("consumer", "customer", "buyer", "demand", "survey", "household")),
    ("Business model", ("subscription", "partnership", "business model", "revenue model", "licens")),
]
UP = ("increase", "increased", "growth", "grow", "grew", "rising", "rose", "expand", "accelerat", "surge", "higher")
DOWN = ("decline", "declined", "decrease", "fell", "falling", "drop", "slow", "lower", "contract")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z\-]{3,}", text.lower()) if w not in STOP}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if 50 <= len(s.strip()) <= 320]


def _short(text: str, n: int) -> str:
    words = text.split()
    return " ".join(words[:n]).rstrip(",;:") + ("…" if len(words) > n else "")


def _quote(sentence: str) -> str:
    words = sentence.split()
    return " ".join(words[:40])


def _category(text: str) -> str:
    t = text.lower()
    for cat, hints in CATEGORY_HINTS:
        if any(h in t for h in hints):
            return cat
    return "Market"


def generate(docs: list[PromptDocument], question: str) -> AnalysisOutput:
    qwords = _words(question)
    cands: list[tuple[float, str, str, str]] = []  # score, doc_id, passage_id, sentence
    for d in docs:
        for p in d.passages:
            for s in _sentences(p.text):
                w = _words(s)
                score = 3 * len(w & qwords) + (2 if re.search(r"\d", s) else 0) + (1 if "%" in s else 0)
                cands.append((score, d.id, p.id, s))
    cands.sort(key=lambda c: (-c[0], c[2]))

    # Round-robin the best sentences across documents.
    per_doc: dict[str, list[tuple[float, str, str, str]]] = {}
    for c in cands:
        per_doc.setdefault(c[1], []).append(c)
    picked: list[tuple[float, str, str, str]] = []
    while len(picked) < 6 and any(per_doc.values()):
        for did in list(per_doc):
            if per_doc[did] and len(picked) < 6:
                picked.append(per_doc[did].pop(0))

    # Candidate company names: capitalised tokens recurring across passages.
    caps: Counter[str] = Counter()
    mentions: dict[str, tuple[str, str]] = {}
    for d in docs:
        for p in d.passages:
            for s in _sentences(p.text):
                for m in re.finditer(r"(?<![.!?]\s)\b([A-Z][a-zA-Z]{2,}(?:\s[A-Z][a-zA-Z]{2,})?)\b", s):
                    name = m.group(1)
                    if name.split()[0] in CAP_STOP or m.start() == 0:
                        continue
                    caps[name] += 1
                    mentions.setdefault(name, (p.id, s))
    companies = [n for n, c in caps.most_common(12) if c >= 2][:5]

    findings: list[FindingOut] = []
    for i, (_, did, pid, s) in enumerate(picked, start=1):
        cites = [Citation(passage_id=pid, quote=_quote(s), relation="supports")]
        sw = _words(s)
        for _, did2, pid2, s2 in cands:
            if did2 != did and len(sw & _words(s2)) >= 3:
                cites.append(Citation(passage_id=pid2, quote=_quote(s2), relation="context"))
                break
        findings.append(
            FindingOut(
                key=f"F{i}",
                title=_short(s, 9),
                statement=s,
                category=_category(s),  # type: ignore[arg-type]
                impact="Medium",
                companies=[c for c in companies if c in s],
                interpretation="Mock analysis: sentence selected by keyword overlap with the research question. No AI interpretation was generated.",
                citations=cites,
            )
        )

    trends: list[TrendOut] = []
    for f in findings:
        t = f.statement.lower()
        if any(k in t for k in UP + DOWN) and len(trends) < 3:
            trends.append(
                TrendOut(
                    title=_short(f.statement, 7),
                    description=f.statement,
                    direction="Fading" if any(k in t for k in DOWN) and not any(k in t for k in UP) else "Accelerating",
                    horizon="Not stated",
                    finding_keys=[f.key],
                    citations=[f.citations[0]],
                )
            )

    connections: list[ConnectionOut] = []
    contradictions: list[ContradictionOut] = []
    doc_of = {p.id: d.id for d in docs for p in d.passages}
    for a in range(len(findings)):
        for b in range(a + 1, len(findings)):
            fa, fb = findings[a], findings[b]
            ca, cb = fa.citations[0], fb.citations[0]
            if doc_of[ca.passage_id] == doc_of[cb.passage_id]:
                continue
            shared = _words(fa.statement) & _words(fb.statement)
            if len(shared) >= 2 and len(connections) < 4:
                connections.append(
                    ConnectionOut(
                        title=f"Shared topic: {', '.join(sorted(shared)[:2])}",
                        kind="complements",
                        description="Mock analysis: both passages use the same key terms. The relationship has not been assessed.",
                        strength="Low",
                        side_a=ca,
                        side_b=cb,
                    )
                )
            ta, tb = fa.statement.lower(), fb.statement.lower()
            opposed = (any(k in ta for k in UP) and any(k in tb for k in DOWN)) or (any(k in ta for k in DOWN) and any(k in tb for k in UP))
            if opposed and len(shared) >= 2 and not contradictions:
                contradictions.append(
                    ContradictionOut(
                        title=f"Opposing direction on {sorted(shared)[0]}",
                        claim_a=ClaimOut(summary=fa.statement, citation=ca),
                        claim_b=ClaimOut(summary=fb.statement, citation=cb),
                        scope_check="Mock analysis: dates, regions and definitions were not compared.",
                        comparability="comparable",
                        severity="Low",
                        assessment="Mock analysis: the passages describe opposite movements using shared terms. Check whether they refer to the same period and scope.",
                    )
                )

    competitors: list[CompetitorOut] = []
    cells: list[ComparisonCellOut] = []
    for name in companies:
        pid, s = mentions[name]
        cite = Citation(passage_id=pid, quote=_quote(s), relation="context")
        competitors.append(CompetitorOut(name=name, segment="Not stated", hq="Not stated", summary=s, citations=[cite]))
        cells.append(
            ComparisonCellOut(
                competitor=name, dimension="Coverage in sources", position="parity",
                label="Mentioned in sources", signal="Mock analysis: placement not assessed.", citations=[cite],
            )
        )

    keys = [f.key for f in findings]
    return AnalysisOutput(
        takeaway=f"Mock analysis of {len(docs)} documents. No AI model was called.",
        executive_summary=(
            f"This is a mock analysis produced without an AI model, for testing the Meridian Intelligence pipeline. It selected {len(findings)} "
            f"sentences from {len(docs)} uploaded documents that overlap with the research question “{question.strip()}”. "
            "Citations are real quotations from the documents, but relevance, relationships and positions were not assessed."
        ),
        findings=findings,
        trends=trends,
        connections=connections,
        contradictions=contradictions,
        competitors=competitors,
        comparison_dimensions=["Coverage in sources"] if competitors else [],
        comparison=cells if len(competitors) >= 2 else [],
        landscape_insights=["Mock analysis: companies are listed because they recur in the documents, not because they were compared."] if competitors else [],
        implications=[
            ImplicationOut(
                title="Review the selected passages with a configured AI model",
                description="Mock analysis cannot judge strategic meaning. Run the analysis with Claude to generate implications.",
                label="Process",
                horizon="Near term",
                finding_keys=keys[:2],
            ),
            ImplicationOut(
                title="Confirm which findings rest on a single source",
                description="Several selected sentences come from one document only.",
                label="Risk",
                horizon="Near term",
                finding_keys=keys[2:4],
            ),
        ],
        open_questions=[
            OpenQuestionOut(
                question="Which statements are corroborated by an independent source?",
                why="Mock mode does not assess corroboration.",
                suggested_sources="Additional independent reports",
                priority="Medium",
            ),
            OpenQuestionOut(
                question="Are the documents' dates and scopes comparable?",
                why="Mock mode does not compare dates or geographies.",
                suggested_sources="Document metadata review",
                priority="Low",
            ),
        ],
        recommendations=["Configure ANTHROPIC_API_KEY and re-run this analysis with Claude."],
    )
