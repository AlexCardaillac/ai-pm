"""Deterministic quick-add parser. No LLM, never guesses a date.

Grammar (docs/PLAN.md, with the owner's choices of 2026-12-03):
- `#name` sets the project; `!h !m !l` / `!high !med !low` set the priority.
- Dates: `today`, `tomorrow`/`tmr`, weekday names (the next occurrence, never today),
  `in N days`, `next week` (next Monday), day-first `27/11` (if that date has passed this
  year, next year), ISO `2026-11-27` (taken as written).
- The first project, priority and date win; later ones stay in the title.
- Everything left, with whitespace collapsed, is the title. No date found means no due date.

The TypeScript port (M2) must pass the same table: tests/quick_parse_cases.json.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

type Priority = Literal["low", "medium", "high"]

PRIORITIES: dict[str, Priority] = {
    "!h": "high",
    "!high": "high",
    "!m": "medium",
    "!med": "medium",
    "!l": "low",
    "!low": "low",
}
WEEKDAYS: dict[str, int] = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}  # fmt: skip
TRAILING_PUNCTUATION = ".,;:!?"
MAX_DAYS_AHEAD = 3650

_PROJECT = re.compile(r"#([\w-]+)")
_DAY_MONTH = re.compile(r"(\d{1,2})/(\d{1,2})")
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_COUNT = re.compile(r"\d{1,4}")


class QuickParseError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ParsedTask:
    title: str
    project: str | None
    priority: Priority
    due_date: date | None


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _next_weekday(today: date, weekday: int) -> date:
    """The next date with this weekday, strictly after today (1 to 7 days ahead)."""
    return today + timedelta(days=(weekday - today.weekday()) % 7 or 7)


def _day_month(day: int, month: int, today: date) -> date | None:
    this_year = _safe_date(today.year, month, day)
    if this_year is not None and this_year >= today:
        return this_year
    return _safe_date(today.year + 1, month, day)


def _date_at(words: list[str], i: int, today: date) -> tuple[date, int] | None:
    """Match a date phrase starting at words[i]; return the date and words consumed."""
    word = words[i]
    if word == "today":
        return today, 1
    if word in ("tomorrow", "tmr"):
        return today + timedelta(days=1), 1
    if word in WEEKDAYS:
        return _next_weekday(today, WEEKDAYS[word]), 1
    if word == "next" and i + 1 < len(words) and words[i + 1] == "week":
        return _next_weekday(today, 0), 2
    if (
        word == "in"
        and i + 2 < len(words)
        and _COUNT.fullmatch(words[i + 1])
        and words[i + 2] in ("day", "days")
        and int(words[i + 1]) <= MAX_DAYS_AHEAD
    ):
        return today + timedelta(days=int(words[i + 1])), 3
    if match := _DAY_MONTH.fullmatch(word):
        found = _day_month(int(match[1]), int(match[2]), today)
        return (found, 1) if found else None
    if match := _ISO_DATE.fullmatch(word):
        found = _safe_date(int(match[1]), int(match[2]), int(match[3]))
        return (found, 1) if found else None
    return None


def parse_quick_add(text: str, today: date) -> ParsedTask:
    """Parse quick-add text. `today` is the owner's local date."""
    tokens = text.split()
    words = [token.lower().rstrip(TRAILING_PUNCTUATION) for token in tokens]
    keep: list[str] = []
    project: str | None = None
    priority: Priority | None = None
    due: date | None = None

    i = 0
    while i < len(tokens):
        token = tokens[i]
        if project is None and (match := _PROJECT.fullmatch(token.rstrip(".,;:"))):
            project = match[1]
            i += 1
            continue
        priority_word = token.lower().rstrip(".,;:")
        if priority is None and priority_word in PRIORITIES:
            priority = PRIORITIES[priority_word]
            i += 1
            continue
        if due is None and (found := _date_at(words, i, today)):
            due, consumed = found
            i += consumed
            continue
        keep.append(token)
        i += 1

    title = " ".join(keep)
    if not title:
        raise QuickParseError("empty_title", "Add a title, not just #project, !priority or a date")
    return ParsedTask(title=title, project=project, priority=priority or "medium", due_date=due)
