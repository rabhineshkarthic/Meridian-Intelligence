"""Wire format: what the model returns, and its conversion to AnalysisOutput.

Claude Haiku 5.5 rejected two richer structured-output schemas with "The compiled grammar is too large"
(first: 19 object shapes / 88 properties once $refs are expanded, with enums; second: no enums, still 19/88).
This format is flat: a root object with six fields and one list of uniform records. Each record has a
`kind` and the same nine string or string-list fields; what each field means depends on the kind (see
RECORD_GUIDE, which is also given to the model in the system prompt). Citations are single strings,
"PASSAGE_ID | relation | verbatim quotation". Expanded, the schema has 2 object shapes and 15 properties.

Python then rebuilds the rich AnalysisOutput (findings, trends, connections, contradictions, competitors,
comparison cells, implications, open questions), so citation verification and every frontend view work
unchanged. Nothing is invented during conversion: missing attributes take neutral defaults ("Not stated",
"Medium"), unknown kinds are reported and dropped, and a citation that cannot be read is passed on as-is so
that verification rejects it.
"""
from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field

from app.llm.schema import (
    AnalysisOutput, Citation, ClaimOut, comparability_of, ComparisonCellOut, CompetitorOut, ConnectionOut, ContradictionOut, FindingOut,
    ImplicationOut, OpenQuestionOut, TrendOut,
)

KINDS = ("finding", "trend", "connection", "contradiction", "competitor", "comparison", "implication", "open_question")

RECORD_GUIDE = """Each record has: kind, key, title, text, detail, extra, tags, links, cites. Use "" or [] for fields a kind does not use.
tags are "name=value" strings. cites are "PASSAGE_ID | relation | verbatim quotation" (relation: supports, context or contradicts; 8–30 words copied character-for-character from that passage).

- finding (4–8): key F1, F2…; title = headline under 12 words; text = what the documents state (facts, with dates and places); detail = why it matters for the question (AI interpretation); tags: category=Market|Pricing|Technology|Regulation|Supply chain|Consumer|Business model, impact=High|Medium|Low; links = companies named; cites = supporting quotations from as many independent documents as apply.
- trend (0–5): key T1…; title; text = the pattern the documents report (no invented time series); tags: direction=Accelerating|Emerging|Stabilising|Fading, horizon=<time frame as stated, or Not stated>; links = finding keys; cites.
- connection (0–6): key K1…; title; text = how the two documents relate; tags: type=corroborates|complements|challenges, strength=High|Medium|Low; cites = exactly two, from two different documents.
- contradiction (0–5): key X1…; title; text = claim A (with its date, place, scope); detail = claim B from a different document; extra = scope check: the date, geography, metric definition and context of each claim and whether they are comparable; tags: comparable=yes|no|unclear (yes = same thing, same period and scope; no = the documents establish a different period, geography, segment or definition; unclear = comparability cannot be established, e.g. a claim is undated), severity=High|Medium|Low, assessment=<why it may conflict and what would resolve it>; cites = exactly two: first for claim A, second for claim B.
- competitor (0–6): key = company name; title = company name; text = documented facts (1–2 sentences); tags: segment=<positioning or Not stated>, hq=<headquarters or Not stated>; cites.
- comparison (only cells with direct evidence): key = dimension (exactly one of the root dimensions); title = competitor name (exactly as in a competitor record); text = one sentence explaining the position; tags: position=advantage|parity|gap, label=<2–5 words>; cites.
- implication (2–5): key I1…; title; text = what it could mean for strategy (AI interpretation); tags: area=<business area, e.g. Product strategy, Pricing, Partnerships, Market entry, Risk>, horizon=Near term|Mid term|Long term; links = finding keys it derives from.
- open_question (2–5): key Q1…; title = the question; text = what gap in the documents leaves it unresolved; detail = suggested sources; tags: priority=High|Medium|Low."""


class Record(BaseModel):
    kind: str = Field(description="finding, trend, connection, contradiction, competitor, comparison, implication or open_question.")
    key: str = Field(description="Identifier as described for the kind.")
    title: str
    text: str
    detail: str = Field(description='Used by finding, contradiction and open_question; otherwise "".')
    extra: str = Field(description='Contradiction scope check; otherwise "".')
    tags: list[str] = Field(description='"name=value" attributes for the kind.')
    links: list[str] = Field(description="Companies (finding) or finding keys (trend, implication).")
    cites: list[str] = Field(description='"PASSAGE_ID | relation | verbatim quotation".')


