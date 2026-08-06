from app.services.documents.parsers import csv_parser, docx_parser, pdf_parser, txt_parser, xlsx_parser
from app.services.documents.parsers.base import ParsedPage, ParsingError

_PARSERS = {
    ".pdf": pdf_parser.parse,
    ".docx": docx_parser.parse,
    ".xlsx": xlsx_parser.parse,
    ".csv": csv_parser.parse,
    ".txt": txt_parser.parse,
}


class UnsupportedFileTypeError(ParsingError):
    pass


def parse_file(extension: str, file_bytes: bytes) -> list[ParsedPage]:
    parser = _PARSERS.get(extension.lower())
    if parser is None:
        raise UnsupportedFileTypeError(
            f"'{extension}' is not a supported file type. Supported: {', '.join(sorted(_PARSERS))}."
        )
    return parser(file_bytes)
