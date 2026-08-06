import io

import pytest

from app.services.documents.parsers.base import ParsingError
from app.services.documents.parsers import csv_parser, docx_parser, pdf_parser, txt_parser, xlsx_parser
from app.services.documents.parsers.registry import UnsupportedFileTypeError, parse_file


def _make_real_pdf_bytes(pages_text: list[str]) -> bytes:
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import letter

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for text in pages_text:
        c.drawString(72, 700, text)
        c.showPage()
    c.save()
    return buf.getvalue()


def test_pdf_parser_extracts_real_text_per_page():
    pdf_bytes = _make_real_pdf_bytes(["Hello from page one", "Second page content here"])
    pages = pdf_parser.parse(pdf_bytes)
    assert len(pages) == 2
    assert pages[0].page_number == 1
    assert "Hello from page one" in pages[0].text
    assert pages[1].page_number == 2
    assert "Second page content" in pages[1].text


def test_pdf_parser_rejects_garbage_bytes():
    with pytest.raises(ParsingError):
        pdf_parser.parse(b"this is not a pdf at all")


def _make_real_docx_bytes() -> bytes:
    import docx

    document = docx.Document()
    document.add_heading("Introduction", level=1)
    document.add_paragraph("This is the intro paragraph.")
    document.add_heading("Details", level=1)
    document.add_paragraph("This is the details paragraph.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Country"
    table.cell(1, 0).text = "Alice"
    table.cell(1, 1).text = "EG"

    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def test_docx_parser_extracts_sections_and_table():
    docx_bytes = _make_real_docx_bytes()
    pages = docx_parser.parse(docx_bytes)

    section_titles = [p.section_title for p in pages]
    assert "Introduction" in section_titles
    assert "Details" in section_titles

    intro = next(p for p in pages if p.section_title == "Introduction")
    assert "intro paragraph" in intro.text

    table_page = next(p for p in pages if p.section_title and p.section_title.startswith("Table"))
    assert "Alice" in table_page.text and "EG" in table_page.text


def test_docx_parser_rejects_garbage_bytes():
    with pytest.raises(ParsingError):
        docx_parser.parse(b"not a real docx")


def _make_real_xlsx_bytes() -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Customers"
    ws.append(["name", "country"])
    ws.append(["Alice", "EG"])
    ws.append(["Bob", "SA"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xlsx_parser_extracts_rows_with_header_context():
    xlsx_bytes = _make_real_xlsx_bytes()
    pages = xlsx_parser.parse(xlsx_bytes)
    assert len(pages) == 1
    assert pages[0].section_title == "Customers"
    assert "name: Alice" in pages[0].text
    assert "country: EG" in pages[0].text


def test_xlsx_parser_rejects_garbage_bytes():
    with pytest.raises(ParsingError):
        xlsx_parser.parse(b"not a real xlsx")


def test_csv_parser_extracts_rows_with_header_context():
    csv_bytes = b"name,country\nAlice,EG\nBob,SA\n"
    pages = csv_parser.parse(csv_bytes)
    assert len(pages) == 1
    assert "name: Alice" in pages[0].text
    assert "country: EG" in pages[0].text


def test_csv_parser_handles_empty_input():
    assert csv_parser.parse(b"") == []


def test_txt_parser_extracts_plain_text():
    pages = txt_parser.parse(b"Just some plain text content.")
    assert len(pages) == 1
    assert pages[0].text == "Just some plain text content."


def test_txt_parser_handles_empty_input():
    assert txt_parser.parse(b"") == []


def test_registry_dispatches_by_extension():
    pages = parse_file(".txt", b"hello world")
    assert pages[0].text == "hello world"


def test_registry_rejects_unsupported_extension():
    with pytest.raises(UnsupportedFileTypeError):
        parse_file(".exe", b"whatever")
