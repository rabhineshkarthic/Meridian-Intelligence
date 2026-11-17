"""Document validation and text extraction.

Produces passages: paragraph-sized spans of the original text with a page and/or
section reference. Passage text is stored verbatim (after whitespace normalisation)
and is exactly what the model sees, so quotations can be checked against it.
Nothing is generated here: if text cannot be extracted, the document is flagged.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePath

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md", ".markdown": "md"}
MAX_PDF_PAGES = 600
MAX_DOCX_UNCOMPRESSED = 200 * 1024 * 1024
TARGET_PASSAGE = 450
MAX_PASSAGE = 1000
MIN_PAGE_CHARS = 25


class ExtractionError(ValueError):
    """Raised for files that must be rejected outright (wrong type, corrupt, encrypted)."""


@dataclass
class RawPassage:
    text: str
    page: int | None = None
    section: str | None = None
    para: int | None = None

    @property
    def location(self) -> str:
        parts: list[str] = []
        if self.page is not None:
            parts.append(f"p. {self.page}")
        if self.section:
            parts.append(f"§ {self.section[:80]}")
        if self.page is None and self.para is not None:
            parts.append(f"¶ {self.para}")
        return " · ".join(parts) or "—"


@dataclass
class Extracted:
    kind: str
    title: str
    passages: list[RawPassage]
    pages: int = 0
    date: str = ""
    status: str = "Processed"  # Processed | Partial | Unreadable
    warnings: list[str] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return sum(len(p.text) for p in self.passages)


def safe_filename(name: str) -> str:
    """Display-only filename: strips any directory components and control characters."""
    base = PurePath(name.replace("\\", "/")).name
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return base[:180] or "document"


def detect_kind(filename: str) -> str:
    ext = PurePath(filename.lower()).suffix
    if ext not in ALLOWED_EXTENSIONS:
        raise ExtractionError(f"Unsupported file type '{ext or 'none'}'. Upload PDF, DOCX, TXT or Markdown.")
    return ALLOWED_EXTENSIONS[ext]


_ws = re.compile(r"[ \t  -​　]+")


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"-\n(?=[a-z])", "", text)  # de-hyphenate line-wrapped words
    text = re.sub(r"\s*\n\s*", " ", text)
    return _ws.sub(" ", text).strip()


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_PASSAGE:
        return [text]
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])", text)
    out: list[str] = []
    buf = ""
    for s in sentences:
        while len(s) > MAX_PASSAGE:  # pathological sentence with no boundary
            if buf:
                out.append(buf)
                buf = ""
            out.append(s[:MAX_PASSAGE])
            s = s[MAX_PASSAGE:]
        if buf and len(buf) + len(s) + 1 > TARGET_PASSAGE:
            out.append(buf)
            buf = s
        else:
            buf = f"{buf} {s}".strip()
    if buf:
        out.append(buf)
    return out


def _merge(paras: list[RawPassage]) -> list[RawPassage]:
    """Merge short adjacent paragraphs that share a page and section into passage-sized units."""
    out: list[RawPassage] = []
    for p in paras:
        for chunk in _split_long(p.text):
            q = RawPassage(chunk, p.page, p.section, p.para)
            last = out[-1] if out else None
            if (
                last
                and last.page == q.page
                and last.section == q.section
                and len(last.text) < TARGET_PASSAGE
                and len(last.text) + len(q.text) + 1 <= MAX_PASSAGE
            ):
                last.text = f"{last.text} {q.text}"
            else:
                out.append(q)
    return out


def table_passages(header: list[str], rows: list[list[str]], number: int, page: int | None = None, section: str | None = None,
                   para_start: int = 0) -> list[RawPassage]:
    """A table as citable passages that keep its structure: the column headers (where periods and units are stated) once at the
    start of every passage, then one "Row:" per table row with its cells in column order. Rows are never split across passages."""
    head = [clean(h) or f"Column {i + 1}" for i, h in enumerate(header)]
    lead = f"Table {number} columns: {' | '.join(head)}."
    out: list[RawPassage] = []
    buf = lead
    n = para_start
    for r in rows:
        cells = [clean(c or "") for c in r]
        if not any(cells) or cells == head:
            continue
        row = f"Row: {' | '.join(c or '—' for c in cells)}."
        if buf != lead and len(buf) + len(row) + 1 > MAX_PASSAGE:
            n += 1
            out.append(RawPassage(buf, page=page, section=section or f"Table {number}", para=n))
            buf = lead
        buf = f"{buf} {row}"
    if buf != lead:
        n += 1
        out.append(RawPassage(buf, page=page, section=section or f"Table {number}", para=n))
    return out


def _pdf_tables(page) -> tuple[list[tuple[list[str], list[list[str]]]], list[tuple[float, float, float, float]]]:
    """Tables on a page as (header, rows), rebuilt from the page's own words so every number stays exactly as printed.

    PyMuPDF's table finder only locates the table area: its cell text can split or reorder characters ("1188 ," for
    "1,188"), so it is not used. Within the area, words on one line form a row and a visible horizontal gap starts a new
    cell. Leading lines without figures form the header (where periods and units are stated). A table that cannot be
    rebuilt cleanly is left to plain text extraction. Any failure means no tables."""
    try:
        found = page.find_tables()
        words = page.get_text("words", sort=True)
    except Exception:  # noqa: BLE001 - table detection is best effort; plain text extraction still runs
        return [], []
    tables, areas = [], []
    for t in found.tables:
        area = tuple(t.bbox)
        inside = [w for w in words if _inside(w, area)]
        if not inside:
            continue
        lines: list[list] = []
        for w in sorted(inside, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
            mid = (w[1] + w[3]) / 2
            if lines and abs(((lines[-1][0][1] + lines[-1][0][3]) / 2) - mid) <= max(2.0, (w[3] - w[1]) * 0.45):
                lines[-1].append(w)
            else:
                lines.append([w])
        grid: list[list[str]] = []
        for ln in lines:
            ln.sort(key=lambda w: w[0])
            height = max(w[3] - w[1] for w in ln)
            cells, cur, prev = [], [ln[0][4]], ln[0]
            for w in ln[1:]:
                if w[0] - prev[2] > max(4.0, height * 0.8):  # a visible gap: next cell
                    cells.append(" ".join(cur))
                    cur = []
                cur.append(w[4])
                prev = w
            cells.append(" ".join(cur))
            merged: list[str] = []
            for c in cells:  # a currency sign printed in its own column belongs to the figure after it
                if merged and merged[-1] in ("$", "€", "£", "¥"):
                    merged[-1] = f"{merged[-1]}{c}"
                else:
                    merged.append(c)
            grid.append(merged)
        numeric = lambda c: bool(re.search(r"\d", c)) and not re.fullmatch(r"(Q[1-4]|H[12]|FY)?\s*'?\d{2,4}\s*(Q[1-4])?", c.strip())  # noqa: E731
        first_data = next((i for i, r in enumerate(grid) if sum(numeric(c) for c in r[1:]) >= max(1, (len(r) - 1) // 2)), None)
        if first_data is None or len(grid) - first_data < 2:
            continue
        header_lines = grid[:first_data][-3:]
        body = grid[first_data:]
        width = max(len(r) for r in body)
        if width < 2:
            continue
        head = header_lines[-1] if header_lines else None
        if head is not None and len(head) in (width, width - 1):
            cols = (["Item"] if len(head) == width - 1 else []) + head
            if len(header_lines) > 1:  # group headings above the column headings (e.g. "Q2 Sales", "YTD Sales")
                cols[0] = " ".join(" ".join(h) for h in header_lines[:-1]) + (f" / {cols[0]}" if cols[0] != "Item" else "")
        else:  # headings do not line up with the columns: state them once, as printed
            cols = [" ".join(" ".join(h) for h in header_lines) or "Item"]
        tables.append((cols, body))
        areas.append(area)
    return tables, areas


def _inside(b, area) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return area[0] <= cx <= area[2] and area[1] <= cy <= area[3]


def _pdf_date(raw: str | None) -> str:
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})", raw or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def _plausible_title(t: str | None, filename: str) -> str | None:
    if not t:
        return None
    t = clean(t)
    if len(t) < 4 or t.lower() in {"untitled", "microsoft word", "document"} or t.lower().endswith((".doc", ".docx", ".pdf")):
        return None
    return t[:200]


def extract_pdf(data: bytes, filename: str) -> Extracted:
    import pymupdf

    if not data.startswith(b"%PDF-"):
        raise ExtractionError("File does not look like a PDF (missing %PDF header).")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001 - PyMuPDF raises several types
        raise ExtractionError(f"PDF could not be opened: {e}") from e
    with doc:
        if doc.needs_pass:
            raise ExtractionError("PDF is password-protected. Remove the password and upload again.")
        if doc.page_count > MAX_PDF_PAGES:
            raise ExtractionError(f"PDF has {doc.page_count} pages; the limit is {MAX_PDF_PAGES}.")
        paras: list[RawPassage] = []
        empty_pages: list[int] = []
        image_only: list[int] = []
        table_count = 0
        for i, page in enumerate(doc, start=1):
            tables, areas = _pdf_tables(page)
            blocks = page.get_text("blocks", sort=True)
            page_chars = 0
            for b in blocks:
                if len(b) >= 7 and b[6] != 0:  # image block
                    continue
                if any(_inside(b, a) for a in areas):  # table text is kept with its structure below, not as loose blocks
                    page_chars += len(clean(b[4]))
                    continue
                t = clean(b[4])
                if len(t) < 2:
                    continue
                page_chars += len(t)
                paras.append(RawPassage(t, page=i))
            for header, rows in tables:
                table_count += 1
                paras.extend(table_passages(header, rows, table_count, page=i))
            if page_chars < MIN_PAGE_CHARS:
                empty_pages.append(i)
                if page.get_images():
                    image_only.append(i)
        meta = doc.metadata or {}
        first_line = next((p.text for p in paras if len(p.text) > 8), None)
        title = _plausible_title(meta.get("title"), filename) or (first_line[:140] if first_line else PurePath(filename).stem)
        result = Extracted("pdf", title, _merge(paras), pages=doc.page_count, date=_pdf_date(meta.get("creationDate")))
    if result.date:
        result.warnings.append("Date taken from PDF metadata (creation date). Confirm the publication date.")
    if not result.passages:
        result.status = "Unreadable"
        result.warnings.append(
            "No extractable text. The PDF appears to be scanned or image-only; OCR is not supported, so it is excluded from analysis."
        )
    elif empty_pages:
        result.status = "Partial"
        scanned = f" ({len(image_only)} contain only images, likely scanned)" if image_only else ""
        result.warnings.append(
            f"{len(empty_pages)} of {result.pages} pages had no extractable text{scanned}: pages {_ranges(empty_pages)}."
        )
    return result


def _ranges(nums: list[int]) -> str:
    out: list[str] = []
    start = prev = nums[0]
    for n in nums[1:] + [None]:  # type: ignore[list-item]
        if n is not None and n == prev + 1:
            prev = n
            continue
        out.append(str(start) if start == prev else f"{start}–{prev}")
        if n is not None:
            start = prev = n
    return ", ".join(out[:12]) + (" …" if len(out) > 12 else "")


def extract_docx(data: bytes, filename: str) -> Extracted:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    if not data.startswith(b"PK\x03\x04"):
        raise ExtractionError("File does not look like a DOCX (not a ZIP container).")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            if "word/document.xml" not in names:
                raise ExtractionError("ZIP file is not a Word document (word/document.xml missing).")
            if sum(i.file_size for i in z.infolist()) > MAX_DOCX_UNCOMPRESSED:
                raise ExtractionError("DOCX expands to an unsafe size and was rejected.")
    except zipfile.BadZipFile as e:
        raise ExtractionError("DOCX is corrupt (bad ZIP structure).") from e
    try:
        doc = Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise ExtractionError(f"DOCX could not be parsed: {e}") from e

    paras: list[RawPassage] = []
    section: str | None = None
    title: str | None = _plausible_title(doc.core_properties.title, filename)
    n = 0
    tables = 0
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, doc)
            t = clean(p.text)
            if not t:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            if style.startswith("Heading") or style == "Title":
                section = t[:120]
                if not title and style in ("Title", "Heading 1"):
                    title = t[:200]
                continue
            n += 1
            paras.append(RawPassage(t, section=section, para=n))
        elif tag == "tbl":
            tables += 1
            tbl = Table(child, doc)
            grid: list[list[str]] = []
            for r in tbl.rows:
                cells: list[str] = []
                for c in r.cells:
                    ct = clean(c.text)
                    if ct and (not cells or cells[-1] != ct):  # merged cells repeat
                        cells.append(ct)
                if cells:
                    grid.append(cells)
            if grid:
                header, body = (grid[0], grid[1:]) if len(grid) > 1 else ([f"Column {i + 1}" for i in range(len(grid[0]))], grid)
                rows = table_passages(header, body, tables, section=section or f"Table {tables}", para_start=n)
                n += len(rows)
                paras.extend(rows)
    first = next((p.text for p in paras), None)
    created = doc.core_properties.created
    result = Extracted("docx", title or (first[:140] if first else PurePath(filename).stem), _merge(paras))
    if created and created.year > 2014:  # python-docx's blank template carries a 2013 creation date
        result.date = created.date().isoformat()
        result.warnings.append("Date taken from DOCX metadata (created). Confirm the publication date.")
    if not result.passages:
        result.status = "Unreadable"
        result.warnings.append("No text found in the document body (it may contain only images).")
    return result


def _decode_text(data: bytes) -> str:
    if b"\x00" in data[:8192]:
        raise ExtractionError("File contains binary data and is not a plain-text document.")
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ExtractionError("Text encoding not recognised (expected UTF-8).")


def _markdown_table(lines: list[str]) -> list[list[str]] | None:
    """A Markdown pipe table (header row, | --- | separator, body rows) as a grid, or None."""
    if len(lines) < 3 or not all(ln.strip().startswith("|") for ln in lines):
        return None
    if not re.match(r"^\s*\|?\s*:?-{3,}", lines[1]):
        return None
    split = lambda ln: [c.strip() for c in ln.strip().strip("|").split("|")]  # noqa: E731
    return [split(lines[0])] + [split(ln) for ln in lines[2:]]


def extract_text(data: bytes, filename: str, markdown: bool) -> Extracted:
    raw = _decode_text(data).replace("\r\n", "\n").replace("\r", "\n")
    paras: list[RawPassage] = []
    section: str | None = None
    title: str | None = None
    n = 0
    tables = 0
    for block in re.split(r"\n\s*\n", raw):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        grid = _markdown_table(lines) if markdown else None
        if grid:
            tables += 1
            rows = table_passages(grid[0], grid[1:], tables, section=section, para_start=n)
            n += len(rows)
            paras.extend(rows)
            continue
        buf: list[str] = []
        for ln in lines:
            h = re.match(r"^\s{0,3}(#{1,6})\s+(.*)$", ln) if markdown else None
            if h:
                if buf:
                    n += 1
                    paras.append(RawPassage(clean(" ".join(buf)), section=section, para=n))
                    buf = []
                section = clean(h.group(2)).strip("# ")[:120] or section
                if not title and len(h.group(1)) == 1:
                    title = section
            else:
                buf.append(ln)
        if buf:
            t = clean(" ".join(buf))
            if t:
                n += 1
                paras.append(RawPassage(t, section=section, para=n))
    first = next((clean(ln) for ln in raw.split("\n") if ln.strip()), None)
    kind = "md" if markdown else "txt"
    result = Extracted(kind, title or (first[:120] if first else PurePath(filename).stem), _merge(paras))
    if not result.passages:
        result.status = "Unreadable"
        result.warnings.append("The file is empty.")
    return result


def extract(data: bytes, filename: str) -> Extracted:
    kind = detect_kind(filename)
    if kind == "pdf":
        return extract_pdf(data, filename)
    if kind == "docx":
        return extract_docx(data, filename)
    return extract_text(data, filename, markdown=kind == "md")
