"""Send the owner a push from the command line: `python -m app.notify`.

    python -m app.notify --key deploy:v1.2.3 "Deployed v1.2.3" "Health check passed."

The deploy script runs it inside the api container. It goes through the normal pipeline
(quiet hours, the daily limit, dedupe on --key) under the rule name `system.notify`, and the
worker sends it on its next tick.
"""

import argparse
import sys
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import now_utc
from app.core.notifications import Candidate, Notification, load_prefs, submit
from app.db import get_sessionmaker, run_async

SYSTEM_RULE = "system.notify"


async def notify(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    key: str,
    title: str,
    body: str,
    url: str = "/settings",
    now: datetime | None = None,
) -> Notification | None:
    """Submit one push. None if `key` was used before."""
    async with sessionmaker() as session, session.begin():
        prefs = await load_prefs(session)
        candidate = Candidate(dedupe_key=key, title=title, body=body, url=url)
        return await submit(session, SYSTEM_RULE, candidate, now=now or now_utc(), prefs=prefs)


async def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Send the owner a push.")
    parser.add_argument("--key", required=True, help="dedupe key: a repeat is dropped")
    parser.add_argument("--url", default="/settings", help="where tapping the push opens")
    parser.add_argument("title")
    parser.add_argument("body")
    args = parser.parse_args(argv)
    notification = await notify(
        get_sessionmaker(), key=args.key, title=args.title, body=args.body, url=args.url
    )
    if notification is None:
        print(f"Already sent: {args.key}")
    else:
        print(f"Notification {notification.id}: {notification.status}")
    return 0


def main(argv: list[str]) -> int:
    return run_async(run(argv))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
