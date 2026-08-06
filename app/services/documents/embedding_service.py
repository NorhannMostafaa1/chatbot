"""
Text embedding generation via the Gemini API's embedding model.

NOTE ON TEST COVERAGE: this module's actual API call is NOT live-tested in
this project (no GEMINI_API_KEY available in this environment). Batching
and error-handling logic is unit-tested with the client call mocked.
"""
from app.core.config import settings


class EmbeddingError(Exception):
    pass


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Embed a batch of text chunks, returning one vector per input text in
    the same order. Requests output_dimensionality matching
    settings.EMBEDDING_DIMENSIONS so the result fits document_chunks.embedding
    (a pgvector column fixed at that width in the schema).
    """
    if not texts:
        return []
    if not settings.GEMINI_API_KEY:
        raise EmbeddingError(
            "GEMINI_API_KEY is not configured. Set it in .env to enable embeddings "
            "(free tier available at https://ai.google.dev)."
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.GEMINI_API_KEY)

    try:
        response = client.models.embed_content(
            model=settings.EMBEDDING_MODEL,
            contents=texts,
            config=types.EmbedContentConfig(output_dimensionality=settings.EMBEDDING_DIMENSIONS),
        )
    except Exception as exc:
        raise EmbeddingError(f"Embedding call failed: {exc}") from exc

    return [list(e.values) for e in response.embeddings]


def embed_query(query: str) -> list[float]:
    """Embed a single search query string (e.g. the user's chat question)."""
    return embed_texts([query])[0]
