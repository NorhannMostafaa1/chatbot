import io

from app.services.documents.parsers.base import ParsedPage, ParsingError


def parse(file_bytes: bytes) -> list[ParsedPage]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ParsingError("pypdf is not installed.") from exc

    try:
        reader = PdfReader(io.BytesIO(file_bytes))
    except Exception as exc:
        raise ParsingError(f"Could not open PDF: {exc}") from exc

    pages = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            raise ParsingError(f"Could not extract text from page {i}: {exc}") from exc
        if text.strip():
            pages.append(ParsedPage(text=text, page_number=i))
    return pages
