"""Read-time checks on a saved analysis: geographic scope, figures without cited evidence, and analytical completeness.

All three are deterministic and computed when a run is displayed, so they apply to historical runs too without
changing what was stored: a saved analysis is never rewritten, only described.
"""
from __future__ import annotations

import re

# ── Geographic scope ──────────────────────────────────────────────────────────

SCOPES = ("US", "Global", "Company-wide", "Other country")
_US = re.compile(r"\bunited states\b|\bu\.s\.(?:a\.)?|\bus\b|\busa\b|\bamerica\b", re.IGNORECASE)


def source_scope(region: str | None) -> str | None:
    """Scope of a document from its analyst-set region, or None when it cannot be determined reliably.
    Company-wide (a company's global results) and Global take precedence over a mention of the US."""
    r = (region or "").strip()
    if not r or r.lower() in {"—", "-", "not stated", "unknown", "n/a"}:
        return None
    low = r.lower()
    if "company" in low:
        return "Company-wide"
    if "global" in low or "world" in low or "international" in low:
        return "Global"
    if _US.search(r):
        return "US"
    return "Other country"


def passage_mentions_us(text: str) -> bool:
    return bool(_US.search(text or ""))


def evidence_scope(supporting_scopes: list[str | None]) -> dict:
    """Scope of a finding's verified supporting evidence, from its documents' scopes.
    US = every supporting document is US-specific; Non-US = none is; Mixed = both; undetermined when any is unknown."""
    if not supporting_scopes:
        return {"scope": None, "label": "No verified support"}
    if any(s is None for s in supporting_scopes):
        return {"scope": None, "label": "Not determined (a supporting document has no region)"}
    kinds = sorted(set(supporting_scopes))
    # "US in global" = a passage about the US inside a global or company-wide document (e.g. the IEA's US section).
    if set(kinds) <= {"US", "US in global"}:
        if "US in global" in kinds:
            return {"scope": "US", "label": "US evidence, including US passages of global or company-wide reports"}
        return {"scope": "US", "label": "US-specific evidence"}
    kinds = [k for k in kinds if k != "US in global"] + (["US"] if "US in global" in kinds else [])
    kinds = sorted(set(kinds))
    if "US" not in kinds:
        return {"scope": "Non-US", "label": f"{' and '.join(kinds)} evidence, no US-specific source"}
    return {"scope": "Mixed", "label": f"US and {', '.join(k for k in kinds if k != 'US').lower()} evidence"}


# ── Figures in a finding versus its cited evidence ────────────────────────────

_FIG = re.compile(r"(?<![\w.\-])[$€£]?\d[\d,]*(?:\.\d+)?(?:\s?(?:%|per ?cent|percent))?", re.IGNORECASE)
# Some publishers (the IEA) group thousands with spaces: 3 500. Read passages both ways, since in tables a space also
# separates adjacent figures ("3,639 225.0%"), and accept a figure found by either reading.
_FIG_SPACED = re.compile(r"(?<![\w.\-])[$€£]?\d{1,3}(?:[\u00a0\u202f\u2009 ]\d{3})+(?!\d)(?:\.\d+)?", re.IGNORECASE)
_YEAR = re.compile(r"^(19|20)\d\d$")


def _canon(token: str) -> str | None:
    t = token.strip().lower().lstrip("$€£")
    t = re.sub(r"\s?(%|per ?cent|percent)$", "", t)
    t = re.sub(r"[,\u00a0\u202f\u2009 ]", "", t)
    try:
        v = float(t)
    except ValueError:
        return None
    return f"{v:g}"


def figures(text: str) -> list[str]:
    """Figures stated in text that carry data: with a separator, decimal, unit or currency, or of two or more digits.
    Calendar years and single digits are not treated as figures."""
    out = []
    for m in _FIG.finditer(text or ""):
        tok = m.group(0).strip()
        core = re.sub(r"[^\d.,]", "", tok).strip(".,")
        if _YEAR.match(core) and tok.strip(".,") == core:
            continue
        if len(core.replace(",", "").replace(".", "")) < 2 and not re.search(r"[%$€£.]|cent", tok):
            continue
        out.append(tok)
    return list(dict.fromkeys(out))


def unsupported_figures(statement: str, cited_texts: list[str]) -> list[str]:
    """Figures in a finding's statement that appear in none of the passages it cites (compared as numbers, so 20.5% and
    20.5 per cent match). A flagged figure may still be right; it is simply not shown by the finding's own evidence."""
    available = {c for t in cited_texts for rx in (_FIG, _FIG_SPACED) for tok in rx.findall(t or "") if (c := _canon(tok)) is not None}
    return [f for f in figures(statement) if (c := _canon(f)) is not None and c not in available]


# ── Analytical completeness ───────────────────────────────────────────────────

# What each pipeline asks the model for: (category, label, minimum, maximum, required). Required = the instructions ask
# for at least `minimum`; optional categories are requested only where the documents provide evidence.
SINGLE_PASS_SPEC = [
    ("findings", "Findings", 4, 8, True),
    ("contradictions", "Recorded contradictions", 0, 5, False),
    ("connections", "Links between documents", 0, 6, False),
    ("trends", "Trends", 0, 5, False),
    ("competitors", "Competitors", 0, 6, False),
    ("cells", "Competitor comparison cells", 0, None, False),
    ("implications", "Strategic implications", 2, 5, True),
    ("openQuestions", "Open questions", 2, 5, True),
    ("recommendations", "Recommendations", 2, 5, True),
    ("landscapeInsights", "Competitive landscape insights", 0, 3, False),
]

