from app.services.documents.chunking_service import chunk_pages
from app.services.documents.parsers.base import ParsedPage


def test_short_page_becomes_one_chunk():
    pages = [ParsedPage(text="just a few words here", page_number=1)]
    chunks = chunk_pages(pages, chunk_size_tokens=50, overlap_tokens=5)
    assert len(chunks) == 1
    assert chunks[0].content == "just a few words here"
    assert chunks[0].page_number == 1
    assert chunks[0].chunk_index == 0


def test_long_page_splits_into_multiple_chunks():
    words = [f"word{i}" for i in range(100)]
    pages = [ParsedPage(text=" ".join(words), page_number=1)]
    chunks = chunk_pages(pages, chunk_size_tokens=20, overlap_tokens=5)
    assert len(chunks) > 1
    for c in chunks:
        assert c.token_count <= 20


def test_chunk_indices_are_sequential_across_pages():
    pages = [
        ParsedPage(text="page one content here", page_number=1),
        ParsedPage(text="page two content here", page_number=2),
    ]
    chunks = chunk_pages(pages, chunk_size_tokens=50, overlap_tokens=5)
    indices = [c.chunk_index for c in chunks]
    assert indices == list(range(len(chunks)))


def test_page_number_and_section_title_are_preserved():
    pages = [ParsedPage(text="some content", page_number=3, section_title="Chapter 2")]
    chunks = chunk_pages(pages, chunk_size_tokens=50, overlap_tokens=5)
    assert chunks[0].page_number == 3
    assert chunks[0].section_title == "Chapter 2"


def test_overlap_actually_repeats_words_between_chunks():
    words = [f"w{i}" for i in range(30)]
    pages = [ParsedPage(text=" ".join(words), page_number=1)]
    chunks = chunk_pages(pages, chunk_size_tokens=10, overlap_tokens=3)
    assert len(chunks) >= 2
    first_words = chunks[0].content.split()
    second_words = chunks[1].content.split()
    overlap = set(first_words[-3:]) & set(second_words[:3])
    assert len(overlap) > 0


def test_empty_page_produces_no_chunks():
    pages = [ParsedPage(text="   ", page_number=1)]
    chunks = chunk_pages(pages)
    assert chunks == []


def test_empty_page_list_produces_no_chunks():
    assert chunk_pages([]) == []


def test_excessive_overlap_is_defended_against():
    # overlap >= chunk_size would infinite-loop without the defensive clamp
    words = [f"w{i}" for i in range(20)]
    pages = [ParsedPage(text=" ".join(words), page_number=1)]
    chunks = chunk_pages(pages, chunk_size_tokens=5, overlap_tokens=10)
    assert len(chunks) > 0  # completes without hanging
