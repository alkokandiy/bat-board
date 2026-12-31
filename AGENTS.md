# bat-board — working notes for coding agents

A multi-user, Batman-themed life operating system with an AI companion, **Alfred**.
Deployed on Railway from `main`; `preDeployCommand` runs `alembic upgrade head`.
Merging to `main` therefore ships to real users — treat it that way.

## Stack

- **Backend** `backend/` — FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, PyJWT,
  bcrypt, Fernet, slowapi, structlog, httpx. Python venv at `backend/.venv`.
- **Frontend** `frontend/` — React 18 + Vite + Tailwind + vitest.
- **DB** — PostgreSQL in production, SQLite in tests. Migrations must work on both.

## Commands

```bash
cd backend && .venv/bin/python -m pytest tests/ -q      # 1540 tests
cd frontend && npx vitest run                           # 826 tests
cd frontend && npm run build
```

Never run a dev server to "check" something; run the tests.

## Layout and conventions

- `backend/main.py` holds older inline routes; **new endpoints go in
  `backend/routers/<area>.py`** with Pydantic contracts in `backend/schemas/`.
- **Routers stay thin.** All business logic lives in `backend/services/`, because
  the web API and Alfred's tools must call the *same* code and never disagree.
- Alfred's tools: `services/alfred_tools.py` (schemas + `execute_tool`), driven by
  `services/alfred_agent.py`. Destructive tools go through a confirmation gate.
- Scheduling is **not** in-process: `POST /api/internal/cron/tick` is pinged every
  minute by an external cron. Anything periodic belongs in `services/scheduler.py`
  and must be safe to run repeatedly and from multiple workers.
- Per-user timezones: use `services/timezones.py`, never naive "today".
- **A mission's section belongs to the mission's own list.** `section_id` is
  nullable (NULL = in the list, not in a section) and resolved through
  `section_service.resolve`, which needs the list the mission *ends up in*.
  Both placement fields go through `mission_service.resolve_placement` — the
  single home of that invariant. Moving lists drops the section on purpose.
- **The Inbox is not a row.** A mission's `list_id` is nullable and NULL means
  unfiled; `list_service.INBOX` (`"inbox"`) is how the API addresses it. Never
  create a real list to stand in for it, and never let a `list_id` reach a
  mission without `list_service.resolve` — it is the only thing stopping a
  mission being filed into another user's list.
- **What is asking for the person today has one home**: `frontend/src/utils/today.js`.
  Late, due today, habits still to keep — never re-derive it in a component.
  A due date is a calendar date: read its first ten characters, never convert.
- **Screens live in the address** (`utils/useView.js`). A new one goes in
  `VIEWS` and in `placesFor()` in `DashboardLayout.jsx`, which feeds the
  sidebar, the phone sheet and the command line together.
- **The interface claims nothing it has not checked.** No decorative status
  text; and a request that failed is said to have failed, never shown as empty.
- Migrations are numbered (`046` is current head). New migration = next number,
  additive where possible, and must be reversible.
- Comments explain **why**, not what — especially the non-obvious decision behind a
  line. Match the surrounding density; don't narrate the code.

- **What Alfred sends unasked is written by code, not a model**
  (`services/briefings.py`, `services/nudges.py`): facts by name, buttons that
  act, no filler. One check-in a day by default, and never something the brief
  already said.
- **Everything Alfred changes on a mission or habit is journalled**
  (`services/alfred_actions.py`) and can be undone. Acting alone
  (`services/autopilot.py`) is off until the person turns it on, and never
  touches high or critical missions, money, or anything it would have to delete.
- **Work he does in the background** (`services/alfred_jobs.py` holds the queue,
  `services/alfred_worker.py` does it, on the minute tick). While working he can
  only READ the board (never money) and search; the list is in code, because a
  web page or a note he reads may contain instructions. What he makes is a note.
  He never ticks the mission: whether it is finished is theirs to say.
