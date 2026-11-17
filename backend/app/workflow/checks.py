"""Parsing and deterministic checks for workflow task output.

Malformed output is never repaired or reworded. What can be kept safely is kept and the problem is reported:
- a response cut off at its output limit: the complete records before the cut are recovered, the incomplete tail is
  discarded, and the task is marked "completed with limitations" (resumable);
- a record that does not match the record shape, or of a kind the task does not produce: that record is set aside and named;
- more records than the task allows: all are kept and checked, and the excess is reported.
"""
from __future__ import annotations

import json
import re

from pydantic import ValidationError

from app.insight_checks import _FIG, _FIG_SPACED
from app.llm.wire import Record, extract_json

ALLOWED_KINDS = {
    "topic": {"finding", "trend"}, "roster": {"competitor"}, "facts": {"fact"}, "profiles": {"profile"}, "insights": {"insight"},
    "cross": {"contradiction", "connection"}, "strategy": {"implication", "recommendation", "open_question"}, "executive": set(),
    "themes": {"theme"},
}
# The least a task must return to fulfil its contract (records by kind, or top-level list fields). Fewer is reported as a
# shortfall: what was returned is kept, and the task stays resumable. Topic tasks have no minimum ("no_evidence" is valid).
REQUIRED = {
    "strategy": {"recommendation": 2, "implication": 2, "open_question": 1},
    "roster": {"competitor": 2, "metrics": 2},
}
LIMITS = {  # per record kind, the most a task may return
    "finding": 4, "trend": 2, "competitor": 6, "fact": 12, "profile": 12, "insight": 4, "contradiction": 4, "connection": 5,
    "implication": 6, "recommendation": 5, "open_question": 4, "theme": 6,
}


def _kind(r: dict) -> str:
    k = str(r.get("kind", "")).strip().lower().replace(" ", "_").replace("-", "_")
    return {"question": "open_question", "openquestion": "open_question"}.get(k, k)


# Tasks whose output has one list per record kind (list name: record kind).
SPLIT = {"strategy": {"recommendations": "recommendation", "implications": "implication", "open_questions": "open_question"}}


def split_to_records(kind: str, data: dict) -> dict:
    """{"recommendations": [...], ...} -> {"records": [...]} with each record's kind set from its list. Earlier saved outputs
    (a single "records" list) pass through unchanged."""
    recs = list(data.get("records") or [])
    for field, k in SPLIT[kind].items():
        for r in data.get(field) or []:
            recs.append({**r, "kind": k} if isinstance(r, dict) else r)
    return {**{x: v for x, v in data.items() if x not in SPLIT[kind]}, "records": recs}


def recover_records(text: str) -> tuple[list[dict], bool]:
    """Complete record objects from the start of the "records" array of a cut-off JSON response (or, for tasks with one list
    per record kind, of each of those lists, with the kind set from the list). Returns (records, found)."""
    out: list[dict] = []
    found = False
    for name, k in [("records", None)] + [(f, k) for kinds in SPLIT.values() for f, k in kinds.items()]:
        recs, hit = _recover_list(text, name)
        found = found or hit
        out += [{**r, "kind": k} if k and isinstance(r, dict) else r for r in recs]
    return out, found


def _recover_list(text: str, name: str) -> tuple[list[dict], bool]:
    m = re.search(r'"' + name + r'"\s*:\s*\[', text)
    if not m:
        return [], False
    dec = json.JSONDecoder()
    i, out = m.end(), []
    while True:
        while i < len(text) and text[i] in " \t\r\n,":
            i += 1
        if i >= len(text) or text[i] != "{":
            break
        try:
            obj, end = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            break  # the cut-off record: discarded, never completed or guessed
        out.append(obj)
        i = end
    return out, True


