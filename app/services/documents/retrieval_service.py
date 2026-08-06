from uuid import UUID

from sqlalchemy.orm import Session

from app.core.tenant_context import require_current_tenant_id
from app.models.document_chunk import DocumentChunk
from app.services.documents.embedding_service import embed_query


def retrieve_relevant_chunks(
    db: Session, query: str, knowledge_base_ids: list[UUID], top_k: int = 5
) -> list[DocumentChunk]:
    """
    Embed `query` and return the top_k most similar chunks (cosine
    distance) from the given knowledge bases, scoped to the current
    tenant. Returns [] immediately if no knowledge_base_ids are given —
    never searches "all knowledge bases" implicitly.
    """
    tenant_id = require_current_tenant_id()
    if not knowledge_base_ids:
        return []

    query_vector = embed_query(query)

    return (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.tenant_id == tenant_id,
            DocumentChunk.knowledge_base_id.in_(knowledge_base_ids),
        )
        .order_by(DocumentChunk.embedding.cosine_distance(query_vector))
        .limit(top_k)
        .all()
    )