class WireOutput(BaseModel):
    takeaway: str = Field(description="One sentence answering the research question, under 30 words.")
    executive_summary: str = Field(description="One paragraph, 100–160 words, answering the question from the evidence. Used in the Executive Brief.")
    recommendations: list[str] = Field(description="2–5 next steps for the analyst or client.")
    landscape_insights: list[str] = Field(description="0–3 one-sentence comparative insights.")
    dimensions: list[str] = Field(description="2–6 competitor comparison dimensions, or empty if fewer than two companies.")
    records: list[Record] = Field(description="All findings, trends, connections, contradictions, competitors, comparison cells, implications and open questions.")


# ── Citations ─────────────────────────────────────────────────────────────────

_CITE_RE = re.compile(r"^\s*\[?\s*(D\d+-\d+)\s*\]?\s*[|:]\s*(?:(supports|context|contradicts)\s*[|:]\s*)?(.*)$", re.IGNORECASE | re.DOTALL)


def parse_citation(item: str, default_relation: str) -> Citation:
    """'D2-14 | supports | quote' (relation optional). An unreadable item keeps its raw text as the passage ID,
    so verification rejects and reports it instead of guessing."""
    m = _CITE_RE.match(item or "")
    if not m:
        return Citation(passage_id=(item or "")[:40], quote=item or "", relation=default_relation)
    quote = m.group(3).strip().strip("\"“”‘’'").strip()
    return Citation(passage_id=m.group(1).upper(), quote=quote, relation=(m.group(2) or default_relation).lower())


