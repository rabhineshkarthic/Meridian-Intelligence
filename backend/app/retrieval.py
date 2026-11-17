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


_TERMS: dict[str, tuple[str, ...]] = {}


def terms(text: str) -> list[str]:
    """Lower-cased content words with a light plural fold. Cached per text: a planner scores the same passages for
    several modules, and tokenising was most of its run time on large collections."""
    hit = _TERMS.get(text)
    if hit is None:
        out = []
        for w in _WORD.findall(text.lower()):
            if w in STOPWORDS or len(w) < 2:
                continue
            out.append(_stem(w))
        hit = tuple(out)
        if len(_TERMS) > 400_000:
            _TERMS.clear()
        _TERMS[text] = hit
    return list(hit)


def _stem(w: str) -> str:
    """Light suffix folding so "launched", "launches" and "launch" match (and "pricing"/"priced"/"price"). Numbers and
    short words are kept as they are."""
    if len(w) <= 4 or w[0].isdigit():
        return w
    for suf, keep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 4 and not w.endswith("ss"):
            w = w[: len(w) - len(suf)] + keep
            break
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


_KEYS: dict[str, str] = {}
_SHINGLES: dict[str, frozenset] = {}
_NONWORD = re.compile(r"[^a-z0-9%$€£.]+")
NEAR_DUPLICATE = 0.8  # word 5-gram Jaccard similarity at or above which a passage repeats one already selected


def dedup_key(text: str) -> str:
    """Cheap exact-duplicate key (case, spacing and punctuation folded). Used only to avoid sending repeated text."""
    k = _KEYS.get(text)
    if k is None:
        k = _NONWORD.sub(" ", text.lower()).strip()
        if len(_KEYS) > 400_000:
            _KEYS.clear()
        _KEYS[text] = k
    return k


def shingles(text: str, n: int = 5) -> frozenset:
    sh = _SHINGLES.get(text)
    if sh is None:
        w = dedup_key(text).split()
        sh = frozenset(hash(" ".join(w[i:i + n])) for i in range(max(len(w) - n + 1, 1))) if w else frozenset()
        if len(_SHINGLES) > 400_000:
            _SHINGLES.clear()
        _SHINGLES[text] = sh
    return sh


def doc_sketch(texts: list[str], k: int = 256) -> frozenset:
    """Bottom-k sketch of a document's word 5-grams: two documents' sketches estimate how much wording they share."""
    hs: set[int] = set()
    for t in texts:
        hs |= shingles(t)
    return frozenset(sorted(hs)[:k])


def sketch_similarity(a: frozenset, b: frozenset, k: int = 256) -> float:
    if not a or not b:
        return 0.0
    union = sorted(a | b)[:k]
    return sum(1 for h in union if h in a and h in b) / len(union)


class _Seen:
    """Selected text so far: exact keys and an inverted shingle index for near-duplicate checks."""

    def __init__(self) -> None:
        self.keys: set[str] = set()
        self.by_shingle: dict[int, list[frozenset]] = {}

    def repeats(self, text: str) -> bool:
        if dedup_key(text) in self.keys:
            return True
        sh = shingles(text)
        if len(sh) < 4:
            return False
        cands: dict[int, frozenset] = {}
        for h in list(sh)[:40]:
            for other in self.by_shingle.get(h, ()):
                cands[id(other)] = other
        return any(len(sh & o) / len(sh | o) >= NEAR_DUPLICATE for o in cands.values())

    def similar(self, text: str, threshold: float) -> bool:
        sh = shingles(text)
        if len(sh) < 4:
            return False
        cands: dict[int, frozenset] = {}
        for h in list(sh)[:40]:
            for other in self.by_shingle.get(h, ()):
                cands[id(other)] = other
        return any(len(sh & o) / len(sh | o) >= threshold for o in cands.values())

    def add(self, text: str) -> None:
        self.keys.add(dedup_key(text))
        sh = shingles(text)
        for h in sh:
            self.by_shingle.setdefault(h, []).append(sh)


