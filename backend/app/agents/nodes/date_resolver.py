import calendar
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil import parser as dateparser

from app.domain.schemas import DeadlineStatus

TZ = ZoneInfo("Asia/Kolkata")

WEEKDAYS = {"monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2,
            "wed": 2, "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4,
            "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
VAGUE_PHRASES = ("soon", "asap", "as soon as possible", "later", "sometime", "eventually",
                 "at some point", "when possible", "when you can", "when we can", "next time")


def today_ist() -> date:
    return datetime.now(TZ).date()


def _upcoming(base: date, weekday: int) -> date:
    return base + timedelta(days=(weekday - base.weekday()) % 7 or 7)


def _friday_this_week(base: date) -> date:
    return base + timedelta(days=(4 - base.weekday()) % 7)


def _monday_next_week(base: date) -> date:
    return base + timedelta(days=7 - base.weekday())


def resolve_deadline(text: str | None, meeting_date: date) -> tuple[date | None, DeadlineStatus]:
    if not text or not text.strip():
        return None, "missing"

    t = re.sub(r"\s+", " ", text.strip().lower().rstrip(".,;"))
    t = re.sub(r"^(?:latest by|no later than|by|before|on|until|till|due)\s+", "", t)
    t = re.sub(r"\s+(?:eod|end of day|cob)$", "", t)

    if t in {"today", "tonight", "eod", "end of day", "cob"}:
        return meeting_date, "resolved"
    if t == "tomorrow":
        return meeting_date + timedelta(days=1), "resolved"
    if t == "day after tomorrow":
        return meeting_date + timedelta(days=2), "resolved"
    if t in {"end of week", "end of the week", "eow", "this week"}:
        return _friday_this_week(meeting_date), "resolved"
    if t in {"next week", "end of next week"}:
        return _monday_next_week(meeting_date) + timedelta(days=4), "resolved"
    if t in {"end of month", "end of the month", "eom"}:
        last = calendar.monthrange(meeting_date.year, meeting_date.month)[1]
        return meeting_date.replace(day=last), "resolved"

    m = re.fullmatch(r"in (\d+|[a-z]+) (day|week)s?", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else NUMBER_WORDS.get(m.group(1))
        if n:
            days = n * (7 if m.group(2) == "week" else 1)
            return meeting_date + timedelta(days=days), "resolved"

    m = re.fullmatch(r"(?:(this|next|coming)\s+)?([a-z]+)", t)
    if m and m.group(2) in WEEKDAYS:
        wd = WEEKDAYS[m.group(2)]
        if m.group(1) == "next":
            return _monday_next_week(meeting_date) + timedelta(days=wd), "resolved"
        return _upcoming(meeting_date, wd), "resolved"

    if any(re.search(rf"\b{re.escape(p)}\b", t) for p in VAGUE_PHRASES):
        return None, "vague"

    # explicit dates such as "15 December", "5th march", "2026-12-20" (day first, India style)
    try:
        default = datetime(meeting_date.year, meeting_date.month, meeting_date.day)
        parsed = dateparser.parse(t, default=default, dayfirst=True).date()
    except (ValueError, OverflowError):
        return None, "unparsed"
    if not re.search(r"\b\d{4}\b", t) and parsed < meeting_date:
        parsed = parsed.replace(year=parsed.year + 1)
    return parsed, "resolved"