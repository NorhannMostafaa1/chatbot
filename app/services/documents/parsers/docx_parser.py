import io

from app.services.documents.parsers.base import ParsedPage, ParsingError


def parse(file_bytes: bytes) -> list[ParsedPage]:
    try:
        import docx
    except ImportError as exc:
        raise ParsingError("python-docx is not installed.") from exc

    try:
        document = docx.Document(io.BytesIO(file_bytes))
    except Exception as exc:
        raise ParsingError(f"Could not open DOCX: {exc}") from exc

    pages: list[ParsedPage] = []
    current_section = None
    buffer: list[str] = []

    def flush():
        if buffer:
            pages.append(ParsedPage(text="\n".join(buffer), page_number=None, section_title=current_section))
            buffer.clear()

    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if style_name.startswith("heading") or style_name == "title":
            flush()
            current_section = text
        else:
            buffer.append(text)
    flush()

    # Tables are common in DOCX and easy to lose entirely if only
    # paragraphs are read — flatten each table into a pseudo-section.
    for t_idx, table in enumerate(document.tables, start=1):
        rows_text = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                rows_text.append(" | ".join(cells))
        if rows_text:
            pages.append(
                ParsedPage(text="\n".join(rows_text), page_number=None, section_title=f"Table {t_idx}")
            )

    return pages
