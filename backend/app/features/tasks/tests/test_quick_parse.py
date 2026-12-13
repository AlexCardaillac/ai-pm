"""Table-driven tests for the quick-add grammar (docs/PLAN.md, Quick-add grammar).

The cases live in quick_parse_cases.json so the frontend parser (M2) runs the same table.
"""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.features.tasks.quick_parse import QuickParseError, parse_quick_add

TABLE: dict[str, Any] = json.loads(
    (Path(__file__).with_name("quick_parse_cases.json")).read_text(encoding="utf-8")
)
CASES: list[dict[str, Any]] = TABLE["cases"]


def _owner_today(now: str) -> date:
    instant = datetime.fromisoformat(now.replace("Z", "+00:00"))
    return instant.astimezone(ZoneInfo(TABLE["timezone"])).date()


def test_table_has_at_least_30_cases() -> None:
    assert len(CASES) >= 30


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_quick_parse(case: dict[str, Any]) -> None:
    today = _owner_today(case.get("now", TABLE["default_now"]))

    if "expect_error" in case:
        with pytest.raises(QuickParseError) as info:
            parse_quick_add(case["text"], today)
        assert info.value.code == case["expect_error"]
        return

    parsed = parse_quick_add(case["text"], today)
    expected = case["expect"]
    assert {
        "title": parsed.title,
        "project": parsed.project,
        "priority": parsed.priority,
        "due_date": parsed.due_date.isoformat() if parsed.due_date else None,
    } == expected
