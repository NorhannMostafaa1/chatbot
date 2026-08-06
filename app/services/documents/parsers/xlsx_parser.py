import io

from app.services.documents.parsers.base import ParsedPage, ParsingError


def parse(file_bytes: bytes) -> list[ParsedPage]:
    try:
        import openpyxl
    except ImportError as exc:
        raise ParsingError("openpyxl is not installed.") from exc

    try:
        workbook = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    except Exception as exc:
        raise ParsingError(f"Could not open XLSX: {exc}") from exc

    pages: list[ParsedPage] = []
    for sheet in workbook.worksheets:
        rows_text = []
        header = None
        for row in sheet.iter_rows(values_only=True):
            values = ["" if v is None else str(v) for v in row]
            if not any(v.strip() for v in values):
                continue
            if header is None:
                header = values
                rows_text.append(" | ".join(values))
            else:
                # Repeat the header context on each row so a chunk boundary
                # mid-table still carries enough context to be useful.
                pairs = [f"{h}: {v}" for h, v in zip(header, values) if v]
                rows_text.append("; ".join(pairs) if pairs else " | ".join(values))
        if rows_text:
            pages.append(ParsedPage(text="\n".join(rows_text), page_number=None, section_title=sheet.title))
    return pages