_WIRE_KIND = {"finding": "findings", "trend": "trends", "connection": "connections", "contradiction": "contradictions",
              "competitor": "competitors", "comparison": "cells", "implication": "implications", "open_question": "openQuestions",
              "recommendation": "recommendations"}
_DROPPED_KIND = {"trend": "trends", "connection": "connections", "contradiction": "contradictions", "competitor": "competitors",
                 "comparison": "cells", "implication": "implications"}


def returned_counts(raw: dict | None, raw_format: str | None) -> dict[str, int] | None:
    """What the model returned, before verification, from the saved raw response. None when it is not readable."""
    if not raw or raw_format not in ("wire-v1", "staged-v1"):
        return None
    records: list[dict] = []
    tops: dict = {}
    if raw_format == "wire-v1":
        records, tops = raw.get("records") or [], raw
    else:
        for stage in (raw.get("stages") or {}).values():
            out = (stage or {}).get("output") or {}
            records += out.get("records") or []
            for k in ("recommendations", "landscape_insights"):
                if k in out:
                    tops[k] = out[k]
    counts = {c[0]: 0 for c in SINGLE_PASS_SPEC}
    for r in records:
        k = _WIRE_KIND.get(str(r.get("kind", "")).strip().lower().replace(" ", "_"))
        if k:
            counts[k] += 1
    if raw_format == "wire-v1" or "recommendations" in tops and not counts["recommendations"]:
        counts["recommendations"] = len(tops.get("recommendations") or [])
    counts["landscapeInsights"] = len(tops.get("landscape_insights") or [])
    return counts


def completeness(spec: list[tuple], returned: dict[str, int] | None, shown: dict[str, int], dropped: list[dict],
                 stages: list[dict] | None = None, evidence_notes: dict[str, str] | None = None) -> dict:
    """Per category: requested range, returned by the model, kept after verification, dropped, and a plain status."""
    dropped_by: dict[str, int] = {}
    for d in dropped or []:
        k = _DROPPED_KIND.get(d.get("kind", ""))
        if k:
            dropped_by[k] = dropped_by.get(k, 0) + 1
    rows = []
    for key, label, lo, hi, required in spec:
        ret = returned.get(key) if returned is not None else None
        kept = shown.get(key, 0)
        gone = dropped_by.get(key, 0)
        if ret is None:
            status, note = ("unknown", "The saved response cannot be read to tell what was returned.")
        elif ret == 0 and required:
            status, note = ("missing", "Requested but not returned by the model.")
        elif ret == 0:
            status, note = ("none", "Optional: returned only where the documents provide evidence; none was returned.")
        elif kept == 0 and gone:
            status, note = ("dropped", "Returned, but every item failed citation verification.")
        elif required and kept < lo:
            status, note = ("below", f"Fewer than the {lo} requested survived verification.")
        elif hi is not None and ret > hi:
            status, note = ("above", f"{ret} returned against the {lo}–{hi} requested: more items, each with less corroboration.")
        else:
            status, note = ("ok", "")
        if evidence_notes and key in evidence_notes and status in ("none", "missing"):
            note = f"{note} {evidence_notes[key]}"
        rows.append({"key": key, "label": label, "requested": {"min": lo, "max": hi, "required": required}, "returned": ret,
                     "kept": kept, "dropped": gone, "status": status, "note": note})
    missing = [r["label"] for r in rows if r["status"] in ("missing", "below", "dropped")]
    return {"categories": rows, "stages": stages or [], "missing": missing,
            "summary": "All requested categories returned." if not missing else f"Missing or incomplete: {', '.join(missing)}."}


# ── Independence of sources ───────────────────────────────────────────────────

_LEGAL = re.compile(r"\b(?:inc|incorporated|llc|ltd|limited|plc|corp|corporation|co|company|gmbh|ag|sa|se|nv|group|the)\b\.?", re.IGNORECASE)


def independence_group(publisher: str | None, origin: str | None = "") -> str | None:
    """The organisation a document's evidence comes from: the analyst-set origin (underlying organisation or dataset) when
    given, else the publisher. "Cox Automotive / Kelley Blue Book" groups under its first organisation, so several reports
    of one research group count as one independent source. Documents from different groups may still share an underlying
    dataset; only the analyst-set origin can record that."""
    base = (origin or "").strip() or (publisher or "").strip()
    if not base or base.lower() in {"uploaded document", "—", "-", "unknown", "not stated"}:
        return None
    first = re.split(r"\s+/\s+|;", re.sub(r"\([^)]*\)", "", base))[0]
    return " ".join(first.split()).strip(" ,.") or None


def group_key(label: str | None) -> str | None:
    if not label:
        return None
    k = _LEGAL.sub(" ", label.lower().replace("&", " and "))
    k = re.sub(r"[^a-z0-9 ]", " ", k)
    return " ".join(k.split()) or None


def independent_sources(source_ids: list[str], group_by_source: dict[str, str | None]) -> dict:
    """Distinct documents versus distinct independent organisations among them (a document without a publisher counts on
    its own, since nothing shows it shares an origin)."""
    docs = sorted(set(source_ids), key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)
    groups: dict[str, list[str]] = {}
    for d in docs:
        label = group_by_source.get(d)
        groups.setdefault(group_key(label) or f"doc:{d}", []).append(d)
    labels = {k: (group_by_source.get(v[0]) or v[0]) for k, v in groups.items()}
    return {"documents": len(docs), "independent": len(groups),
            "groups": [{"label": labels[k], "sourceIds": v} for k, v in groups.items()]}
