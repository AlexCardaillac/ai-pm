"""The morning briefing rule: once each weekday, from the briefing time until 11:00."""

from app.core.clock import owner_tz
from app.core.notifications import Candidate, RuleContext, load_prefs
from app.features.briefing import service


class MorningBriefing:
    name = service.RULE_NAME
    label = "Morning briefing (weekdays)"
    # Every minute of the possible window, in the owner's timezone; evaluate() checks the
    # saved time. Writing happens once a day: later minutes find the stored briefing, and
    # the dedupe key `briefing:{date}` keeps it to one push.
    schedule: str | None = "* 5-10 * * 1-5"
    events: frozenset[str] = frozenset()

    async def evaluate(self, ctx: RuleContext) -> list[Candidate]:
        local = ctx.now.astimezone(owner_tz())
        if local.weekday() >= 5 or local.time() >= service.SEND_UNTIL:
            return []
        async with ctx.sessionmaker() as session:
            settings = await service.read_settings(session)
            if local.time() < settings.time:
                return []
            async with session.begin():
                switched_on = (await load_prefs(session)).enabled(self.name)
            if not switched_on:  # don't spend a model request on a briefing nobody gets
                return []
            briefing, _ = await service.ensure_today(session, now=ctx.now)
        return [service.candidate(briefing)]


RULES = (MorningBriefing(),)