def parse(kind: str, text: str, model_cls, truncated: bool, max_findings: int | None = None) -> dict:
    """{"data": parsed output (records filtered to valid ones), "problems": [...], "recovered": bool, "usable": bool}."""
    problems: list[str] = []
    data: dict | None = None
    recovered = False
    try:
        data = extract_json(text)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (json.JSONDecodeError, ValueError):
        data = None
    if data is None:
        if kind == "executive" or not text.strip():
            return {"data": None, "problems": ["The response was not valid JSON" + (" (cut off at the output limit)" if truncated else "") + "; nothing could be kept."],
                    "recovered": False, "usable": False}
        recs, found = recover_records(text)
        if not found or not recs:
            return {"data": None, "problems": ["The response was not valid JSON" + (" (cut off at the output limit)" if truncated else "") + "; no complete record could be recovered."],
                    "recovered": False, "usable": False}
        data, recovered = {"records": recs}, True
        problems.append(f"The response was {'cut off at the output limit' if truncated else 'not valid JSON'}: {len(recs)} complete record(s) "
                        "before the break were kept unchanged; the incomplete remainder was discarded. Resume this task to obtain a complete response.")
    elif truncated:
        problems.append("The response reached the output limit but its JSON was complete.")

    if kind in SPLIT:  # one list per record kind: flattened into records of that kind (a missing list is reported below as a shortfall)
        data = split_to_records(kind, data)
    else:
        # Top-level fields other than records: checked against the contract; a mismatch is reported, never filled in.
        shell = {k: v for k, v in data.items() if k != "records"}
        try:
            model_cls.model_validate({**shell, **({"records": []} if "records" in model_cls.model_fields else {})})
        except ValidationError as e:
            missing = sorted({str(err["loc"][0]) for err in e.errors() if err["loc"]})
            if kind == "executive":
                return {"data": None, "problems": [f"The response did not match the task's format ({', '.join(missing)})."], "recovered": False, "usable": False}
            if not recovered:
                problems.append(f"Fields missing or malformed in the response: {', '.join(missing)}. They were left empty, not filled in.")

    kept, counts = [], {}
    for i, r in enumerate(data.get("records") or [], start=1):
        try:
            rec = Record.model_validate(r).model_dump()
        except ValidationError:
            problems.append(f"Record {i} did not match the record shape and was set aside.")
            continue
        k = _kind(rec)
        if k not in ALLOWED_KINDS.get(kind, set()):
            problems.append(f"Record {i} is a “{rec.get('kind')}” record, which this task does not produce; set aside.")
            continue
        counts[k] = counts.get(k, 0) + 1
        kept.append({**rec, "kind": k})
    for k, n in counts.items():
        lim = max_findings if (k == "finding" and max_findings) else LIMITS.get(k)
        if lim and n > lim:
            problems.append(f"{n} {k.replace('_', ' ')} records returned against a maximum of {lim}; all were kept and checked.")
    if kind != "executive":
        data = {**data, "records": kept}
    short = shortfall(kind, data, counts)
    if not kept and (data.get("records") if isinstance(data, dict) else None) is not None and any("set aside" in p for p in problems):
        short.append("None of the returned records could be used (see above); nothing was relabelled or repaired. Resume this task to obtain usable records.")
    problems += short
    return {"data": data, "problems": problems, "recovered": recovered, "usable": True, "counts": counts, "short": bool(short)}


def shortfall(kind: str, data: dict, counts: dict) -> list[str]:
    out = []
    for k, n in REQUIRED.get(kind, {}).items():
        got = len(data.get(k) or []) if k in ("metrics",) else counts.get(k, 0)
        if kind == "roster" and k == "competitor":  # companies named but not assessable do not fulfil the contract
            got -= sum(1 for r in data.get("records") or [] if _kind(r) == "competitor" and tags(r).get("assessed", "").strip().lower() == "no")
        if got < n:
            out.append(f"Returned {got} {k.replace('_', ' ')} record{'s' if got != 1 else ''} against the minimum of {n} this task requires; "
                       "what was returned is kept. Resume this task to complete it.")
    return out


