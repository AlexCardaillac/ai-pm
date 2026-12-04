from datetime import UTC, date, datetime

from app.core.events import Event
from app.core.notifications import RuleContext
from app.db import get_sessionmaker
from app.features.chat.rules import AgentApproval

THREAD = "7d3f0c2e-0000-4000-8000-000000000001"


def requested(*descriptions: str, event_id: int = 41) -> RuleContext:
    event = Event(
        id=event_id,
        type="approval.requested",
        entity_type="chat_thread",
        entity_id=THREAD,
        payload={
            "thread_id": THREAD,
            "thread_title": "Sonar paper",
            "actions": [
                {"name": "delete_task", "args": {}, "description": d} for d in descriptions
            ],
        },
    )
    now = datetime(2026, 12, 8, 1, tzinfo=UTC)
    return RuleContext(
        now=now, today=date(2026, 12, 8), sessionmaker=get_sessionmaker(), event=event
    )


async def test_an_approval_push_links_to_its_item() -> None:
    [candidate] = await AgentApproval().evaluate(requested('Delete "Make figures" (task 12)'))
    assert candidate.title == 'Approve: Delete "Make figures" (task 12)?'
    assert candidate.body == "Sonar paper"
    assert candidate.url == f"/approvals#{THREAD}"
    assert candidate.kind == "approval"
    assert candidate.dedupe_key == f"approval:{THREAD}:41"


async def test_several_actions_are_counted() -> None:
    [candidate] = await AgentApproval().evaluate(requested("Delete A", "Delete B", "Delete C"))
    assert candidate.title == "Approve: Delete A? (+2 more)"


async def test_each_pause_is_a_new_push() -> None:
    first = await AgentApproval().evaluate(requested("Delete A", event_id=1))
    second = await AgentApproval().evaluate(requested("Delete A", event_id=2))
    assert first[0].dedupe_key != second[0].dedupe_key
