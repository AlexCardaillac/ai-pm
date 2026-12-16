"""evals/run_evals.py: a run that never finished is tried again, and a used-up quota stops a model.

No model is called: each test hands the runner scripted attempts.
"""

import importlib.util
import sys
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "evals" / "run_evals.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_evals", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_evals"] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


evals = _load()

RATE_LIMITED = "rate_limited: The model's free quota is used up for now."
UNAVAILABLE = "agent_failed: Something went wrong in the assistant: 503 UNAVAILABLE. {...}"
TIMEOUT = "timeout: The assistant took longer than 90 seconds and was stopped."


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[float]]:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(evals.asyncio, "sleep", sleep)
    yield waits


def case(name: str, tags: list[str] | None = None) -> Any:
    return evals.Case(id=name, tags=tags or ["routine"], turns=[], expect={})


def result(for_case: Any, *errors: str, calls: int = 1) -> Any:
    transcript = evals.Transcript(errors=list(errors))
    usage = {"model_calls": {"m": calls}, "input_tokens": 10 * calls, "output_tokens": calls}
    return evals.CaseResult(for_case, list(errors), transcript, 1.0, usage)


def scripted(*outcomes: tuple[str, ...]) -> Any:
    """An attempt function: each call answers with the next outcome's errors (none = pass)."""
    queue = list(outcomes)

    async def attempt(for_case: Any) -> Any:
        return result(for_case, *queue.pop(0))

    return attempt


@pytest.mark.parametrize(
    ("errors", "kind"),
    [
        ([RATE_LIMITED], "rate_limited"),
        ([UNAVAILABLE], "unavailable"),
        ([TIMEOUT], "timeout"),
        (["agent_failed: Something went wrong in the assistant: boom"], None),
        (["HTTP 422: bad request"], None),
        ([], None),
    ],
)
def test_error_kind(errors: list[str], kind: str | None) -> None:
    assert evals.error_kind(evals.Transcript(errors=errors)) == kind


async def test_a_503_is_tried_again_and_the_retry_is_graded(no_waiting: list[float]) -> None:
    runner = evals.Runner(["m"], pause=0)
    got = await runner.retrying(case("a"), scripted((UNAVAILABLE,), ()))
    assert (got.passed, got.attempts, got.error) == (True, 2, None)
    assert got.usage == {"model_calls": {"m": 2}, "input_tokens": 20, "output_tokens": 2}
    assert no_waiting == [evals.RETRY_WAIT["unavailable"]]


async def test_a_503_twice_is_an_error_not_a_failure() -> None:
    runner = evals.Runner(["m"], pause=0)
    got = await runner.retrying(case("a"), scripted((UNAVAILABLE,), (UNAVAILABLE,)))
    assert (got.passed, got.error) == (False, "unavailable")


async def test_a_timeout_twice_is_a_failure() -> None:
    runner = evals.Runner(["m"], pause=0)
    got = await runner.retrying(case("a"), scripted((TIMEOUT,), (TIMEOUT,)))
    assert (got.passed, got.error, got.attempts) == (False, None, 2)


async def test_a_wrong_answer_is_not_tried_again() -> None:
    runner = evals.Runner(["m"], pause=0)
    got = await runner.retrying(case("a"), scripted(("didn't call add_task",)))
    assert (got.passed, got.attempts) == (False, 1)


async def test_a_quota_used_up_stops_the_model(no_waiting: list[float]) -> None:
    cases = [case("a"), case("b"), case("c"), case("d")]
    attempt = scripted((), (RATE_LIMITED,), (RATE_LIMITED,))
    run = await evals.Runner(["m"], pause=0).run_cases("m", cases, attempt)

    assert [r.case.id for r in run.results] == ["a", "b"]
    assert [c.id for c in run.not_run] == ["c", "d"]
    assert run.stopped is not None and "b" in run.stopped
    assert run.rate() == (1, 1)  # the error and the cases not run are left out
    assert not run.complete
    assert no_waiting == [evals.RETRY_WAIT["rate_limited"]]


async def test_a_rate_limit_that_clears_lets_the_model_go_on() -> None:
    cases = [case("a"), case("b")]
    run = await evals.Runner(["m"], pause=0).run_cases(
        "m", cases, scripted((RATE_LIMITED,), (), ())
    )
    assert run.stopped is None
    assert run.rate() == (2, 2)
    assert run.complete


async def test_the_report_shows_errors_and_cases_not_run_apart() -> None:
    cases = [case("a"), case("b"), case("c")]
    run = await evals.Runner(["m"], pause=0).run_cases(
        "m", cases, scripted(("didn't call add_task",), (RATE_LIMITED,), (RATE_LIMITED,))
    )
    text = evals.report([run], cases, source="cases.yaml", threshold=0.9, today=date(2026, 12, 17))

    assert "| **all** | 0/1 (0%) |" in text
    assert "| errors, not run | 1, 1 |" in text
    assert "- `m` stopped: still rate limited at b" in text
    assert "| a | routine | **fail** |" in text
    assert "| b | routine | error (rate_limited) |" in text
    assert "| c | routine | not run |" in text
    assert "### b (error: rate_limited)" in text
