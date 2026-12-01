"""Use cases asked during an experiment. `expect` are the facts a correct answer contains.
UC-4 (follow-up in the same session) and UC-5 (memory) are added with T-13 and T-15."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UseCase:
    id: str
    question: str
    user_id: str
    expect: tuple[str, ...]


USE_CASES = (
    UseCase("UC-1", "宿泊費の上限を教えて", "user-a", ("POL-002",)),
    UseCase("UC-2", "APP-0001 の状況は？", "user-a", ("承認待ち",)),
    UseCase("UC-3", "交通費の規程と、私の申請の状況を教えて", "user-a", ("POL-001", "APP-0001")),
)
USE_CASES_BY_ID = {uc.id: uc for uc in USE_CASES}
