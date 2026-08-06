"""
Every format-specific parser turns raw file bytes into a flat list of
ParsedPage — text plus enough location metadata (page number, section
title) for later citations ("file.pdf, page 14"). Parsers know nothing
about chunking, embeddings, or storage; they only extract text.
"""
from dataclasses import dataclass
from typing import Protocol


@dataclass
class ParsedPage:
    text: str
    page_number: int | None = None  # 1-indexed; None when the format has no page concept (e.g. CSV)
    section_title: str | None = None


class FileParser(Protocol):
    def parse(self, file_bytes: bytes) -> list[ParsedPage]:
        ...


class ParsingError(Exception):
    pass