- **His instructions have a size limit, and a test holds it.** Add a rule by
  removing one. Prefer a check in `services/alfred_reply.py` to a sentence
  asking him to behave.
- `services/alfred_snapshot.py` puts the live board in every prompt. **Money
  never goes in it.**

## Rules that must not be broken

1. **Multi-user.** Never hard-code the owner's name, timezone, gender or data.
   Every query is scoped by `owner_id`.
2. **The corporate/work track was removed on 2026-11-21** at the owner's
   request — tables, routes, Alfred's tools and the UI. Do not reintroduce it,
   and do not read old references to it as a feature that still exists. What it
   established survives as rule 5: a track can be switched off per user, and a
   track that is not the person earns no Bat Points.
3. **Don't break existing users.** Columns are added nullable or with a default;
   no destructive migration without being told.
4. **Evidence, not folklore.** `services/alfred_principles.py` is the single
   source of truth for how Alfred speaks and what he knows about people; it is
   derived from `reports/Human behaviour science for Alfred.md`. Do not add a
   productivity number to this codebase unless the report supports it. Banned
   outright, because they are myths: 21 or 66 days to form a habit, 25-minute
   work blocks (or 52/17, or 90), "never break the chain", "23 minutes to
   refocus", 10,000 hours, learning styles, willpower as a daily battery.
   Session length comes from `focus_service.suggested_focus_minutes` — the
   user's own median — never a constant. **A habit check-in pays a flat
   `habit_service.HABIT_REWARD`** — never scaled by the consecutive streak,
   which punished a missed day twice over, and no longer scaled by adherence
   either: the adherence figure already says how it is going, and pricing the
   points by it made the number argue with the person. **`best_streak` is the
   longest run the record still holds**, replayed in
   `habit_service._rebuild_run`. A missed day never costs it, and neither
   does an edit elsewhere — those completions are still there and the replay
   finds them again. But a run the record no longer contains is not claimed:
   tapping a habit by accident and taking it back used to leave "best 1"
   standing over an empty record. Nothing else may lower it.
5. **Money earns no Bat Points.** A track that is not the person earns none,
   and money has a sharper reason still: paying for logging rewards logging
   over accuracy, and paying
   for spending or saving gamifies money. `points` and `bat_level` are written
   in exactly three services — mission, habit, focus. Finance is not a fourth,
   and a test asserts it. Finance is also switchable off per user —
   `finance_service.is_enabled` is the single source of truth, tri-state like
   `work_enabled`, and "off" must mean off everywhere.
   **Every amount is a BigInteger count of minor units**, never a Float: a
   ledger on floating point drifts and cannot be reconciled. Every record moves
   money between accounts, and `finance_service.resolve_posting` is the only
   place that knows what shape each of the three kinds takes — routers, Alfred's
   tools and any importer all go through it.
6. Secrets come from env via `config.py`. Never log or return an API key.
   **No real user data in the repository, ever — it is public.** Test fixtures
   get invented figures; real amounts, balances and ledgers live in the
   database and nowhere else. This was broken once: the finance tests were
   seeded from the owner's own export, which put a month of his income into a
   public `.js` file. When building against a real file, read it from outside
   the repo and invent the numbers that go in.
   **The owner's own context lives in `private/`, which is gitignored** —
   plans, circumstances, the reasons behind decisions. Read it for context;
   never quote or paraphrase it into a tracked file, a commit message, a PR
   description, a test fixture or a comment, and never `git add -f` it. What
   reaches `docs/PLAN.md` is the technical shape of a decision, never the
   life behind it.
7. Tests are part of the change, not an afterthought — and a bug fix gets a test
   that fails before the fix.

## If you are a delegated agent

- **Do not** `git commit`, `git push`, merge, or open a PR. Leave the working tree
  dirty and report what you changed; the orchestrating agent reviews and commits.
- Stay inside the scope you were given. If the task looks wrong or wider than
  stated, say so and stop rather than widening it.
- Run the relevant test suite yourself and report the real result. Never report a
  test as passing without running it.