def tags(rec: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for t in rec.get("tags") or []:
        if "=" in t:
            k, v = t.split("=", 1)
            out.setdefault(k.strip().lower().replace(" ", "_"), v.strip())
    return out


# ── Benchmark normalisation (like-for-like comparison) ─────────────────────────

_ORD = {"first": "1", "second": "2", "third": "3", "fourth": "4", "1st": "1", "2nd": "2", "3rd": "3", "4th": "4"}
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def norm_period(s: str) -> str:
    """Canonical period: q3-2026, h1-2026, 2025, 2024-2026, jul-2026; otherwise the lower-cased text."""
    t = (s or "").lower().strip()
    if not t or t in {"not stated", "n/a", "unknown"}:
        return ""
    for w, n in _ORD.items():
        t = re.sub(rf"\b{w}\s+quarter\b", f"q{n}", t)
        t = re.sub(rf"\b{w}\s+half\b", f"h{n}", t)
    y = re.findall(r"(?:19|20)\d\d", t)
    q = re.search(r"\bq([1-4])\b|\b([1-4])q\b", t)
    h = re.search(r"\bh([12])\b|\b([12])h\b", t)
    mo = next((m for m in _MONTHS if re.search(rf"\b{m}[a-z]*\b", t)), None)
    if q and y:
        return f"q{q.group(1) or q.group(2)}-{y[0]}"
    if h and y:
        return f"h{h.group(1) or h.group(2)}-{y[0]}"
    if mo and y and len(y) == 1:
        return f"{mo}-{y[0]}"
    if len(y) == 2 and re.search(r"[-–—]|\bto\b|through", t):
        return f"{y[0]}-{y[1]}"
    if len(y) == 1 and re.fullmatch(r"(?:fy|cy|full[- ]year|calendar year|year)?\s*'?(?:19|20)\d\d", t.replace("fiscal ", "fy")):
        return y[0]
    return " ".join(t.split())


_GEO = {"united states": {"us", "u.s.", "u.s", "usa", "u.s.a.", "united states", "united states of america", "america", "the us", "the united states"},
        "global": {"global", "worldwide", "world", "world-wide", "all markets", "company-wide"}}


def norm_geo(s: str) -> str:
    t = " ".join((s or "").lower().strip().strip(".").split())
    for k, vs in _GEO.items():
        if t in vs:
            return k
    return t


def norm_name(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9%$ ]", " ", (s or "").lower()).split())


def parse_value(v: str) -> float | None:
    t = (v or "").strip().replace("−", "-").replace(",", "").replace(" ", "")
    t = t.lstrip("$€£").rstrip("%")
    neg = t.startswith("(") and t.endswith(")")
    try:
        x = float(t.strip("()"))
    except ValueError:
        return None
    return -x if neg else x


def value_in_text(value: float, text: str) -> bool:
    """The value (ignoring sign, which documents often express as "loss of" or brackets) appears among the passage's figures,
    compared exactly as numbers ("262,649", "262 649" and "262649" match)."""
    plain = (text or "").replace("\u2212", "-")
    toks = [m.group(0) for m in re.finditer(r"(?<![\w.])-?[$€£]?\d[\d,]*(?:\.\d+)?", plain)]  # includes "-80.2" in table rows
    toks += [tok for rx in (_FIG, _FIG_SPACED) for tok in rx.findall(plain)]
    for tok in toks:
        x = parse_value(re.sub(r"\s?(%|per ?cent|percent)$", "", tok.strip(), flags=re.IGNORECASE))
        if x is not None and abs(abs(x) - abs(value)) < 1e-9:
            return True
    return False


def parse_metric(s: str) -> dict | None:
    parts = [p.strip() for p in (s or "").split("|")]
    if not parts or not parts[0]:
        return None
    direction = (parts[2].lower() if len(parts) > 2 else "neither")
    return {"name": parts[0], "unit": parts[1] if len(parts) > 1 else "", "direction": direction if direction in ("higher", "lower") else "neither"}
