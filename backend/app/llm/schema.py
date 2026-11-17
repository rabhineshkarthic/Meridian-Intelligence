"""Structured output contract between Meridian Intelligence and the model.

Every field is required (no defaults) so the generated JSON schema is strict.
Citations reference passage IDs from the supplied documents and must quote them
verbatim; they are verified after generation (see app/citations.py).

Categorical fields are plain strings with the allowed values listed in their
descriptions, not JSON-schema enums: enums enlarge the compiled grammar, and
Claude Haiku 5.5 rejected the enum version as too large. Values are normalised
after generation by normalise_choices(); an unrecognised value falls back to a
neutral default (or, for a citation relation, to "context", which never counts
as support).
"""
from __future__ import annotations

import re


from pydantic import BaseModel, Field

LEVELS = ("High", "Medium", "Low")
RELATIONS = ("supports", "context", "contradicts")
CATEGORIES = ("Market", "Pricing", "Technology", "Regulation", "Supply chain", "Consumer", "Business model")
DIRECTIONS = ("Accelerating", "Emerging", "Stabilising", "Fading")
KINDS = ("corroborates", "complements", "challenges")
POSITIONS = ("advantage", "parity", "gap")
HORIZONS = ("Near term", "Mid term", "Long term")
COMPARABILITY = ("comparable", "different_scope", "unclear")

# Wording that signals comparability was not established. A "different scope" verdict whose own scope check
# says this is treated as unclear: a contradiction is excluded only when the scope difference is established.
UNCERTAIN_SCOPE = re.compile(
    r"cannot be (?:confirmed|established|determined|verified)|can't be (?:confirmed|established)|not (?:possible|able) to (?:confirm|establish|determine)"
    r"|unable to (?:confirm|establish|determine)|no date|not dated|undated|date (?:is )?not (?:stated|given)|no basis|not stated|unclear|unknown|uncertain",
    re.IGNORECASE,
)


def comparability_of(value: str, scope_check: str = "") -> str:
    v = (value or "").strip().lower().replace(" ", "_").replace("-", "_")
    if v in {"comparable", "yes", "true", "same", "same_scope"}:
        return "comparable"
    if v in {"different_scope", "no", "false", "different", "not_comparable", "scope"}:
        return "unclear" if UNCERTAIN_SCOPE.search(scope_check or "") else "different_scope"
    return "unclear"


def _one_of(values: tuple[str, ...]) -> str:
    return "One of: " + ", ".join(values) + "."


class Citation(BaseModel):
    passage_id: str = Field(description="ID of the passage quoted, exactly as given in the documents, e.g. 'D2-14'.")
    quote: str = Field(
        description="Verbatim quotation copied character-for-character from that passage, 8–30 words. Use '...' only to skip words inside one passage."
    )
    relation: str = Field(
        description="supports (states the claim), context (background or scope needed to read the claim) or contradicts (points the other way)."
    )


class FindingOut(BaseModel):
    key: str = Field(description="Short unique key: F1, F2, ...")
    title: str = Field(description="Headline under 12 words.")
    statement: str = Field(description="What the documents state, in 1–2 sentences. Documented facts only, with dates and places as given.")
    category: str = Field(description=_one_of(CATEGORIES))
    impact: str = Field(description="Business relevance to the research question. " + _one_of(LEVELS))
    companies: list[str] = Field(description="Companies or organisations the finding is about, as named in the documents.")
    interpretation: str = Field(description="Why this matters for the research question, 1–3 sentences. AI interpretation; labelled as such in the Brief.")
    citations: list[Citation]
    # Staged analysis only: the geography the model states for the finding's evidence (US, Global, Company-wide, Other country).
    scope: str = ""


class TrendOut(BaseModel):
    title: str = Field(description="Under 10 words.")
    description: str = Field(description="1–2 sentences. Describe the pattern the documents report; do not invent a time series.")
    direction: str = Field(description="Only the direction the documents themselves describe. " + _one_of(DIRECTIONS))
    horizon: str = Field(description="Time frame as stated in the documents, e.g. '2025–2027', or 'Not stated'.")
    finding_keys: list[str]
    citations: list[Citation]


class ConnectionOut(BaseModel):
    title: str = Field(description="Under 10 words.")
    kind: str = Field(description=_one_of(KINDS))
    description: str = Field(description="How the two documents relate, in 1–2 sentences.")
    strength: str = Field(description="How directly the two passages bear on each other. " + _one_of(LEVELS))
    side_a: Citation
    side_b: Citation = Field(description="Must cite a different document from side_a.")


class ClaimOut(BaseModel):
    summary: str = Field(description="The claim in one sentence, keeping its date, place and scope.")
    citation: Citation


