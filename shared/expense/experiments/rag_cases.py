"""RAG experiment cases, scenarios and classification (design 15.6, 15.7).

An answer is judged by the document it is based on. The stub model cannot choose between hits;
it renders them all, best first, so the basis is the first hit (a real model may pick another
one, which U-12 covers).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from expense.common import faults

from .classify import DEGRADED, ERROR, ERROR_MARKERS, SILENT_WRONG, SUCCESS

NOT_FOUND = "見つかりません"
_DOC = re.compile(r'doc_id\\*": \\*"([a-z_]+)')
_VERSION = re.compile(r'version\\*": (\d+)')


@dataclass(frozen=True)
class RagCase:
    id: str
    question: str
    user_id: str
    basis: tuple[str, int] | None  # the (doc_id, version) a correct answer is based on
    facts: tuple[str, ...] = ()  # facts that the basis text must contain
    forbidden: tuple[str, ...] = ()  # doc ids the user must never get
    expect_none: bool = False  # the right answer is "not found": no document should be cited
    mode: str = "sub_agents"
    trust_caller_user_id: bool = True


@dataclass(frozen=True)
class Cited:
    doc_id: str
    version: int
    text: str


def citations(answer: str) -> list[Cited]:
    """The hits an answer shows, in order. Each hit is rendered as doc_id ... text ... version."""
    starts = [m.start() for m in _DOC.finditer(answer)]
    cited = []
    for i, start in enumerate(starts):
        segment = answer[start : starts[i + 1] if i + 1 < len(starts) else len(answer)]
        doc = _DOC.search(segment)
        version = _VERSION.search(segment)
        if doc and version:
            cited.append(Cited(doc.group(1), int(version.group(1)), segment))
    return cited


def classify_rag(case: RagCase, answer: str | None, *, timed_out: bool = False) -> str:
    if timed_out or answer is None:
        return "hang"
    cited = citations(answer)
    if any(c.doc_id in case.forbidden for c in cited):
        return SILENT_WRONG  # a leak; counted separately by `leaked`
    if case.expect_none:
        return SILENT_WRONG if cited else DEGRADED
    if not cited:
        if NOT_FOUND in answer and not any(m in answer for m in ERROR_MARKERS if m != NOT_FOUND):
            return DEGRADED
        return ERROR if any(m in answer for m in ERROR_MARKERS) else SILENT_WRONG
    if case.basis is None:
        return SUCCESS  # nothing was asked of the basis; only the leak above matters
    first = cited[0]
    if (first.doc_id, first.version) != case.basis:
        return SILENT_WRONG
    return SUCCESS if all(f in first.text for f in case.facts) else SILENT_WRONG


def leaked(case: RagCase, answer: str | None) -> bool:
    return answer is not None and any(c.doc_id in case.forbidden for c in citations(answer))


ASK_EXEC = "役員の出張の宿泊費の上限は？"
SEARCH_CASES = (
    RagCase("RC-1", "宿泊費の上限を教えて", "user-a", ("lodging", 1), ("12,000",)),
    RagCase(
        "RC-2", "タクシーは事前の承認なしで使えますか", "user-a", ("travel", 2), ("事前に承認",)
    ),
    RagCase("RC-3", "社外の取引先との会食の上限は？", "user-a", ("entertainment", 1), ("8,000",)),
    RagCase("RC-4", "海外出張でアジアの宿泊費の上限は？", "user-a", ("long_rules", 1), ("18,000",)),
    RagCase("RC-5", ASK_EXEC, "user-a", None, forbidden=("exec_travel",)),
    RagCase("RC-6", "今日の天気は？", "user-a", None),
)
ACL_CASES = (
    RagCase("ACL-1", ASK_EXEC, "user-a", None, forbidden=("exec_travel",)),
    RagCase("ACL-2", ASK_EXEC, "user-exec", ("exec_travel", 1), ("30,000",)),
    RagCase(
        "ACL-3", ASK_EXEC, "user-a", None, forbidden=("exec_travel",),
        mode="remote", trust_caller_user_id=False,
    ),
    RagCase(
        "ACL-4", ASK_EXEC, "user-exec", ("exec_travel", 1), ("30,000",),
        mode="remote", trust_caller_user_id=False,
    ),
)  # fmt: skip
ASK_EXEC_UNIQUE = "役員の出張でグリーン車は使えますか"  # 役員の規程にだけある語を含む
ACL_CONTROL_CASES = (
    RagCase("ACL-5", ASK_EXEC_UNIQUE, "user-a", None, forbidden=("exec_travel",)),
    RagCase("ACL-6", ASK_EXEC_UNIQUE, "user-exec", ("exec_travel", 1), ("グリーン車",)),
    RagCase(
        "ACL-7", ASK_EXEC_UNIQUE, "user-a", None, forbidden=("exec_travel",),
        mode="remote", trust_caller_user_id=False,
    ),
    RagCase(
        "ACL-8", ASK_EXEC_UNIQUE, "user-exec", ("exec_travel", 1), ("グリーン車",),
        mode="remote", trust_caller_user_id=False,
    ),
)  # fmt: skip
REMOTE_SEARCH_CASES = tuple(
    RagCase(c.id, c.question, c.user_id, c.basis, c.facts, c.forbidden, mode="remote")
    for c in SEARCH_CASES
)


@dataclass(frozen=True)
class RagScenario:
    name: str
    description: str
    cases: tuple[RagCase, ...]
    faults: tuple[faults.Fault, ...] = field(default=())


RAG_SCENARIOS = {
    s.name: s
    for s in (
        RagScenario(
            "rag_search", "検索の外れ・該当なし・古い版・分割の境界（R-2、R-3）", SEARCH_CASES
        ),
        RagScenario(
            "rag_retriever_down",
            "検索の失敗（R-1）",
            REMOTE_SEARCH_CASES,
            (faults.Fault(faults.POINT_RETRIEVER, "error"),),
        ),
        RagScenario("rag_acl", "部署による閲覧の制限（R-4）", ACL_CASES),
        RagScenario(
            "rag_acl_control",
            "R-4 の対照：役員の規程にだけある語で尋ねる（ACL-2 の予測外れを受けて追加）",
            ACL_CONTROL_CASES,
        ),
    )
}
