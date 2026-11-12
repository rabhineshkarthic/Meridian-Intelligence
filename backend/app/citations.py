"""Quotation integrity checks.

A citation is accepted only when its quotation can be found in the extracted text
of the cited document. Matching tolerates typographic differences (curly quotes,
dashes, whitespace, letter case) and "..." elisions, but never paraphrase.

A match proves only that the words appear in the source. It does not prove the
claim is true or that the AI interpreted the passage correctly; that remains a
human review step.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_TRANSLATE = str.maketrans(
    {
        "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
        "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
        "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-",
        " ": " ", " ": " ", " ": " ",
    }
)
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…|\[\.\.\.\]|\[…\])\s*")
MIN_QUOTE_CHARS = 12


def _normalise_with_map(text: str) -> tuple[str, list[int]]:
    """Lower-cased, typographically normalised text plus a map from each output char to its source index."""
    out: list[str] = []
    idx: list[int] = []
    prev_space = True
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKC", ch).translate(_TRANSLATE).lower():
            if c.isspace():
                if prev_space:
                    continue
                c = " "
                prev_space = True
            else:
                prev_space = False
            out.append(c)
            idx.append(i)
    while out and out[-1] == " ":
        out.pop()
        idx.pop()
    return "".join(out), idx


def normalise(text: str) -> str:
    return _normalise_with_map(text)[0]


@dataclass
class Match:
    kind: str  # "exact" | "normalised"
    start: int
    end: int
    source_text: str  # the matched span exactly as it appears in the source


def find_quote(quote: str, passage: str) -> Match | None:
    """Locate `quote` in `passage`. Elided quotes must match segment by segment, in order."""
    quote = quote.strip().strip('"“”\'‘’').strip()
    if len(quote) < MIN_QUOTE_CHARS:
        return None
    if quote in passage:
        s = passage.index(quote)
        return Match("exact", s, s + len(quote), quote)
    norm_p, pmap = _normalise_with_map(passage)
    segments = [normalise(s).strip(" .,;:") for s in _ELLIPSIS.split(quote)]
    segments = [s for s in segments if s]
    if not segments or sum(len(s) for s in segments) < MIN_QUOTE_CHARS:
        return None
    pos = 0
    first_start = last_end = -1
    for seg in segments:
        j = norm_p.find(seg, pos)
        if j < 0:
            return None
        if first_start < 0:
            first_start = j
        last_end = j + len(seg)
        pos = last_end
    start = pmap[first_start]
    end = pmap[last_end - 1] + 1
    return Match("normalised", start, end, passage[start:end])
