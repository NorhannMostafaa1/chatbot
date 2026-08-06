from app.services.documents.parsers.base import ParsedPage, ParsingError


def parse(file_bytes: bytes) -> list[ParsedPage]:
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = file_bytes.decode("latin-1")
        except Exception as exc:
            raise ParsingError(f"Could not decode text file: {exc}") from exc

    if not text.strip():
        return []
    return [ParsedPage(text=text, page_number=None, section_title=None)]
