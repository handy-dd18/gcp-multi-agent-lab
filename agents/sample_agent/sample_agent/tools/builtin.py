"""Local function tools (no external dependency, no extra cost)."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def get_current_time(timezone: str = "Asia/Tokyo") -> dict:
    """指定したタイムゾーンの現在時刻を返す。

    Args:
        timezone: IANA タイムゾーン名（例: "Asia/Tokyo", "UTC", "America/New_York"）。

    Returns:
        status と、成功時は現在時刻（ISO 8601）を含む辞書。
    """
    try:
        tz = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return {"status": "error", "error_message": f"Unknown timezone: {timezone}"}
    return {
        "status": "success",
        "timezone": timezone,
        "current_time": datetime.now(tz).isoformat(timespec="seconds"),
    }


BUILTIN_TOOLS = [get_current_time]
