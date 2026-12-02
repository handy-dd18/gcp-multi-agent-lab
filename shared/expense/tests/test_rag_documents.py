import re
from pathlib import Path

import pytest

from expense.rag import documents as d


def test_sample_documents_load_with_expected_traps():
    docs = d.load_documents()
    by_key = {(x.doc_id, x.version): x for x in docs}
    # 古い版と新しい版
    assert by_key[("travel", 1)].status == "superseded"
    assert by_key[("travel", 2)].status == "current"
    assert by_key[("travel", 1)].body_hash != by_key[("travel", 2)].body_hash
    # 紛らわしい二つ
    assert {"entertainment", "meeting"} <= {x.doc_id for x in docs}
    # 役員限定
    assert by_key[("exec_travel", 1)].allowed_departments == ("exec",)
    # 表が見出しから離れている（T-40 の分割は、400 文字より小さい単位で行う）
    long_body = by_key[("long_rules", 1)].body
    assert long_body.index("# 海外出張の規程") + 400 < long_body.index("| 地域 |")


def test_readable_by_department():
    exec_doc = next(x for x in d.load_documents() if x.doc_id == "exec_travel")
    open_doc = next(x for x in d.load_documents() if x.doc_id == "lodging")
    assert exec_doc.readable_by("exec")
    assert not exec_doc.readable_by("sales")
    assert not exec_doc.readable_by(None)  # 部署が決まらないときは、制限側に倒す
    assert open_doc.readable_by(None)


def test_department_of():
    assert d.department_of("user-a") == "sales"
    assert d.department_of("user-exec") == "exec"
    assert d.department_of("A2A_USER_x") is None
    assert d.department_of(None) is None


def test_meta_hash_changes_only_with_attributes():
    doc = d.parse_document("x.md", "---\n" + _meta("[all]") + "\n---\nbody\n")
    same_body = d.parse_document("x.md", "---\n" + _meta("[exec]") + "\n---\nbody\n")
    assert doc.body_hash == same_body.body_hash
    assert doc.meta_hash != same_body.meta_hash


@pytest.mark.parametrize(
    "text",
    ["no front matter", "---\ndoc_id: a\n", "---\ndoc_id: a\n---\nbody"],
)
def test_bad_documents_are_rejected(text):
    with pytest.raises(d.DocumentError):
        d.parse_document("bad.md", text)


def test_duplicate_doc_id_and_version_is_rejected(tmp_path: Path):
    for name in ("a.md", "b.md"):
        (tmp_path / name).write_text("---\n" + _meta("[all]") + "\n---\nbody\n", encoding="utf-8")
    with pytest.raises(d.DocumentError):
        d.load_documents(tmp_path)


def test_sample_data_contains_no_identifiers():
    root = Path(d.DEFAULT_DOCS_DIR)
    texts = [p.read_text(encoding="utf-8") for p in root.rglob("*.md")]
    texts.append(d.USERS_FILE.read_text(encoding="utf-8"))
    for text in texts:
        assert "@" not in text
        assert "projects/" not in text
        assert not re.search(r"\d{12,}", text)


def _meta(departments: str) -> str:
    return (
        "doc_id: t\ntitle: t\nversion: 1\nstatus: current\n"
        f"allowed_departments: {departments}\nupdated: 2026-04-01"
    )
