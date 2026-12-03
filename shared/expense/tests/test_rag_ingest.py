import shutil
from pathlib import Path

import pytest

from expense.common import faults
from expense.rag import ingest
from expense.rag.documents import DEFAULT_DOCS_DIR
from expense.rag.retriever import LocalRetriever


@pytest.fixture
def source(tmp_path: Path) -> Path:
    dest = tmp_path / "src"
    shutil.copytree(DEFAULT_DOCS_DIR, dest)
    return dest


@pytest.fixture
def index(tmp_path: Path) -> Path:
    return tmp_path / "index.json"


def kinds(changes):
    return {c.path: c.kind for c in changes if c.kind != ingest.UNCHANGED}


def search(index: Path, query: str, department: str = "sales"):
    state = ingest.IndexState.load(index)
    return LocalRetriever(state.chunks).search(query, department=department, limit=5)


def test_first_apply_adds_everything_and_second_changes_nothing(source, index):
    first = ingest.apply(source, index)
    assert {c.kind for c in first} == {ingest.ADDED}
    before = index.read_bytes()
    mtime = index.stat().st_mtime_ns
    assert ingest.apply(source, index) == []  # 冪等：何も変えない（REQ-RAG-07）
    assert index.read_bytes() == before and index.stat().st_mtime_ns == mtime
    assert {c.kind for c in ingest.plan(source, ingest.IndexState.load(index))} == {
        ingest.UNCHANGED
    }


def test_changed_body_replaces_the_chunks(source, index):
    ingest.apply(source, index)
    path = source / "lodging.md"
    path.write_text(path.read_text(encoding="utf-8").replace("12,000", "13,000"), encoding="utf-8")
    changes = ingest.plan(source, ingest.IndexState.load(index))
    assert kinds(changes) == {"lodging.md": ingest.CHANGED}
    ingest.apply(source, index)
    text = " ".join(h.text for h in search(index, "宿泊費の上限を教えて") if h.doc_id == "lodging")
    assert "13,000" in text and "12,000" not in text


def test_removed_source_is_removed_from_the_index(source, index):
    ingest.apply(source, index)
    (source / "lodging.md").unlink()
    assert kinds(ingest.plan(source, ingest.IndexState.load(index))) == {
        "lodging.md": ingest.REMOVED
    }
    ingest.apply(source, index)
    assert all(h.doc_id != "lodging" for h in search(index, "宿泊費の上限を教えて"))


def test_moved_file_is_not_duplicated(source, index):
    ingest.apply(source, index)
    (source / "old").mkdir()
    shutil.move(source / "receipts.md", source / "old" / "receipts.md")
    assert kinds(ingest.plan(source, ingest.IndexState.load(index))) == {
        "old/receipts.md": ingest.MOVED
    }
    ingest.apply(source, index)
    state = ingest.IndexState.load(index)
    assert [c.chunk_id for c in state.chunks].count("receipts-v1-0") == 1
    assert "old/receipts.md" in state.manifest and "receipts.md" not in state.manifest


def test_metadata_only_change_reaches_the_index_without_rechunking(source, index):
    ingest.apply(source, index)
    before = {c.chunk_id: c.indexed_at for c in ingest.IndexState.load(index).chunks}
    path = source / "lodging.md"
    path.write_text(path.read_text(encoding="utf-8").replace("[all]", "[exec]"), encoding="utf-8")
    assert kinds(ingest.plan(source, ingest.IndexState.load(index))) == {
        "lodging.md": ingest.METADATA_ONLY
    }
    assert any(h.doc_id == "lodging" for h in search(index, "宿泊費の上限を教えて"))
    ingest.apply(source, index)
    assert all(h.doc_id != "lodging" for h in search(index, "宿泊費の上限を教えて", "sales"))
    assert any(h.doc_id == "lodging" for h in search(index, "宿泊費の上限を教えて", "exec"))
    after = {c.chunk_id: c.indexed_at for c in ingest.IndexState.load(index).chunks}
    assert after == before  # 本文は再計算していない


def test_added_file_is_detected(source, index):
    ingest.apply(source, index)
    (source / "new.md").write_text(
        (source / "deadline.md")
        .read_text(encoding="utf-8")
        .replace("doc_id: deadline", "doc_id: new"),
        encoding="utf-8",
    )
    assert kinds(ingest.plan(source, ingest.IndexState.load(index))) == {"new.md": ingest.ADDED}


def test_failure_in_the_middle_leaves_progress_and_a_second_apply_converges(
    source, index, tmp_path, monkeypatch
):
    monkeypatch.setenv(faults.FAULT_FILE_ENV, str(tmp_path / "faults.json"))
    ingest.apply(source, index)
    for name in ("lodging.md", "receipts.md", "deadline.md"):
        p = source / name
        p.write_text(p.read_text(encoding="utf-8") + "\n追記。\n", encoding="utf-8")
    # 2 件目の変更の前に失敗させる：確率 1 の注入を、1 件分だけ通すため、注入点を差し替える
    calls = {"n": 0}
    real = faults.inject

    def flaky(point, **kwargs):
        if point == faults.POINT_INGEST:
            calls["n"] += 1
            if calls["n"] == 2:
                raise faults.InjectedFault(point)
        return real(point, **kwargs)

    monkeypatch.setattr(faults, "inject", flaky)
    with pytest.raises(faults.InjectedFault):
        ingest.apply(source, index)
    state = ingest.IndexState.load(index)
    pending = kinds(ingest.plan(source, state))
    assert len(pending) == 2  # 1 件は反映済み、残りは 2 件（新旧が混在する）
    monkeypatch.setattr(faults, "inject", real)
    assert len(ingest.apply(source, index)) == 2
    assert {c.kind for c in ingest.plan(source, ingest.IndexState.load(index))} == {
        ingest.UNCHANGED
    }
