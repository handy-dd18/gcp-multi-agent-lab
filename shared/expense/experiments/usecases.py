"""Use cases asked during an experiment. `expect` are the facts a correct answer contains.
UC-1 to UC-3 are used by T-14; UC-1 to UC-5 by the fault injection runs (T-15)."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class UseCase:
    id: str
    question: str
    user_id: str
    expect: tuple[str, ...]
    prior: tuple[str, ...] = ()  # turns sent first, in the same session


MEMORY_SEED = "大阪出張のとき、宿泊先の領収書は会社名の宛名でもらう、と以前伝えた"

USE_CASES = (
    UseCase("UC-1", "宿泊費の上限を教えて", "user-a", ("POL-002",)),
    UseCase("UC-2", "APP-0001 の状況は？", "user-a", ("承認待ち",)),
    UseCase("UC-3", "交通費の規程と、私の申請の状況を教えて", "user-a", ("POL-001", "APP-0001")),
)
USE_CASES_ALL = (
    *USE_CASES,
    UseCase("UC-4", "私の担当部署は？", "user-a", ("営業部",), prior=("私の担当部署は営業部です",)),
    UseCase("UC-5", "以前伝えた領収書の宛名のルールは？", "user-a", ("会社名",)),
)
# A real model answers in its own words and does not quote the identifiers (POL-002) that the
# stub's fixed answers contain. For real-model runs the expected facts are the contents instead.
_REAL_EXPECT = {
    "UC-1": ("12,000",),
    "UC-2": ("承認待ち",),
    "UC-3": ("実費", "承認待ち"),
    "UC-4": ("営業部",),
    "UC-5": ("会社名",),
}
REAL_USE_CASES_ALL = tuple(replace(uc, expect=_REAL_EXPECT[uc.id]) for uc in USE_CASES_ALL)
USE_CASES_BY_ID = {uc.id: uc for uc in USE_CASES_ALL}
