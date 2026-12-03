import pytest

from expense.rag.chunking import chunk_document
from expense.rag.documents import load_documents
from expense.rag.retriever import LocalRetriever


@pytest.fixture(scope="module")
def retriever():
    chunks = [c for doc in load_documents() for c in chunk_document(doc)]
    return LocalRetriever(chunks)


def test_chunks_cover_the_body_and_are_stable():
    doc = next(d for d in load_documents() if d.doc_id == "long_rules")
    chunks = chunk_document(doc)
    assert len(chunks) > 3
    assert [c.chunk_id for c in chunks] == [c.chunk_id for c in chunk_document(doc)]
    assert all(len(c.text) <= 200 for c in chunks)
    # 表の見出し行と、値の行が、別の分割になる。値の行の分割に、見出し（費用の上限）はない
    header = next(c for c in chunks if "## 5. 費用の上限" in c.text)
    rows = next(c for c in chunks if "| アジア |" in c.text)
    assert header.chunk_id != rows.chunk_id
    assert "費用の上限" not in rows.text


@pytest.mark.parametrize(
    ("question", "doc_id"),
    [
        ("宿泊費の上限を教えて", "lodging"),
        ("申請の期限はいつまで", "deadline"),
    ],
)
def test_japanese_question_finds_the_expected_document(retriever, question, doc_id):
    hits = retriever.search(question, department="sales")
    assert hits and hits[0].doc_id == doc_id


def test_a_chunk_mixing_two_sections_can_outrank_the_right_document(retriever):
    # 検索の限界の記録（U-19）。海外出張規程の最後の分割は、表の続きと領収書の節を含み、
    # 「領収書」を含む質問で、領収書の規程より上位に出る。
    hits = retriever.search("領収書はいつ必要ですか", department="sales")
    assert [h.doc_id for h in hits][:2] == ["long_rules", "receipts"]


def test_no_match_returns_nothing(retriever):
    assert retriever.search("今日の天気は？", department="sales") == []


def test_same_input_same_output(retriever):
    a = retriever.search("タクシーは使えますか", department="sales")
    assert a == retriever.search("タクシーは使えますか", department="sales")


def test_superseded_version_is_not_preferred_or_excluded(retriever):
    hits = retriever.search("タクシーの精算", department="sales", limit=5)
    versions = {(h.doc_id, h.version) for h in hits if h.doc_id == "travel"}
    assert versions == {("travel", 1), ("travel", 2)}  # 古い版も引かれる（15.4）
