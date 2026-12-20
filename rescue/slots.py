from datetime import date, datetime
from zoneinfo import ZoneInfo


def today_ist() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def eligible(day: date, today: date) -> bool:
    return 0 <= (day - today).days <= 3 and day.weekday() != 6
