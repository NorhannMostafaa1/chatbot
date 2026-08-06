from unittest.mock import MagicMock, patch

import pytest

from app.services.documents.embedding_service import EmbeddingError, embed_query, embed_texts


def test_embed_texts_returns_empty_list_for_empty_input():
    assert embed_texts([]) == []


def test_embed_texts_raises_clear_error_without_api_key(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    with pytest.raises(EmbeddingError, match="GEMINI_API_KEY"):
        embed_texts(["some text"])


def _fake_embedding(values):
    fake = MagicMock()
    fake.values = values
    return fake


def test_embed_texts_returns_one_vector_per_input_in_order(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "fake-key-for-test")

    fake_response = MagicMock()
    fake_response.embeddings = [_fake_embedding([0.1, 0.2]), _fake_embedding([0.3, 0.4])]

    with patch("google.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.models.embed_content.return_value = fake_response
        mock_client_cls.return_value = mock_client

        result = embed_texts(["chunk one", "chunk two"])

    assert result == [[0.1, 0.2], [0.3, 0.4]]
    mock_client.models.embed_content.assert_called_once()
    call_kwargs = mock_client.models.embed_content.call_args.kwargs
    assert call_kwargs["contents"] == ["chunk one", "chunk two"]


def test_embed_texts_wraps_api_failures(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "fake-key-for-test")

    with patch("google.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.models.embed_content.side_effect = RuntimeError("quota exceeded")
        mock_client_cls.return_value = mock_client

        with pytest.raises(EmbeddingError, match="quota exceeded"):
            embed_texts(["some text"])


def test_embed_query_returns_single_vector(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "fake-key-for-test")

    fake_response = MagicMock()
    fake_response.embeddings = [_fake_embedding([0.5, 0.6, 0.7])]

    with patch("google.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.models.embed_content.return_value = fake_response
        mock_client_cls.return_value = mock_client

        result = embed_query("what is the total revenue")

    assert result == [0.5, 0.6, 0.7]