def words(text: str) -> int:
    return len(text.split())


def passage_cost(p: PromptPassage) -> int:
    return budget.estimate_tokens(p.text) + PASSAGE_MARKUP_TOKENS


_STATS: dict[tuple, tuple] = {}


def _stats(docs: list[PromptDocument]) -> tuple[dict[str, Counter], dict[str, int], Counter, float]:
    """Term frequencies, lengths and document frequencies for a passage collection, cached for repeated scoring."""
    key = tuple((d.id, len(d.passages), hash(d.passages[0].text) if d.passages else 0, hash(d.passages[-1].text) if d.passages else 0,
                 sum(len(p.text) for p in d.passages)) for d in docs)
    hit = _STATS.get(key)
    if hit is None:
        tfs: dict[str, Counter] = {}
        lengths: dict[str, int] = {}
        df: Counter = Counter()
        for d in docs:
            for p in d.passages:
                t = terms(p.text)
                c = Counter(t)
                tfs[p.id] = c
                lengths[p.id] = len(t) or 1
                df.update(c.keys())
        avg = (sum(lengths.values()) / len(lengths)) if lengths else 1.0
        hit = (tfs, lengths, df, avg)
        if len(_STATS) > 16:
            _STATS.clear()
        _STATS[key] = hit
    return hit


def _bm25(docs: list[PromptDocument], query: list[str], k1: float = 1.2, b: float = 0.75) -> dict[str, float]:
    tfs, lengths, df, avg = _stats(docs)
    n = len(tfs) or 1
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
    seen = _Seen()
    chosen: dict[str, set[str]] = {d.id: set() for d in docs}
    used = 0

    def take(p: PromptPassage, doc_id: str, limit: int) -> bool:
        nonlocal used
        if p.id in chosen[doc_id]:
            return False
        c = passage_cost(p)
        if used + c > limit or seen.repeats(p.text):
            return False
        chosen[doc_id].add(p.id)
        seen.add(p.text)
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


# ── Facet-balanced selection (staged analysis) ────────────────────────────────
#
# The single-pass selection above scores passages against the words of the research question only, so a question about
# "the US EV market" mostly retrieves passages repeating "market", "vehicle" and "electric". Staged analysis instead
# fills the budget topic by topic: each analytical facet (market data, competitors, pricing, regulation, infrastructure,
# consumers, technology and supply, financial results, outlook) gets a share, scored with its own vocabulary plus the
# question; passages naming a company or the project's geography rank higher; boilerplate ranks lower; and no document
# fills more than a set share. Deterministic, local, and every passage is still sent whole with its original ID.

FACETS: dict[str, str] = {
    "market": "sales sold units volume share market quarter quarterly year growth grew decline fell rose record registrations adoption penetration segment demand",
    "competitors": "competitor competition rival brand brands automaker automakers manufacturer lineup model models launch entrant leader leads share ranking",
    "pricing": "price prices pricing affordability affordable cost costs transaction discount discounts incentive incentives lease leasing parity msrp expensive cheaper",
    "regulation": "policy policies regulation regulatory rule rules standard standards emissions credit credits tax subsidy tariff tariffs law act mandate federal state agency rescission repeal",
    "infrastructure": "charging charger chargers station stations port ports network fast public grid nevi infrastructure deployment",
    "consumers": "consumer consumers buyer buyers survey shoppers intent consider consideration preference reluctance barrier barriers range anxiety satisfaction purchase",
    "technology": "battery batteries cell cells lithium lfp nmc chemistry pack kwh supply chain manufacturing plant plants capacity production materials sodium",
    "financial": "revenue revenues ebit margin margins profit profitability loss losses charge charges impairment guidance earnings cash investment",
    "outlook": "outlook forecast forecasts expect expects expected projection projected scenario scenarios future trend trends 2027 2028 2030 2035 slowdown",
}

