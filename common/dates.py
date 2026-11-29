from datetime import date, timedelta

from django.utils import timezone


def today() -> date:
    return timezone.localdate()


def ordinal(number: int) -> str:
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def short_day_label(day: date, reference: date | None = None) -> str:
    """
    Short human label for a day: "today", "yesterday", "tomorrow", or "Mon 1st".
    The month (and year) are added when they differ from the reference day, to keep the label unambiguous.
    """
    reference = reference or today()
    delta = (day - reference).days
    if delta == 0:
        return "Today"
    if delta == -1:
        return "Yesterday"
    if delta == 1:
        return "Tomorrow"
    label = f"{day:%a} {ordinal(day.day)}"
    if day.year != reference.year:
        label += f" {day:%b} {day.year}"
    elif day.month != reference.month:
        label += f" {day:%b}"
    return label


def parse_day(value: str | None, default: date | None = None) -> date | None:
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError:
        return default


def month_grid(year: int, month: int) -> list[list[date]]:
    """
    Weeks (Monday first) covering the given month, including the leading and trailing days of adjacent months.
    """
    first = date(year, month, 1)
    start = first - timedelta(days=first.weekday())
    weeks = []
    current = start
    while True:
        week = [current + timedelta(days=offset) for offset in range(7)]
        weeks.append(week)
        current += timedelta(days=7)
        if current.month != month:
            break
    return weeks


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1
