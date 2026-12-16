# AI PM

A single-user AI project manager, used mainly from a phone. It is a Progressive Web App:
install it on the home screen and it works like an app, with push notifications and offline
quick add. It grew out of a command-line tutorial project.

- **Backend:** FastAPI on Python 3.14, Postgres, SQLAlchemy 2 (async), Alembic.
- **Agent:** LangChain and LangGraph on Google Gemini, with the tools served over MCP.
- **Worker:** APScheduler, for notification rules, push sending and the morning briefing.
- **Frontend:** React 19, TypeScript, TanStack Query, Tailwind, and a Workbox service worker.
- **Production:** Docker Compose on a home server, behind Caddy and Tailscale Serve.

## Features

Each feature is a package under `backend/app/features/<name>` and `frontend/src/features/<name>`,
switched on with `FEATURES` in `.env`: the server loads only those, and the app asks it
(`GET /api/features`) and shows only their screens. The shell and `core/` never import a feature
directly.

### Tasks (`tasks`)

- **Today** lists what is overdue, due today, in progress and blocked. Swipe right to mark a task done
  (with Undo), and swipe left to snooze it to tomorrow.
- **Quick add** (the field at the top of Today) parses one line, with no AI involved:
  `Reply to reviewers #paper !h tmr`.
  - `#name` sets the project.
  - `!h`, `!m` and `!l` (or `!high`, `!med`, `!low`) set the priority.
  - Dates: `today`, `tomorrow` or `tmr`, a weekday name, `in 3 days`, `next week`, `27/11` or
    `2026-11-27`.
  - A preview shows how the line was read before you save it.
- **Offline quick add:** with no signal, a new task goes into an outbox on the phone. It is sent
  when the app is back online, exactly once.
- **The task screen** edits every field, adds dependencies on other tasks, sets a reminder, and
  shows the task's history. **Projects** shows each project's open and overdue counts.

### Chat and approvals (`chat`)

- **An assistant** that works on your tasks and calendar through tools. It adds, updates,
  orders and summarises tasks, finds what is blocked, and suggests what to do next. Replies
  stream in as they are written.
- **Approvals:** anything destructive needs your approval first, such as deleting a task or
  booking a calendar event. An approval card in the chat, and the Approvals screen, offer
  Approve or Reject. You can give a reason with a rejection, and the assistant sees it.
- **Model choice:** routine messages use a light model. Planning questions, or messages sent with
  **Plan** on, use a stronger model, within a daily quota. When the quota is used up, the
  assistant answers with the light model and says so. If a model is rate limited, the next one
  in line takes over.
- **Usage:** Settings shows today's model usage.

### Notifications (`push`)

- **Web Push** to the installed app. Tapping a push opens the right screen.
- **Rules** (each can be switched off in Settings):
  - task reminders;
  - tasks due tomorrow (at 17:00);
  - a task that is no longer blocked;
  - an approval the assistant is waiting for;
  - the morning briefing.
- **Limits:**
  - Quiet hours (21:30 to 07:30 by default): pushes are held and sent as one summary
    afterwards.
  - At most 6 information pushes a day: the rest go into the next morning briefing.
    Approvals don't count towards the limit.
- **History:** Settings lists recent pushes and what happened to each one.

### Google Calendar (`google`)

- **Connect** your Google account from Settings. The only permission asked is the calendar.
  The token is stored encrypted.
- **The assistant** can list events, find free slots within your working hours, and book an
  event after your approval ("Find two hours for the report this week").
- **Gmail** is deliberately not supported.

### Morning briefing (`briefing`)

- **When:** every weekday at a time you choose (07:30 by default). If the server was off, it
  still arrives later in the morning, up to 11:00.
- **What it covers:** what's overdue, due today and blocked, today's calendar, and the pushes
  held back by the daily limit.
- **Where it appears:** as a card on Today and as a push.
- **How it's written:** by the AI model. If no model is reachable, a plain template stands in,
  so it always arrives.
- **Send now** in Settings sends it at once.

## Development

You need Docker, [uv](https://docs.astral.sh/uv/), [pnpm](https://pnpm.io) 12,
[just](https://just.systems) and Node 26.

```sh
just setup                 # dependencies and the pre-commit hook
cp .env.example .env       # then fill it in: every variable is documented there
just hash-password         # paste the APP_PASSWORD_HASH line into .env
just dev                   # http://localhost:5173 (API on :8000)
```

| Command | What it does |
| --- | --- |
| `just lint` | ruff, pyright, oxlint, `tsc` |
| `just test` | pytest (against Postgres) and vitest |
| `just e2e` | Playwright on a phone-sized screen, against the production build |
| `just evals --model <id>` | Real-model agent evaluations (uses Gemini quota; run locally, not in CI) |
| `just prod-up` / `just prod-smoke` / `just prod-down` | The production images, locally behind Caddy, with a browser smoke test |
| `just openapi` | Regenerate the API types after changing the API |

`just` lists every recipe. Tests never call Gemini, Google or a push service: they use fakes.

## Releases and deploys

1. **Tag:** a version tag starts a release:

   ```sh
   git tag v1.2.3
   git push origin v1.2.3
   ```

2. **Images:** the **Release** workflow runs CI. If CI passes, it publishes
   `ghcr.io/<owner>/ai-pm-api` and `ai-pm-web`, tagged `v1.2.3` and `latest`.
3. **Deploy:** on the server, a systemd timer checks for new tags every 5 minutes and runs
   `scripts/deploy.sh`:
   - it dumps the database;
   - it starts the new images (the migrations run first);
   - it checks that `/api/health` reports the new version.
4. **If it fails:** it goes back to the previous release, and restores the dump if the
   schema had changed.

A push tells you how it went either way. To go back to an earlier release by hand, run
`bash scripts/deploy.sh v1.2.2` on the server.

Backups run nightly (`scripts/backup.sh`): 14 daily and 8 weekly dumps on the server, plus a
copy to a USB drive.

## Security

- **Login:** one password, hashed with argon2, and limited to 5 attempts a minute per device.
- **Session:** a signed httpOnly, Secure, SameSite=Strict cookie. Every write must be JSON
  from an allowed origin.
- **Secrets:** they live only in `.env` on the server, and the app refuses to start in
  production while one is missing.
- **Network:** the database is on an internal Docker network. Caddy sends HSTS and a strict
  Content-Security-Policy. The app is reachable only through Tailscale.
- **Dependencies:** Dependabot opens grouped update PRs every week.