def _tags(items: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for t in items:
        if "=" in t:
            k, v = t.split("=", 1)
        elif ":" in t:
            k, v = t.split(":", 1)
        else:
            continue
        out.setdefault(k.strip().lower().replace(" ", "_"), v.strip())
    return out


# ── Conversion ────────────────────────────────────────────────────────────────


def to_analysis(w: WireOutput) -> tuple[AnalysisOutput, list[dict]]:
    """Returns the rich analysis and a list of records that could not be used (reported, never silently lost)."""
    by_kind: dict[str, list[Record]] = {k: [] for k in KINDS}
    skipped: list[dict] = []
    for r in w.records:
        k = r.kind.strip().lower().replace(" ", "_").replace("-", "_")
        k = {"question": "open_question", "openquestion": "open_question", "cell": "comparison"}.get(k, k)
        if k in by_kind:
            by_kind[k].append(r)
        else:
            skipped.append({"kind": r.kind or "(none)", "title": r.title, "reason": "unknown record kind"})

    findings = []
    for i, r in enumerate(by_kind["finding"], start=1):
        t = _tags(r.tags)
        findings.append(FindingOut(
            key=r.key.strip() or f"F{i}", title=r.title, statement=r.text, category=t.get("category", "Market"),
            impact=t.get("impact", "Medium"), companies=[c for c in r.links if c.strip()], interpretation=r.detail, scope=t.get("scope", ""),
            # A finding citation without an explicit relation counts as context, never as support.
            citations=[parse_citation(c, "context") for c in r.cites]))

    trends = [TrendOut(title=r.title, description=r.text, direction=_tags(r.tags).get("direction", "Emerging"),
                       horizon=_tags(r.tags).get("horizon", "Not stated"), finding_keys=[x.strip() for x in r.links],
                       citations=[parse_citation(c, "supports") for c in r.cites]) for r in by_kind["trend"]]

    def pair(r: Record) -> tuple[Citation, Citation]:
        cs = [parse_citation(c, "supports") for c in r.cites] + [Citation(passage_id="", quote="", relation="supports")] * 2
        return cs[0], cs[1]

    connections = []
    for r in by_kind["connection"]:
        t, (a, b) = _tags(r.tags), pair(r)
        connections.append(ConnectionOut(title=r.title, kind=t.get("type", t.get("kind", "complements")), description=r.text,
                                         strength=t.get("strength", "Medium"), side_a=a, side_b=b))

    contradictions = []
    for r in by_kind["contradiction"]:
        t, (a, b) = _tags(r.tags), pair(r)
        contradictions.append(ContradictionOut(
            title=r.title, claim_a=ClaimOut(summary=r.text, citation=a), claim_b=ClaimOut(summary=r.detail, citation=b),
            scope_check=r.extra or t.get("scope_check", ""),
            # Missing comparability is "unclear": shown for analyst review, never silently excluded.
            comparability=comparability_of(t.get("comparable", t.get("comparability", "unclear")), r.extra), severity=t.get("severity", "Medium"), assessment=t.get("assessment", "")))

    competitors = []
    for r in by_kind["competitor"]:
        t = _tags(r.tags)
        competitors.append(CompetitorOut(name=(r.title or r.key).strip(), segment=t.get("segment", "Not stated"), hq=t.get("hq", "Not stated"),
                                         summary=r.text, citations=[parse_citation(c, "supports") for c in r.cites]))

    comparison = []
    for r in by_kind["comparison"]:
        t = _tags(r.tags)
        comparison.append(ComparisonCellOut(competitor=r.title.strip(), dimension=r.key.strip(), position=t.get("position", ""),
                                            label=t.get("label", ""), signal=r.text, citations=[parse_citation(c, "supports") for c in r.cites]))

    implications = [ImplicationOut(title=r.title, description=r.text, label=_tags(r.tags).get("area", _tags(r.tags).get("label", "Strategy")),
                                   horizon=_tags(r.tags).get("horizon", "Mid term"), finding_keys=[x.strip() for x in r.links])
                    for r in by_kind["implication"]]

    questions = [OpenQuestionOut(question=r.title, why=r.text, suggested_sources=r.detail or "Not stated",
                                 priority=_tags(r.tags).get("priority", "Medium")) for r in by_kind["open_question"]]

    return AnalysisOutput(
        takeaway=w.takeaway, executive_summary=w.executive_summary, findings=findings, trends=trends, connections=connections,
        contradictions=contradictions, competitors=competitors, comparison_dimensions=w.dimensions, comparison=comparison,
        landscape_insights=w.landscape_insights, implications=implications, open_questions=questions, recommendations=w.recommendations,
    ), skipped


def from_analysis(a: AnalysisOutput) -> WireOutput:
    """Inverse of to_analysis (used by tests to check the conversion round-trips without loss)."""
    cite = lambda c: f"{c.passage_id} | {c.relation} | {c.quote}"  # noqa: E731
    pair = lambda c: f"{c.passage_id} | {c.quote}"  # noqa: E731
    recs: list[Record] = []
    R = lambda **kw: Record(**{"key": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": [], **kw})  # noqa: E731
    for f in a.findings:
        recs.append(R(kind="finding", key=f.key, title=f.title, text=f.statement, detail=f.interpretation,
                      tags=[f"category={f.category}", f"impact={f.impact}"], links=f.companies, cites=[cite(c) for c in f.citations]))
    for t in a.trends:
        recs.append(R(kind="trend", title=t.title, text=t.description, tags=[f"direction={t.direction}", f"horizon={t.horizon}"],
                      links=t.finding_keys, cites=[cite(c) for c in t.citations]))
    for k in a.connections:
        recs.append(R(kind="connection", title=k.title, text=k.description, tags=[f"type={k.kind}", f"strength={k.strength}"],
                      cites=[pair(k.side_a), pair(k.side_b)]))
    for x in a.contradictions:
        recs.append(R(kind="contradiction", title=x.title, text=x.claim_a.summary, detail=x.claim_b.summary, extra=x.scope_check,
                      tags=[f"comparable={ {'comparable': 'yes', 'different_scope': 'no'}.get(x.comparability, 'unclear') }", f"severity={x.severity}", f"assessment={x.assessment}"],
                      cites=[pair(x.claim_a.citation), pair(x.claim_b.citation)]))
    for c in a.competitors:
        recs.append(R(kind="competitor", key=c.name, title=c.name, text=c.summary, tags=[f"segment={c.segment}", f"hq={c.hq}"],
                      cites=[cite(x) for x in c.citations]))
    for c in a.comparison:
        recs.append(R(kind="comparison", key=c.dimension, title=c.competitor, text=c.signal, tags=[f"position={c.position}", f"label={c.label}"],
                      cites=[cite(x) for x in c.citations]))
    for i in a.implications:
        recs.append(R(kind="implication", title=i.title, text=i.description, tags=[f"area={i.label}", f"horizon={i.horizon}"], links=i.finding_keys))
    for q in a.open_questions:
        recs.append(R(kind="open_question", title=q.question, text=q.why, detail=q.suggested_sources, tags=[f"priority={q.priority}"]))
    return WireOutput(takeaway=a.takeaway, executive_summary=a.executive_summary, recommendations=a.recommendations,
                      landscape_insights=a.landscape_insights, dimensions=a.comparison_dimensions, records=recs)


def extract_json(text: str) -> dict:
    """Parses the model's JSON. In prompt-only mode the text may be wrapped in a code fence."""
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start >= 0 and end > start:
            return json.loads(t[start : end + 1])
        raise
