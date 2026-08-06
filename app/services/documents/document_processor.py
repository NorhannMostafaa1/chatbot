"""
Orchestrates the full ingestion pipeline for one uploaded file: parse into
pages, split into chunks, embed each chunk, and persist chunks +
embeddings into document_chunks.

Run synchronously from the upload/reprocess routes today — there's no
Celery worker yet (see README > Not yet implemented). For anything larger
than a quick test document this blocks the request for as long as parsing
+ embedding takes; moving this into a Celery task (app/workers/) so
upload returns immediately with processing_status='pending' and the
client polls/streams status is the natural next step once the worker
exists, not a redesign of this function.
"""
import hashlib
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.exceptions import AppError
from app.models.document_chunk import DocumentChunk
from app.models.file import File
from app.repositories import file_repository as repo
from app.services.documents import chunking_service
from app.services.documents.embedding_service import EmbeddingError, embed_texts
from app.services.documents.parsers.registry import ParsingError, parse_file


class DocumentProcessingError(AppError):
    status_code = 422
    error_code = "document_processing_failed"


def process_file(db: Session, file_row: File, file_bytes: bytes) -> dict:
    if file_row.knowledge_base_id is None:
        raise DocumentProcessingError("File must be attached to a knowledge base before processing.")

    file_row.processing_status = "processing"
    repo.save(db, file_row)

    try:
        pages = parse_file(file_row.extension, file_bytes)
    except ParsingError as exc:
        _mark_failed(db, file_row, str(exc))
        raise DocumentProcessingError(str(exc)) from exc

    chunks = chunking_service.chunk_pages(pages)

    # A reprocess should replace, not duplicate, the previous chunk set.
    db.query(DocumentChunk).filter(DocumentChunk.file_id == file_row.id).delete()

    chunks_embedded = 0
    if chunks:
        try:
            vectors = embed_texts([c.content for c in chunks])
        except EmbeddingError as exc:
            _mark_failed(db, file_row, str(exc))
            raise DocumentProcessingError(str(exc)) from exc

        for chunk, vector in zip(chunks, vectors):
            db.add(DocumentChunk(
                tenant_id=file_row.tenant_id,
                knowledge_base_id=file_row.knowledge_base_id,
                file_id=file_row.id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                content_hash=hashlib.sha256(chunk.content.encode()).hexdigest(),
                page_number=chunk.page_number,
                section_title=chunk.section_title,
                token_count=chunk.token_count,
                embedding=vector,
            ))
            chunks_embedded += 1
        db.flush()

    file_row.processing_status = "completed"
    file_row.processing_error = None
    page_numbers = {p.page_number for p in pages if p.page_number is not None}
    file_row.page_count = len(page_numbers) or None
    file_row.extracted_text_length = sum(len(p.text) for p in pages)
    file_row.processed_at = datetime.now(timezone.utc)
    repo.save(db, file_row)

    return {
        "processing_status": file_row.processing_status,
        "pages_parsed": len(pages),
        "chunks_created": len(chunks),
        "chunks_embedded": chunks_embedded,
    }


def _mark_failed(db: Session, file_row: File, error: str) -> None:
    file_row.processing_status = "failed"
    file_row.processing_error = error
    file_row.processed_at = datetime.now(timezone.utc)
    repo.save(db, file_row)
