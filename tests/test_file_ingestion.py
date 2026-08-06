import hashlib
import os
import random
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.models import DocumentChunk, File, User


def _fake_vector(text: str, dim: int = 1024) -> list[float]:
    """Deterministic pseudo-embedding: the same text always produces the
    same vector, and different text produces a different one, so cosine
    similarity ranking in tests is predictable rather than random."""
    seed = int(hashlib.sha256(text.encode()).hexdigest(), 16) % (2**32)
    rng = random.Random(seed)
    return [rng.uniform(-1, 1) for _ in range(dim)]


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch):
    def fake_embed_texts(texts):
        return [_fake_vector(t) for t in texts]

    def fake_embed_query(text):
        return _fake_vector(text)

    monkeypatch.setattr("app.services.documents.document_processor.embed_texts", fake_embed_texts)
    monkeypatch.setattr("app.services.documents.retrieval_service.embed_query", fake_embed_query)


@pytest.fixture()
def temp_storage(monkeypatch, tmp_path):
    from app.core.config import settings

    monkeypatch.setattr(settings, "LOCAL_STORAGE_PATH", str(tmp_path))
    return tmp_path


@pytest.fixture()
def client(db, temp_storage):
    from app.api.dependencies import get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def user(db, tenant):
    u = User(
        id=uuid.uuid4(), tenant_id=tenant.id, email="member@acme.com",
        password_hash=get_password_hash("memberpass123"), status="active",
    )
    db.add(u)
    db.flush()
    return u


def _auth_headers(u):
    token = create_access_token(subject=u.id)
    return {"Authorization": f"Bearer {token}"}


def _create_kb(client, user, name="docs"):
    resp = client.post("/api/knowledge-bases", json={"name": name}, headers=_auth_headers(user))
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_upload_to_knowledge_base_is_parsed_chunked_and_embedded(client, user):
    kb_id = _create_kb(client, user)
    content = b"Alexandria is a coastal city in Egypt. It was founded by Alexander the Great."
    files = {"file": ("notes.txt", content, "text/plain")}

    resp = client.post(f"/api/knowledge-bases/{kb_id}/files", files=files, headers=_auth_headers(user))
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["processing_status"] == "completed"
    assert body["extracted_text_length"] == len(content.decode())


def test_uploaded_chunks_have_real_embeddings_stored(client, user, db):
    kb_id = _create_kb(client, user)
    files = {"file": ("notes.txt", b"Some content about revenue and orders for Q3.", "text/plain")}
    resp = client.post(f"/api/knowledge-bases/{kb_id}/files", files=files, headers=_auth_headers(user))
    file_id = resp.json()["id"]

    chunks = db.query(DocumentChunk).filter(DocumentChunk.file_id == uuid.UUID(file_id)).all()
    assert len(chunks) >= 1
    for c in chunks:
        assert c.embedding is not None
        assert len(c.embedding) == 1024


def test_upload_without_knowledge_base_stays_pending_and_unprocessed(client, user, db):
    files = {"file": ("notes.txt", b"standalone content, not attached to any KB", "text/plain")}
    resp = client.post("/api/files/upload", files=files, headers=_auth_headers(user))
    assert resp.status_code == 201
    body = resp.json()
    assert body["processing_status"] == "pending"

    chunks = db.query(DocumentChunk).filter(DocumentChunk.file_id == uuid.UUID(body["id"])).count()
    assert chunks == 0


def test_upload_with_knowledge_base_id_via_files_endpoint_processes_immediately(client, user):
    kb_id = _create_kb(client, user)
    files = {"file": ("notes.txt", b"attached content here for processing", "text/plain")}
    resp = client.post("/api/files/upload", data={"knowledge_base_id": kb_id}, files=files, headers=_auth_headers(user))
    assert resp.status_code == 201
    assert resp.json()["processing_status"] == "completed"


