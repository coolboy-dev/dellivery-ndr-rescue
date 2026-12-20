import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def today_ist() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def eligible(day: date, today: date) -> bool:
    return 0 <= (day - today).days <= 3 and day.weekday() != 6


def parse_slot(text: str, today: date) -> tuple[date, str] | None:
    """Only accept a complete, unambiguous English request in this slice."""
    match = re.fullmatch(
        r"(?:please )?(?:deliver )?(today|tomorrow|day after tomorrow|\d{4}-\d{2}-\d{2})"
        r" (?:in the )?(morning|afternoon|evening)(?: please)?[.!]?",
        text,
    )
    if not match:
        return None
    when, slot = match.groups()
    offsets = {"today": 0, "tomorrow": 1, "day after tomorrow": 2}
    try:
        day = (today + timedelta(days=offsets[when]) if when in offsets
               else date.fromisoformat(when))
    except ValueError:
        return None
    return (day, slot) if eligible(day, today) else None
