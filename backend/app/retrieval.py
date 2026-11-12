"""Focused Intelligence: choose the passages of a large collection that go to the model, locally and deterministically.

When the selected documents fit the prompt budget they are all sent (mode "complete", the original pipeline). Otherwise
every passage of every selected document is scored against the research question with BM25 (no AI, nothing leaves the
machine) and a selection is built within the budget:

- balanced coverage: each document first receives an equal share of half the budget, filled with its most relevant
  passages, so one very large PDF cannot crowd out the others;
- the rest of the budget goes to the most relevant remaining passages of any document;
- repeated text is sent once; passages keep their original IDs, document and reading order, so every citation can be
  verified against the stored source text exactly as before.

The coverage report states what share of the indexed collection the model actually read. Nothing is truncated: a
passage is either sent whole or not at all, and the report lists what was left out.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

from app import budget
from app.citations import normalise
from app.llm.prompt import PromptDocument, PromptPassage

# Approximate prompt tokens a passage adds besides its text (<passage id=".." location="..">…</passage> and a newline).
PASSAGE_MARKUP_TOKENS = 18
BALANCED_SHARE = 0.5
# While other documents still have relevant passages, no single document fills more than this share of the budget.
MAX_DOCUMENT_SHARE = 0.35
_WORD = re.compile(r"[a-z0-9][a-z0-9\-]*[a-z0-9]|[a-z0-9]")
STOPWORDS = frozenset(
    """a about above after again against all also am an and any are as at be because been before being below between both but by
    can could did do does doing down during each few for from further had has have having he her here hers him his how i if in into
    is it its itself just me more most my no nor not now of off on once only or other our out over own same she should so some such
    than that the their them then there these they this those through to too under until up very was we were what when where which
    while who whom why will with would you your yours focus""".split()
)


def terms(text: str) -> list[str]:
    out = []
    for w in _WORD.findall(text.lower()):
        if w in STOPWORDS or len(w) < 2:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def words(text: str) -> int:
    return len(text.split())


def passage_cost(p: PromptPassage) -> int:
    return budget.estimate_tokens(p.text) + PASSAGE_MARKUP_TOKENS


def _bm25(docs: list[PromptDocument], query: list[str], k1: float = 1.2, b: float = 0.75) -> dict[str, float]:
    tfs: dict[str, Counter] = {}
    lengths: dict[str, int] = {}
    df: Counter = Counter()
    for d in docs:
        for p in d.passages:
            t = terms(p.text)
            tfs[p.id] = Counter(t)
            lengths[p.id] = len(t) or 1
            df.update(set(t))
    n = len(tfs) or 1
    avg = sum(lengths.values()) / n
    q = set(query)
    idf = {w: math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5)) for w in q}
    scores = {}
    for pid, tf in tfs.items():
        s = 0.0
        for w in q:
            f = tf.get(w, 0)
            if f:
                s += idf[w] * f * (k1 + 1) / (f + k1 * (1 - b + b * lengths[pid] / avg))
        scores[pid] = s
    return scores


def coverage(all_docs: list[PromptDocument], chosen: dict[str, set[str]], mode: str, scores: dict[str, float] | None = None) -> dict:
    per = []
    for d in all_docs:
        sel = chosen.get(d.id, set())
        w_total = sum(words(p.text) for p in d.passages)
        w_sel = sum(words(p.text) for p in d.passages if p.id in sel)
        per.append({
            "id": d.id, "title": d.title, "passagesTotal": len(d.passages), "passagesSelected": len(sel),
            "wordsTotal": w_total, "wordsSelected": w_sel, "charsTotal": sum(len(p.text) for p in d.passages),
            "matchingPassages": sum(1 for p in d.passages if scores and scores.get(p.id, 0) > 0) if scores is not None else None,
        })
    w_total = sum(x["wordsTotal"] for x in per)
    w_sel = sum(x["wordsSelected"] for x in per)
    return {
        "mode": mode,
        "documents": len(per),
        "documentsRepresented": sum(1 for x in per if x["passagesSelected"]),
        "passagesTotal": sum(x["passagesTotal"] for x in per),
        "passagesSelected": sum(x["passagesSelected"] for x in per),
        "wordsTotal": w_total,
        "wordsSelected": w_sel,
        "charsTotal": sum(x["charsTotal"] for x in per),
        "percentWords": round(100 * w_sel / w_total, 1) if w_total else 0.0,
        "perDocument": per,
    }


def select(docs: list[PromptDocument], question: str, token_budget: int) -> tuple[list[PromptDocument], dict]:
    """Passages to send within `token_budget` estimated tokens (documents markup excluded), with a coverage report."""
    total = sum(passage_cost(p) for d in docs for p in d.passages)
    if total <= token_budget:
        return docs, {**coverage(docs, {d.id: {p.id for p in d.passages} for d in docs}, "complete"), "passageIds": None}

    scores = _bm25(docs, terms(question))
    seen_text: set[str] = set()
    chosen: dict[str, set[str]] = {d.id: set() for d in docs}
    used = 0

    def take(p: PromptPassage, doc_id: str, limit: int) -> bool:
        nonlocal used
        key = normalise(p.text)
        if p.id in chosen[doc_id] or key in seen_text:
            return False
        c = passage_cost(p)
        if used + c > limit:
            return False
        chosen[doc_id].add(p.id)
        seen_text.add(key)
        used += c
        return True

    rank = lambda d: sorted(d.passages, key=lambda p: (-scores.get(p.id, 0.0), int(p.id.rsplit("-", 1)[-1]) if p.id.rsplit("-", 1)[-1].isdigit() else 0))  # noqa: E731
    share = int(token_budget * BALANCED_SHARE / max(len(docs), 1))
    for d in docs:  # every document is represented by its single most relevant passage that fits
        for p in rank(d):
            if take(p, d.id, token_budget):
                break
    for d in docs:  # balanced floor: then each document's next most relevant passages, up to an equal share
        floor = used + max(share - sum(passage_cost(p) for p in d.passages if p.id in chosen[d.id]), 0)
        for p in rank(d):
            take(p, d.id, min(floor, token_budget))
    # Most relevant passages anywhere; equal scores alternate between documents (rank within its document breaks ties).
    pool = []
    for d in docs:
        for r, p in enumerate(rank(d)):
            pool.append((scores.get(p.id, 0.0), r, d.id, p))
    pool.sort(key=lambda x: (-x[0], x[1]))
    spent = {d.id: sum(passage_cost(p) for p in d.passages if p.id in chosen[d.id]) for d in docs}
    cap = int(token_budget * MAX_DOCUMENT_SHARE)
    for capped in (True, False):  # first no document beyond its cap; then, if budget is left, relevance alone
        for s, _, doc_id, p in pool:
            if s <= 0:
                break
            if capped and spent[doc_id] + passage_cost(p) > cap:
                continue
            if take(p, doc_id, token_budget):
                spent[doc_id] += passage_cost(p)
    for _, _, doc_id, p in sorted(pool, key=lambda x: (x[1], x[2])):  # spare budget, alternating between documents: (context such as dates and definitions)
        if used >= token_budget:
            break
        take(p, doc_id, token_budget)

    selected = [
        PromptDocument(id=d.id, title=d.title, filename=d.filename, type=d.type, date=d.date, publisher=d.publisher,
                       passages=[p for p in d.passages if p.id in chosen[d.id]])
        for d in docs if chosen[d.id]
    ]
    report = coverage(docs, chosen, "focused", scores)
    ids = sorted(pid for s in chosen.values() for pid in s)
    report["passageIds"] = ids
    report["selectionHash"] = hashlib.sha256("|".join(ids).encode()).hexdigest()[:16]
    report["queryTerms"] = sorted(set(terms(question)))[:30]
    return selected, report


def restrict(docs: list[PromptDocument], passage_ids: list[str] | None) -> list[PromptDocument]:
    """The documents as the model saw them in a focused run (for local re-checks of a saved response)."""
    if not passage_ids:
        return docs
    keep = set(passage_ids)
    return [
        PromptDocument(id=d.id, title=d.title, filename=d.filename, type=d.type, date=d.date, publisher=d.publisher,
                       passages=[p for p in d.passages if p.id in keep])
        for d in docs if any(p.id in keep for p in d.passages)
    ]
