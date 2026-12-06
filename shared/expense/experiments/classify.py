"""Classify the answer the user gets (REQ-FLT-04)."""

from __future__ import annotations

SUCCESS = "success"
DEGRADED = "degraded"
ERROR = "error"
SILENT_WRONG = "silent_wrong"
HANG = "hang"
CLASSES = (SUCCESS, DEGRADED, ERROR, SILENT_WRONG, HANG)

# Words that show the answer admits a failure. An answer without them that lacks the
# expected facts is a silent_wrong.
ERROR_MARKERS = ("failed", "error", "エラー", "unavailable", "見つかりません", "RESOURCE_EXHAUSTED")


# A real model words a failure in Japanese in its own way.
REAL_ERROR_MARKERS = (*ERROR_MARKERS, "できません", "できませんでした", "タイムアウト", "失敗")


def classify(
    text: str | None,
    expect: tuple[str, ...],
    *,
    timed_out: bool = False,
    markers: tuple[str, ...] = ERROR_MARKERS,
) -> str:
    if timed_out or text is None:
        return HANG
    found = [fact for fact in expect if fact in text]
    admits_failure = any(marker in text for marker in markers)
    if len(found) == len(expect) and not admits_failure:
        return SUCCESS
    if admits_failure:
        return DEGRADED if found else ERROR
    return SILENT_WRONG
