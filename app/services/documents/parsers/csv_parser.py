import csv
import io

from app.services.documents.parsers.base import ParsedPage, ParsingError


def parse(file_bytes: bytes) -> list[ParsedPage]:
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = file_bytes.decode("latin-1")
        except Exception as exc:
            raise ParsingError(f"Could not decode CSV as text: {exc}") from exc

    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return []

    header = rows[0]
    lines = [" | ".join(header)]
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        pairs = [f"{h}: {v}" for h, v in zip(header, row) if v]
        lines.append("; ".join(pairs) if pairs else " | ".join(row))

    return [ParsedPage(text="\n".join(lines), page_number=None, section_title=None)]