def test_reprocess_replaces_chunks_not_duplicates(client, user, db):
    kb_id = _create_kb(client, user)
    files = {"file": ("notes.txt", b"reprocess me please with enough words to matter", "text/plain")}
    resp = client.post(f"/api/knowledge-bases/{kb_id}/files", files=files, headers=_auth_headers(user))
    file_id = resp.json()["id"]

    first_count = db.query(DocumentChunk).filter(DocumentChunk.file_id == uuid.UUID(file_id)).count()

    resp2 = client.post(f"/api/files/{file_id}/reprocess", headers=_auth_headers(user))
    assert resp2.status_code == 200
    assert resp2.json()["processing_status"] == "completed"

    second_count = db.query(DocumentChunk).filter(DocumentChunk.file_id == uuid.UUID(file_id)).count()
    assert second_count == first_count  # not doubled


def test_delete_file_cascades_chunks_and_removes_disk_file(client, user, db, temp_storage):
    kb_id = _create_kb(client, user)
    files = {"file": ("notes.txt", b"delete this file and its chunks please", "text/plain")}
    resp = client.post(f"/api/knowledge-bases/{kb_id}/files", files=files, headers=_auth_headers(user))
    file_id = resp.json()["id"]

    file_row = db.query(File).filter(File.id == uuid.UUID(file_id)).first()
    stored_path = file_row.storage_path
    assert os.path.exists(stored_path)  # really was written to disk

    resp = client.delete(f"/api/files/{file_id}", headers=_auth_headers(user))
    assert resp.status_code == 204

    assert db.query(DocumentChunk).filter(DocumentChunk.file_id == uuid.UUID(file_id)).count() == 0
    assert not os.path.exists(stored_path)  # really removed from disk


def test_unsupported_file_type_is_rejected(client, user):
    files = {"file": ("virus.exe", b"MZ\x90\x00", "application/octet-stream")}
    resp = client.post("/api/files/upload", files=files, headers=_auth_headers(user))
    assert resp.status_code == 400


def test_file_exceeding_size_limit_is_rejected(client, user, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 0)  # force any upload to exceed the limit
    files = {"file": ("notes.txt", b"just a little bit of content", "text/plain")}
    resp = client.post("/api/files/upload", files=files, headers=_auth_headers(user))
    assert resp.status_code == 400


def test_knowledge_bases_are_tenant_isolated(client, user, db):
    _create_kb(client, user)

    from app.models import Tenant

    other_tenant = Tenant(id=uuid.uuid4(), name="Other Co", code=f"other-{uuid.uuid4().hex[:8]}")
    db.add(other_tenant)
    db.flush()
    other_user = User(
        id=uuid.uuid4(), tenant_id=other_tenant.id, email="member@other.com",
        password_hash=get_password_hash("whatever123"), status="active",
    )
    db.add(other_user)
    db.flush()

    resp = client.get("/api/knowledge-bases", headers=_auth_headers(other_user))
    assert resp.json() == []


def test_retrieval_ranks_by_real_cosine_similarity(client, user, db):
    """The core RAG guarantee: given a query, the chunk whose embedding is
    closest to the query embedding comes back first — using our
    deterministic fake embeddings, "closest" means literally the same
    text, so we can assert an exact expected winner."""
    kb_id = _create_kb(client, user)

    target_text = "the quarterly revenue report shows strong growth"
    decoy_texts = [
        "instructions for assembling a bookshelf",
        "a recipe for chocolate chip cookies",
    ]
    for i, text in enumerate([target_text] + decoy_texts):
        files = {"file": (f"doc{i}.txt", text.encode(), "text/plain")}
        resp = client.post(f"/api/knowledge-bases/{kb_id}/files", files=files, headers=_auth_headers(user))
        assert resp.status_code == 201

    from app.core.tenant_context import set_current_tenant_id
    from app.services.documents.retrieval_service import retrieve_relevant_chunks

    set_current_tenant_id(user.tenant_id)
    results = retrieve_relevant_chunks(db, query=target_text, knowledge_base_ids=[uuid.UUID(kb_id)], top_k=3)

    assert len(results) == 3
    assert target_text in results[0].content  # the identical text is the closest match


def test_retrieval_returns_nothing_for_no_knowledge_bases(db, tenant):
    from app.core.tenant_context import set_current_tenant_id
    from app.services.documents.retrieval_service import retrieve_relevant_chunks

    set_current_tenant_id(tenant.id)
    assert retrieve_relevant_chunks(db, query="anything", knowledge_base_ids=[]) == []
