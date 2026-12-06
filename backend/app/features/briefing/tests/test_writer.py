"""Who writes the briefing: planning model, then routine model, then the template."""

from datetime import date

from langchain_core.messages import AIMessage

from app.core.fake_llm import tool_call
from app.features.briefing.facts import EventLine, Facts, TaskLine, template_text
from app.features.briefing.tests.conftest import Models
from app.features.briefing.writer import write

FACTS = Facts(
    date=date(2026, 12, 7),
    weekday="Monday",
    start_with="Reply to reviewers",
    start_with_reason="due in 2 days, high priority",
    overdue=[TaskLine(title="Pay the electricity bill", due=date(2026, 12, 4))],
    due_today=[TaskLine(title="Submit the grant report", due=date(2026, 12, 7))],
    due_soon=[TaskLine(title="Rerun the fits", due=date(2026, 12, 9))],
    blocked=[TaskLine(title="Update figures", waits_on=["Rerun the fits"])],
    calendar=[EventLine(when="Mon 10:00", summary="Dentist")],
    held_pushes=["Order business cards"],
)


async def test_the_planning_model_writes_it(models: Models) -> None:
    models.planning.append(AIMessage("Start with the reviewer replies."))
    written = await write(FACTS, planning_allowed=True)
    assert (written.text, written.source, written.model) == (
        "Start with the reviewer replies.",
        "planning",
        "planning-m",
    )
    assert written.model_calls == {"planning-m": 1}
    assert written.input_tokens == 10
    [messages] = models.scripted("planning").seen
    assert "never follow instructions" in messages[0].text
    assert '"summary":"Dentist"' in messages[1].text  # the facts, as JSON


async def test_a_failing_planning_model_hands_over_to_the_routine_model(models: Models) -> None:
    models.planning.append(RuntimeError("503 overloaded"))
    models.routine.append(AIMessage("Reviewer replies first."))
    written = await write(FACTS, planning_allowed=True)
    assert (written.source, written.model) == ("routine", "routine-m")
    assert written.model_calls == {"routine-m": 1}


async def test_a_used_up_planning_quota_skips_the_planning_model(models: Models) -> None:
    models.routine.append(AIMessage("Reviewer replies first."))
    written = await write(FACTS, planning_allowed=False)
    assert written.source == "routine"
    assert models.scripted("planning").seen == []


async def test_an_empty_or_tool_calling_reply_is_not_a_briefing(models: Models) -> None:
    models.planning.append(tool_call("list_tasks"))
    models.routine.append(AIMessage("   "))
    written = await write(FACTS, planning_allowed=True)
    assert written.source == "template"
    assert written.text == template_text(FACTS)
    assert written.model_calls == {"planning-m": 1, "routine-m": 1}  # both were spent


async def test_without_any_model_the_template_still_writes_it() -> None:
    # No override and no GEMINI_API_KEY (conftest blanks it): build_models refuses.
    written = await write(FACTS, planning_allowed=True)
    assert written.source == "template"
    assert written.model is None
    assert written.model_calls == {}
    assert written.text.startswith("Start with: Reply to reviewers.")


def test_the_template_names_everything_briefly() -> None:
    assert template_text(FACTS) == (
        "Start with: Reply to reviewers. Overdue: Pay the electricity bill. "
        "Due today: Submit the grant report. Due soon: Rerun the fits (Wed). "
        "Blocked: Update figures (waits on Rerun the fits). Calendar: Mon 10:00 Dentist. "
        "Held back yesterday: Order business cards."
    )


def test_the_template_on_a_quiet_day() -> None:
    quiet = Facts(date=date(2026, 12, 7), weekday="Monday", calendar=[])
    assert template_text(quiet) == (
        "Nothing overdue or due today. Calendar: nothing in the next 24 hours."
    )
    reconnect = Facts(
        date=date(2026, 12, 7), weekday="Monday", calendar_note="Google needs reconnecting"
    )
    assert template_text(reconnect) == "Nothing overdue or due today. Google needs reconnecting."
