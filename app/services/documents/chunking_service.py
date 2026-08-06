"""
Splits ParsedPage text into overlapping chunks sized for embedding.

Token counting here is a simple whitespace-word approximation, not an
exact tokenizer count for any specific model — good enough to size chunks
consistently without adding a heavyweight tokenizer dependency. Documented
as approximate rather than presented as exact.
"""
from dataclasses import dataclass

from app.core.config import settings
from app.services.documents.parsers.base import ParsedPage


@dataclass
class Chunk:
    content: str
    chunk_index: int
    page_number: int | None
    section_title: str | None
    token_count: int


def _approx_token_count(text: str) -> int:
    return len(text.split())


def chunk_pages(
    pages: list[ParsedPage],
    chunk_size_tokens: int | None = None,
    overlap_tokens: int | None = None,
) -> list[Chunk]:
    chunk_size_tokens = chunk_size_tokens or settings.CHUNK_SIZE_TOKENS
    overlap_tokens = overlap_tokens or settings.CHUNK_OVERLAP_TOKENS
    if overlap_tokens >= chunk_size_tokens:
        overlap_tokens = max(0, chunk_size_tokens // 4)  # defensive: never let overlap consume the whole chunk

    chunks: list[Chunk] = []
    index = 0

    for page in pages:
        words = page.text.split()
        if not words:
            continue

        start = 0
        while start < len(words):
            end = min(start + chunk_size_tokens, len(words))
            piece_words = words[start:end]
            content = " ".join(piece_words)
            chunks.append(
                Chunk(
                    content=content,
                    chunk_index=index,
                    page_number=page.page_number,
                    section_title=page.section_title,
                    token_count=len(piece_words),
                )
            )
            index += 1
            if end == len(words):
                break
            start = end - overlap_tokens  # step forward, keeping the overlap window

    return chunks