# Legacy staged analysis only (the default when no company terms are passed); the modular workflow always passes the
# companies it identified, or none, so it has no industry-specific vocabulary.
COMPANY_TERMS = (
    "tesla general motors gm chevrolet cadillac gmc ford lincoln hyundai kia genesis toyota lexus honda acura nissan infiniti rivian lucid "
    "bmw mercedes volkswagen vw audi porsche stellantis jeep dodge chrysler ram volvo polestar subaru mazda byd geely nio xpeng "
    "panasonic catl lg sk samsung"
)
_BOILERPLATE = re.compile(
    r"is omitted from this research excerpt|^Publisher: .*Source URL:|forward-looking statements|safe harbor|all rights reserved|"
    r"^About (?:us|the authors?|this (?:report|survey|study))\b|cookie|privacy policy|subscribe|terms of use|unsubscribe|"
    r"table of contents|^contents\b|this page (?:is )?intentionally left blank",
    re.IGNORECASE,
)


def _expand(vocab: list[str], df: Counter) -> list[str]:
    """Topic terms plus the collection's own word forms that share their first six letters ("regulat" -> regulator,
    regulatory; "compet" -> compete, competitive), at most six per term, so wording variants are not missed."""
    by_prefix: dict[str, list[str]] = {}
    for w in df:
        if len(w) >= 6 and not w[0].isdigit():
            by_prefix.setdefault(w[:6], []).append(w)
    out = list(vocab)
    for v in set(vocab):
        if len(v) >= 6:
            out += sorted((w for w in by_prefix.get(v[:6], ()) if w != v), key=lambda w: -df[w])[:6]
    return out


def _facet_scores(docs: list[PromptDocument], question: str, facets: dict[str, str] | None = None) -> dict[str, dict[str, float]]:
    q = terms(question)
    df = _stats(docs)[2]
    return {f: _bm25(docs, _expand(terms(words_), df) + q) for f, words_ in (facets or FACETS).items()}


# Common short forms of a geography, so "United States" also matches passages that say "U.S." or "US".
GEO_ALIASES = {
    "united states": [r"\bu\.s\.", r"\bus\b", r"\busa\b", r"\bamerican?\b"],
    "united kingdom": [r"\bu\.k\.", r"\buk\b", r"\bbritain\b", r"\bbritish\b"],
    "european union": [r"\beu\b", r"\beurope(?:an)?\b"],
}
TABLE_HEAD = re.compile(r"^(Table \d+) columns: ([^.]*)\.")
RELEVANT_SHARE = 0.2  # a passage is relevant to a facet when it scores at least this share of the facet's best passage
REDUNDANT = 0.5  # in the relevance phase, a passage this similar (word 5-grams) to one already selected waits until the end
_PROPER = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b")
COMPANY_FACETS = ("competitors", "facts")
DIVERSITY_SHARE = 0.35  # share of each facet's budget first spread across independent sources and documents
MAX_GROUP_SHARE = 0.5  # while other organisations have relevant passages, one organisation fills at most this share
TABLE_SIBLINGS = 4  # parts of the same table added when one part is selected


def _geo_pattern(geography: list[str]) -> re.Pattern | None:
    pats = []
    for g in geography:
        g = g.strip().lower()
        if g:
            pats.append(re.escape(g))
            pats += GEO_ALIASES.get(g, [])
    return re.compile("|".join(pats), re.IGNORECASE) if pats else None


