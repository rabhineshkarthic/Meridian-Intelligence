"""Turn a saved public web page (HTML) into a Markdown source document for Meridian Intelligence.

The article's own words are kept unchanged and in order; scripts, styles, navigation, headers, footers and forms are dropped.
Tables become Markdown pipe tables (one row per line, headers first), so Meridian Intelligence keeps every figure with its row label,
period and unit. A header block records the title, publisher, source URL, publication and retrieval dates.

    .venv/bin/python scripts/prepare_web_source.py page.html out.md --title "..." --publisher "..." --url https://... \\
        --published 2026-01-27 [--root article|main|<id or class>]

Nothing is summarised or rewritten: if text cannot be found, the output says so.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
from html.parser import HTMLParser

SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "button", "select", "iframe", "template"}
BLOCK = {"p", "div", "section", "article", "main", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "ul", "ol", "blockquote", "figcaption", "dd", "dt"}
CURRENCY = {"$", "€", "£", "¥"}


def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace(" ", " ")).strip()


class _Page(HTMLParser):
    def __init__(self, root: str | None):
        super().__init__(convert_charrefs=True)
        self.root = root
        self.state = 0 if root else 1  # 0 before the root element, 1 inside, 2 after
        self.depth = 0
        self.skip = 0
        self.out: list[str] = []
        self.table: list[list[str]] | None = None
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.nested = 0

    def _is_root(self, tag: str, attrs: dict) -> bool:
        r = self.root or ""
        return tag == r or attrs.get("id") == r or r in (attrs.get("class") or "").split()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.state == 0:
            if self._is_root(tag, a):
                self.state, self.depth = 1, 1
            return
        if self.state != 1:
            return
        if self.root and tag not in ("br", "img", "hr", "meta", "link", "input"):
            self.depth += 1
        if tag in SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "table":
            if self.table is not None:
                self.nested += 1
                return
            self.table = []
        elif tag == "tr" and self.table is not None and not self.nested:
            self.row = []
        elif tag in ("td", "th") and self.row is not None and not self.nested:
            self.cell = []
        elif tag in BLOCK and self.table is None:
            self.out.append("\n")
            if tag in ("h1", "h2", "h3"):
                self.out.append("## ")
            elif tag == "li":
                self.out.append("- ")

    def handle_endtag(self, tag):
        if self.state != 1:
            return
        if self.root and tag not in ("br", "img", "hr", "meta", "link", "input"):
            self.depth -= 1
            if self.depth <= 0:
                self.state = 2
        if tag in SKIP and self.skip:
            self.skip -= 1
            return
        if self.skip:
            return
        if tag == "table":
            if self.nested:
                self.nested -= 1
                return
            if self.table is not None:
                self.out.append("\n\n" + render_table(self.table) + "\n\n")
            self.table = None
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(_clean("".join(self.cell)))
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            self.table.append(self.row)
            self.row = None
        elif tag in BLOCK and self.table is None:
            self.out.append("\n")

    def handle_data(self, data):
        if self.state != 1 or self.skip:
            return
        if self.table is not None:
            if self.cell is not None:
                self.cell.append(data)
            return
        self.out.append(data)


def _join_parts(cells: list[str]) -> list[str]:
    """Drop spacer cells and rejoin a figure that the page splits across cells ('$', '1,234', ')' or '%')."""
    out: list[str] = []
    for c in cells:
        if not c:
            continue
        if out and out[-1] in CURRENCY:
            out[-1] = f"{out[-1]}{c}"
        elif out and c in (")", "%", ")%", "pts", "ppts") and re.search(r"\d", out[-1]):
            out[-1] = f"{out[-1]}{c}"
        else:
            out.append(c)
    return out


def _has_figure(c: str) -> bool:
    return bool(re.search(r"\d", c)) and not re.fullmatch(r"(Q[1-4]|H[12]|FY)?\s*'?\d{2,4}\s*(Q[1-4])?|\(?[a-z]\)?", c.strip())


def render_table(rows: list[list[str]]) -> str:
    """A Markdown table: leading rows without figures become the header (periods, units); other rows follow, one per line."""
    grid = [r for r in (_join_parts(r) for r in rows) if r]
    if not grid:
        return ""
    first = next((i for i, r in enumerate(grid) if any(_has_figure(c) for c in r[1:])), None)
    if first is None:  # a layout table or a list of labels: keep it as plain lines
        return "\n".join(" | ".join(r) for r in grid)
    head_rows, body = grid[:first], grid[first:]
    width = max(len(r) for r in body)
    head = head_rows[-1] if head_rows else []
    if head and len(head) in (width, width - 1):
        cols = (["Item"] if len(head) == width - 1 else []) + head
        if len(head_rows) > 1:
            cols[0] = " ".join(" ".join(h) for h in head_rows[:-1]) + (f" / {cols[0]}" if cols[0] != "Item" else "")
    else:
        cols = [" ".join(" ".join(h) for h in head_rows) or "Item"]
    esc = lambda c: c.replace("|", "/")  # noqa: E731
    lines = ["| " + " | ".join(esc(c) for c in cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    lines += ["| " + " | ".join(esc(c) for c in r) + " |" for r in body]
    return "\n".join(lines)


def convert(html_text: str, root: str | None) -> str:
    p = _Page(root)
    p.feed(html_text)
    text = "".join(p.out)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n(?:- |## )?\n", "\n\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("html")
    ap.add_argument("out")
    ap.add_argument("--title", required=True)
    ap.add_argument("--publisher", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--published", required=True)
    ap.add_argument("--root", default=None, help="Element holding the article: a tag name (article, main) or an id/class.")
    a = ap.parse_args()
    body = convert(open(a.html, encoding="utf-8", errors="replace").read(), a.root)
    header = (
        f"# {a.title}\n\nPublisher: {a.publisher}\nSource URL: {a.url}\nPublished: {a.published}\nRetrieved: {dt.date.today().isoformat()}\n"
        "Format note: converted from the publisher's HTML page; article text unchanged, tables kept as rows with their column headings "
        "(navigation, scripts and page furniture removed).\n\n---\n\n"
    )
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(header + (body or "(No article text could be extracted from this page.)") + "\n")
    print(a.out, len(body.split()), "words")


if __name__ == "__main__":
    main()
