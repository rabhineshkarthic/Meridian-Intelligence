import io
import zipfile

import pymupdf
import pytest

from app.extraction import ExtractionError, detect_kind, extract, safe_filename
from tests.conftest import SAMPLES


def test_samples_extract_with_locations():
    pdf = extract((SAMPLES / "nordic-heat-pump-review-2025.pdf").read_bytes(), "x.pdf")
    assert pdf.status == "Processed" and pdf.pages == 2
    assert all(p.page in (1, 2) for p in pdf.passages)
    assert any("grew 12% in 2024" in p.text for p in pdf.passages)

    docx = extract((SAMPLES / "thermira-q4-2024-call-notes.docx").read_bytes(), "x.docx")
    assert docx.title.startswith("Thermira Q4 2024")
    assert any(p.section == "Competition" and "parity" in p.text for p in docx.passages)
    assert any("Gross margin | 34% | 31%" in p.text for p in docx.passages), "table rows are extracted"

    md = extract((SAMPLES / "german-homeowner-survey-2025.md").read_bytes(), "x.md")
    assert md.title == "German Homeowner Heat Pump Survey 2025"
    assert {p.section for p in md.passages} >= {"Demand", "Barriers", "Brands"}


def test_extraction_is_deterministic():
    data = (SAMPLES / "nordic-heat-pump-review-2025.pdf").read_bytes()
    a, b = extract(data, "a.pdf"), extract(data, "b.pdf")
    assert [p.text for p in a.passages] == [p.text for p in b.passages]


def test_scanned_pdf_is_flagged_not_processed():
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), False)
    pix.clear_with(200)
    page.insert_image(pymupdf.Rect(50, 50, 300, 300), pixmap=pix)
    ex = extract(doc.tobytes(), "scan.pdf")
    assert ex.status == "Unreadable"
    assert ex.passages == []
    assert any("scanned" in w for w in ex.warnings)


def test_partially_scanned_pdf_reports_pages():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "A page with enough extractable text to count as readable content.")
    doc.new_page()
    ex = extract(doc.tobytes(), "mixed.pdf")
    assert ex.status == "Partial"
    assert "pages 2" in ex.warnings[-1]


def test_encrypted_pdf_rejected():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "secret")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
    with pytest.raises(ExtractionError, match="password"):
        extract(data, "locked.pdf")


@pytest.mark.parametrize(
    "name,data,msg",
    [
        ("fake.pdf", b"MZ\x90\x00 not a pdf", "PDF"),
        ("fake.docx", b"plain text pretending", "DOCX"),
        ("binary.txt", b"abc\x00\x01\x02", "binary"),
        ("tool.exe", b"MZ", "Unsupported"),
        ("noext", b"hello", "Unsupported"),
    ],
)
def test_invalid_files_rejected(name, data, msg):
    with pytest.raises(ExtractionError, match=msg):
        extract(data, name)


def test_zip_that_is_not_word_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hello.txt", "hi")
    with pytest.raises(ExtractionError, match="not a Word document"):
        extract(buf.getvalue(), "x.docx")


def test_filenames_cannot_traverse_paths():
    assert safe_filename("../../etc/passwd.txt") == "passwd.txt"
    assert safe_filename("..\\..\\windows\\evil.md") == "evil.md"
    assert safe_filename("a\x00b\n.pdf") == "ab.pdf"
    assert detect_kind("REPORT.PDF") == "pdf"


def test_empty_text_file_is_unreadable():
    ex = extract(b"   \n\n  ", "empty.txt")
    assert ex.status == "Unreadable"