def select_facets(docs: list[PromptDocument], question: str, token_budget: int, weights: dict[str, float],
                  geography: list[str] | None = None, max_document_share: float = 0.3, facets: dict[str, str] | None = None,
                  company_terms: str | None = None, groups: dict[str, str | None] | None = None) -> tuple[list[PromptDocument], dict]:
    """Passages for one analysis task within `token_budget`, filled facet by facet according to `weights` (shares of the
    budget, summing to at most 1). For each facet:

    1. diversity: the best relevant passage of each independent organisation, then of each further document, so relevant
       evidence from smaller sources is not crowded out by keyword-heavy or very large documents;
    2. relevance: the most relevant remaining passages, with no document above `max_document_share` and no organisation
       above MAX_GROUP_SHARE of the budget while others still have relevant passages;
    3. tables: when part of a table is selected, its other parts (same header) are added where the budget allows, so a
       multi-company table is not split.

    Exact and near-duplicate text is sent once. The report lists, per facet, what was selected, and the documents with
    relevant passages that did not fit ("unrepresented")."""
    total = sum(passage_cost(p) for d in docs for p in d.passages)
    if total <= token_budget:
        rep = coverage(docs, {d.id: {p.id for p in d.passages} for d in docs}, "complete")
        return docs, {**rep, "passageIds": None, "facets": None, "unrepresented": []}

    facet_scores = _facet_scores(docs, question, facets)
    company = set(terms(COMPANY_TERMS if company_terms is None else company_terms))
    geo = [g for g in (geography or []) if g.strip()]
    geo_re = _geo_pattern(geo)
    geo_scopes = {g.lower() for g in geo}
    group_of = {d.id: (groups or {}).get(d.id) or (d.publisher or d.id) for d in docs}

    boost_cache: dict[str, float] = {}

    def boost(d: PromptDocument, p: PromptPassage) -> float:
        b = boost_cache.get(p.id)
        if b is None:
            b = 1.0
            if company and company & set(terms(p.text)):
                b *= 1.25
            scope = (getattr(d, "scope", "") or "").lower()
            if geo_re and (geo_re.search(p.text) or (scope and any(g in scope or scope in g or (scope == "us" and g == "united states") for g in geo_scopes))):
                b *= 1.3
            if _BOILERPLATE.search(p.text):
                b *= 0.05
            boost_cache[p.id] = b
        return b

    chosen: dict[str, set[str]] = {d.id: set() for d in docs}
    spent = {d.id: 0 for d in docs}
    group_spent: dict[str, int] = {}
    seen = _Seen()
    used = 0
    per_facet: dict[str, dict] = {}
    cap = int(token_budget * max_document_share)
    group_cap = int(token_budget * MAX_GROUP_SHARE)
    by_doc = {d.id: d for d in docs}
    relevant_docs: dict[str, float] = {}

    def take(d: PromptDocument, p: PromptPassage, limit: int, capped: bool) -> bool:
        nonlocal used
        c = passage_cost(p)
        g = group_of[d.id]
        if p.id in chosen[d.id] or used + c > limit:
            return False
        if capped and (spent[d.id] + c > cap or group_spent.get(g, 0) + c > group_cap):
            return False
        if seen.repeats(p.text):
            return False
        chosen[d.id].add(p.id)
        seen.add(p.text)
        spent[d.id] += c
        group_spent[g] = group_spent.get(g, 0) + c
        used += c
        return True

    def complete_table(d: PromptDocument, p: PromptPassage, limit: int) -> None:
        m = TABLE_HEAD.match(p.text)
        if not m:
            return
        added = 0
        for q in d.passages:
            if added >= TABLE_SIBLINGS:
                break
            if q.id != p.id and q.id not in chosen[d.id] and q.text.startswith(m.group(0)) and take(d, q, limit, capped=False):
                added += 1

    for facet, share in sorted(weights.items(), key=lambda x: -x[1]):
        scores = facet_scores.get(facet)
        if not scores or share <= 0:
            continue
        ranked = sorted(((scores[p.id] * boost(d, p), d, p) for d in docs for p in d.passages if scores.get(p.id, 0) > 0), key=lambda x: -x[0])
        if not ranked:
            per_facet[facet] = {"share": share, "passages": 0, "documents": []}
            continue
        if facet in COMPANY_FACETS and company_terms == "":
            # No company list yet (identifying competitors): passages that name organisations are what this task needs.
            ranked = sorted(((sc * (1.3 if _PROPER.search(p.text) else 1.0), d, p) for sc, d, p in ranked), key=lambda x: -x[0])
        floor = ranked[0][0] * RELEVANT_SHARE
        relevant = [x for x in ranked if x[0] >= floor]
        for s_, d, _ in relevant:
            relevant_docs[d.id] = max(relevant_docs.get(d.id, 0.0), s_)
        quota = min(used + int(token_budget * share), token_budget)
        before = {k: set(v) for k, v in chosen.items()}
        # 1. Diversity: one passage per organisation (best first), then one per further document.
        best_per_doc: dict[str, tuple] = {}
        for x in relevant:
            best_per_doc.setdefault(x[1].id, x)
        firsts = sorted(best_per_doc.values(), key=lambda x: -x[0])
        div_limit = min(used + int(token_budget * share * DIVERSITY_SHARE), quota)
        groups_done: set[str] = set()
        for rnd in (0, 1):
            for s_, d, p in firsts:
                if used >= div_limit:
                    break
                g = group_of[d.id]
                if (rnd == 0 and g in groups_done) or (rnd == 1 and chosen[d.id] - before[d.id]):
                    continue
                if take(d, p, div_limit, capped=True):
                    groups_done.add(g)
        # 2. Relevance within the facet's quota, document and organisation caps applied. A passage that largely repeats
        #    one already selected (templated or syndicated wording) waits until distinct passages have been considered.
        waiting = []
        for x in relevant:
            if used >= quota:
                break
            if seen.similar(x[2].text, REDUNDANT):
                waiting.append(x)
                continue
            take(x[1], x[2], quota, capped=True)
        for s_, d, p in waiting:
            if used >= quota:
                break
            take(d, p, quota, capped=True)
        # 3. Table completion for selected table parts.
        for d in docs:
            for pid in sorted(chosen[d.id] - before[d.id]):
                p = next(x for x in d.passages if x.id == pid)
                if TABLE_HEAD.match(p.text):
                    complete_table(d, p, min(quota + int(token_budget * share * 0.15), token_budget))
        got = [pid for k, v in chosen.items() for pid in v - before[k]]
        per_facet[facet] = {"share": share, "passages": len(got),
                            "documents": sorted({pid.rsplit("-", 1)[0] for pid in got}, key=lambda x: int(x[1:]) if x[1:].isdigit() else 0),
                            "relevantDocuments": len(best_per_doc)}
    # Spare budget: best passages across all facets, still respecting the caps first, then relevance alone.
    best = sorted(((max(fs.get(p.id, 0.0) for fs in facet_scores.values()) * boost(d, p), d, p) for d in docs for p in d.passages), key=lambda x: -x[0])
    for capped in (True, False):
        for s_, d, p in best:
            if s_ <= 0 or used >= token_budget:
                break
            take(d, p, token_budget, capped)

    selected = [
        PromptDocument(id=d.id, title=d.title, filename=d.filename, type=d.type, date=d.date, publisher=d.publisher,
                       passages=[p for p in d.passages if p.id in chosen[d.id]], scope=getattr(d, "scope", ""))
        for d in docs if chosen[d.id]
    ]
    report = coverage(docs, chosen, "focused", {pid: max(fs.get(pid, 0.0) for fs in facet_scores.values()) for d in docs for pid in (p.id for p in d.passages)})
    ids = sorted(pid for s_ in chosen.values() for pid in s_)
    report["passageIds"] = ids
    report["selectionHash"] = hashlib.sha256("|".join(ids).encode()).hexdigest()[:16]
    report["queryTerms"] = sorted(set(terms(question)))[:30]
    report["facets"] = per_facet
    report["geography"] = geography or []
    report["unrepresented"] = [{"sourceId": k, "title": by_doc[k].title, "score": round(v, 2)}
                               for k, v in sorted(relevant_docs.items(), key=lambda kv: -kv[1]) if not chosen[k]]
    return selected, report