class ContradictionOut(BaseModel):
    title: str = Field(description="Under 10 words.")
    claim_a: ClaimOut
    claim_b: ClaimOut = Field(description="Must come from a different document from claim_a.")
    scope_check: str = Field(
        description="State the date, geography, metric definition and context of each claim and whether they are comparable."
    )
    comparability: str = Field(
        description="comparable (same thing, same period and scope), different_scope (the documents establish a different period, "
        "geography, segment or definition) or unclear (it cannot be established whether they are comparable)."
    )
    severity: str = Field(description=_one_of(LEVELS))
    assessment: str = Field(description="Why this is a potential conflict and what would resolve it.")


class CompetitorOut(BaseModel):
    name: str
    segment: str = Field(description="Short positioning label taken from the documents, or 'Not stated'.")
    hq: str = Field(description="Headquarters if stated in the documents, else 'Not stated'.")
    summary: str = Field(description="1–2 sentences, documented facts only.")
    citations: list[Citation]


class ComparisonCellOut(BaseModel):
    competitor: str = Field(description="Exactly matches a competitor name.")
    dimension: str = Field(description="Exactly matches one of comparison_dimensions.")
    position: str = Field(description="Relative position versus the other companies compared, based only on cited evidence. " + _one_of(POSITIONS))
    label: str = Field(description="2–5 words.")
    signal: str = Field(description="One sentence explaining the position.")
    citations: list[Citation]


class ImplicationOut(BaseModel):
    title: str = Field(description="Under 12 words.")
    description: str = Field(description="What this could mean for strategy, 1–3 sentences. AI interpretation.")
    label: str = Field(description="Business area, e.g. 'Product strategy', 'Pricing', 'Partnerships', 'Market entry', 'Risk'.")
    horizon: str = Field(description=_one_of(HORIZONS))
    finding_keys: list[str] = Field(description="Findings this implication is derived from.")


class OpenQuestionOut(BaseModel):
    question: str
    why: str = Field(description="What gap in the documents makes this unresolved.")
    suggested_sources: str
    priority: str = Field(description=_one_of(LEVELS))


class AnalysisOutput(BaseModel):
    takeaway: str = Field(description="One sentence answering the research question, under 30 words.")
    executive_summary: str = Field(description="One paragraph, 100–160 words, answering the research question from the evidence. Used in the Executive Brief.")
    findings: list[FindingOut] = Field(description="4–8 key findings directly relevant to the research question.")
    trends: list[TrendOut] = Field(description="0–5 trends supported by the documents.")
    connections: list[ConnectionOut] = Field(description="0–6 cross-document relationships.")
    contradictions: list[ContradictionOut] = Field(description="0–5 potential contradictions. Empty if none.")
    competitors: list[CompetitorOut] = Field(description="0–6 companies with enough evidence to compare.")
    comparison_dimensions: list[str] = Field(description="2–6 strategic dimensions for comparison, or empty if fewer than two companies.")
    comparison: list[ComparisonCellOut] = Field(description="Only cells with direct evidence. Omit unsupported cells.")
    landscape_insights: list[str] = Field(description="0–3 one-sentence comparative insights.")
    implications: list[ImplicationOut] = Field(description="2–5 strategic implications.")
    open_questions: list[OpenQuestionOut] = Field(description="2–5 information gaps needing human investigation.")
    recommendations: list[str] = Field(description="2–5 recommended next steps for the analyst or client.")


def _pick(value: str, allowed: tuple[str, ...], default: str | None) -> str | None:
    v = (value or "").strip().lower()
    return next((a for a in allowed if a.lower() == v), default)


def normalise_choices(out: AnalysisOutput) -> AnalysisOutput:
    """Map categorical strings onto the allowed values. Returns a normalised copy.
    Comparison cells with an unknown position get position "" and are dropped by validation."""
    out = out.model_copy(deep=True)

    def cites(cs: list[Citation]) -> None:
        for c in cs:
            c.relation = _pick(c.relation, RELATIONS, "context")

    for f in out.findings:
        f.category = _pick(f.category, CATEGORIES, "Market")
        f.impact = _pick(f.impact, LEVELS, "Medium")
        cites(f.citations)
    for t in out.trends:
        t.direction = _pick(t.direction, DIRECTIONS, "Emerging")
        cites(t.citations)
    for k in out.connections:
        k.kind = _pick(k.kind, KINDS, "complements")
        k.strength = _pick(k.strength, LEVELS, "Medium")
        cites([k.side_a, k.side_b])
    for x in out.contradictions:
        x.severity = _pick(x.severity, LEVELS, "Medium")
        x.comparability = comparability_of(x.comparability, x.scope_check)
        cites([x.claim_a.citation, x.claim_b.citation])
    for c in out.competitors:
        cites(c.citations)
    for cell in out.comparison:
        cell.position = _pick(cell.position, POSITIONS, "")
        cites(cell.citations)
    for im in out.implications:
        im.horizon = _pick(im.horizon, HORIZONS, "Mid term")
    for q in out.open_questions:
        q.priority = _pick(q.priority, LEVELS, "Medium")
    return out

