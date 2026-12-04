"""The chat feature's notification rule: a paused run needs the owner's approval."""

from app.core.notifications import Candidate, RuleContext


class AgentApproval:
    name = "agent.approval"
    label = "The assistant needs your approval"
    schedule: str | None = None
    events: frozenset[str] = frozenset({"approval.requested"})

    async def evaluate(self, ctx: RuleContext) -> list[Candidate]:
        if ctx.event is None:
            return []
        payload = ctx.event.payload
        thread_id = str(payload["thread_id"])
        actions = [str(action["description"]) for action in payload.get("actions", [])]
        first = actions[0] if actions else "an action"
        more = f" (+{len(actions) - 1} more)" if len(actions) > 1 else ""
        return [
            Candidate(
                # One push per pause: a thread can pause again later for another action.
                dedupe_key=f"approval:{thread_id}:{ctx.event.id}",
                title=f"Approve: {first}?{more}",
                body=str(payload.get("thread_title") or "Chat"),
                url=f"/approvals#{thread_id}",
                kind="approval",
                tag=f"approval:{thread_id}",
            )
        ]


RULES = (AgentApproval(),)
