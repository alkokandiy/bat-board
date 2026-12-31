"""Alfred tool schemas + executor.

Schemas wrap existing service functions. The LLM NEVER selects whose data
it touches: no schema exposes owner_id/user_id/current_user — the backend
injects the already-resolved authenticated user server-side.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

import models
from services import (
    list_service,
    section_service,
    briefing_service,
    calendar_service,
    countdown_service,
    finance_service,
    focus_service,
    habit_service,
    library_service,
    logs_service,
    goal_service,
    mission_service,
    money_shape,
    notes_service,
    profile_service,
    provider_config_service,
    receipt_service,
    stats_service,
    telegram_service,
)
from services import habit_quantity, habit_schedule, reminder_feedback
from services.timezones import local_today, user_tz

FOCUS_NO_LIVE_SYNC_NOTE = (
    "The session is recorded in the database, but there is NO live sync to "
    "an open browser tab — the browser will not show it, even on refresh."
)


MEMORY_TAG = "alfred-memory"


def _has_memory_tag(note) -> bool:
    return any(
        t.strip().lower() == MEMORY_TAG
        for t in (note.tags or "").split(",")
        if t.strip()
    )


def _memory_notes(db: Session, current_user: models.BatAccount):
    """Alfred's private memory notes only — never the user's own notes."""
    return [n for n in notes_service.list_notes(db, current_user) if _has_memory_tag(n)]


def _memory_brief(note) -> str:
    """One-line description: first non-empty body line, truncated."""
    for line in (note.body or "").splitlines():
        line = line.strip()
        if line:
            return line[:120]
    return ""


def _iso(dt):
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.isoformat()
    return str(dt)


def _mission_dict(m):
    return {
        "id": m.id, "title": m.title, "description": m.description,
        "status": m.status, "priority": m.priority,
        "due_date": _iso(m.due_date), "tags": m.tags,
        "is_pinned": m.is_pinned, "is_dismissed": m.is_dismissed,
        "completed_at": _iso(m.completed_at),
        # He can WRITE all five of these and, until 38a, could read none of
        # them back — so he would put a checklist on a mission and then deny
        # knowing it was there. Every field a write tool accepts belongs here;
        # test_read_write_parity.py holds that open.
        "location": m.location, "notes": m.notes, "subtasks": m.subtasks,
        "focus_minutes": m.focus_minutes,
        "completed_focus_sessions": m.completed_focus_sessions,
        # The name, not the id: he is told lists by name and has to say them
        # back. "Inbox" rather than null for the same reason — "its list is
        # None" is not a sentence anyone wants read to them.
        "list": m.bat_list.name if m.bat_list else "Inbox",
        "section": m.section.name if m.section else None,
    }


def _norm_title(t) -> str:
    return " ".join((t or "").split()).casefold()


def _open_mission_titles(db, user) -> dict:
    """Normalized title -> mission, for the user's open (non-completed,
    non-dismissed) missions. Used to skip duplicate creates."""
    rows = (
        db.query(models.BatMission)
        .filter(models.BatMission.owner_id == user.id,
                models.BatMission.status != "completed",
                models.BatMission.is_dismissed.is_(False))
        .all()
    )
    return {_norm_title(m.title): m for m in rows}


_NOT_GIVEN = object()


class _NoSuchList(ValueError):
    """A list name he used that does not exist.

    A ValueError on purpose: the agent loop's safety net turns ValueError
    into `{"error": <the message>}` and anything else into
    "tool failed (_NoSuchList)", which would tell him nothing and leave him
    guessing at the same wrong name again. So the message itself has to be
    the whole answer — what he asked for, what exists, and what to do.
    """

    def __init__(self, asked, available):
        self.asked, self.available = asked, available
        have = ", ".join(available) if available else "no lists yet"
        super().__init__(
            f"There is no list called '{asked}'. They have: {have}. "
            f"Either use one of those, leave the list out to file it in the "
            f"Inbox, or call create_list if they asked for a new one."
        )


def _list_id_from_name(db, user, name):
    """Resolve a list NAME to an id. None/"inbox"/"" mean the Inbox.

    An unknown name is refused rather than created. Creating a list as a
    side effect of filing one mission would quietly fill the rail with
    near-duplicates — "Health", "health", "Health stuff" — and he has
    create_list for when that is actually what the user asked for.
    """
    if name is None:
        return None
    name = str(name).strip()
    if not name or name.lower() == "inbox":
        return None
    row = list_service.find_by_name(db, user, name)
    if row is None:
        raise _NoSuchList(name, [l.name for l in list_service.list_lists(db, user)])
    return row.id


def _section_id_from_name(db, user, name, list_id):
    """Resolve a section NAME within a list. None/"none"/"" mean ungrouped.

    Refused rather than created, for the same reason an unknown list is: a
    tool that invents groupings while filing one mission fills the board
    with near-duplicates nobody asked for.
    """
    if name is None:
        return None
    name = str(name).strip()
    if not name or name.lower() in ("none", "no section"):
        return None
    if list_id is None:
        raise ValueError(
            "A section lives inside a list, and this mission has none. "
            "Give it a list first, or leave the section out."
        )
    row = section_service.find_by_name(db, user, list_id, name)
    if row is None:
        have = [sec.name for sec in section_service.list_sections(db, user, list_id)]
        raise ValueError(
            f"That list has no section called '{name}'. It has: "
            f"{', '.join(have) if have else 'no sections'}. Leave the section "
            f"out to put it straight in the list."
        )
    return row.id


def _create_one_mission(db, user, spec: dict):
    """Create a single mission from a spec dict (shared by the single and
    batch tools). Caller handles duplicate checking."""
    _spec_list_id = _list_id_from_name(db, user, spec.get("list"))
    return mission_service.create_mission(
        db, user, title=spec["title"], description=spec.get("description"),
        due_date=_parse_dt(spec.get("due_date"), "due_date") if spec.get("due_date") else None,
        priority=spec.get("priority") or "medium", tags=spec.get("tags"),
        location=spec.get("location"), notes=spec.get("notes"),
        subtasks=spec.get("subtasks"),
        list_id=_spec_list_id,
        section_id=_section_id_from_name(db, user, spec.get("section"), _spec_list_id),
        is_pinned=bool(spec.get("is_pinned")) if spec.get("is_pinned") is not None else False)


def _habit_dict(h):
    return {
        "id": h.id, "name": h.name, "description": h.description,
        "frequency": h.frequency, "streak": h.streak,
        # best_streak is here so a broken run can be spoken about without
        # implying the achievement behind it was lost; cue is the if-then plan.
        "best_streak": getattr(h, "best_streak", 0) or 0,
        "cue": getattr(h, "cue", None),
        # The two-minute version, for days the full thing is out of reach.
        "minimum_viable": getattr(h, "minimum_viable", None),
        # When it is actually due, in words, so he never has to guess from
        # "weekly" which day someone meant.
        "schedule": habit_schedule.describe(h),
        "due_today": getattr(h, "due_today", None),
        # "2 of 3 this week", and whether today was called a rest. Without
        # these he would read a half-finished week as a missed one, and tell
        # somebody resting on purpose that they had let it slip.
        "times_per_period": getattr(h, "times_per_period", None) or 1,
        "done_this_period": getattr(h, "done_this_period", None),
        "resting_today": getattr(h, "resting_today", None),
        "adherence": (
            f"{h.adherence_done} of the last {h.adherence_window}"
            if getattr(h, "adherence_window", None) else None),
        # A quantified habit, if it is one. All null on a plain tick habit,
        # which is most of them. `amount_this_period` against `goal` is the
        # sentence worth saying — "three of your five pages" — and it must
        # never be reported as kept until it reaches the goal.
        "goal": getattr(h, "goal", None),
        "step": getattr(h, "step", None),
        "unit": getattr(h, "unit", None),
        "entry_mode": getattr(h, "entry_mode", None),
        "amount_this_period": getattr(h, "amount_this_period", None),
        # What this habit is working through, if anything. Attached by the
        # caller that has a session; a habit read without one simply does not
        # carry it, rather than carrying a wrong answer.
        "working_through": getattr(h, "working_through", None),
        "last_completed": _iso(h.last_completed),
        # The last day it asks for anything; null keeps going.
        "target_date": h.target_date.date().isoformat() if getattr(h, "target_date", None) else None,
    }


def _material_dict(db, user, m) -> dict:
    """One thing in the library, with where it stands.

    Every figure is derived here and now. Alfred is never handed a stored
    total, because a stored total is the one he could repeat after it had
    stopped being true.
    """
    state = library_service.progress(db, user, m)
    habit = m.habit
    return {
        "id": m.id, "title": m.title, "kind": m.kind, "author": m.author,
        "unit": m.unit,
        "done": habit_quantity.from_milli(state["done_milli"]),
        "total": habit_quantity.from_milli(state["total_milli"]),
        "remaining": habit_quantity.from_milli(state["remaining_milli"]),
        "percent": state["percent"],
        "finished": state["finished"],
        "archived": bool(m.archived),
        # Both ends of the pair, so he never has to be asked twice.
        "habit": ({"id": habit.id, "name": habit.name,
                   "goal": habit_quantity.from_milli(habit.goal_milli),
                   "streak": int(habit.streak or 0)} if habit else None),
    }


def _event_dict(e, tz=None):
    out = {
        "id": e.id, "title": e.title, "description": e.description,
        "start_time": _iso(e.start_time), "end_time": _iso(e.end_time),
        "mission_id": e.mission_id,
    }
    if tz is not None:
        # The instant stays, but he is also given it on the user's own clock.
        # Asking him to convert UTC in his head is asking for a wrong answer.
        out["starts"] = _local_str(e.start_time, tz)
        out["ends"] = _local_str(e.end_time, tz)
    return out


def _as_utc(dt):
    """Stored timestamps are UTC; some are naive, so make the comparison safe."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _local_str(dt, tz):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).strftime("%Y-%m-%d %H:%M")


def _note_dict(n):
    return {
        "id": n.id, "title": n.title, "body": n.body,
        "category": n.category, "tags": n.tags, "is_pinned": n.is_pinned,
        "created_at": _iso(n.created_at), "updated_at": _iso(n.updated_at),
    }


def _countdown_dict(c):
    return {
        "id": c.id, "title": c.title, "target_date": _iso(c.target_date),
        "days_remaining": countdown_service.days_remaining_for(c.target_date),
    }


def _session_dict(s):
    return {
        "id": s.id, "start_time": _iso(s.start_time),
        "end_time": _iso(s.end_time), "duration_minutes": s.duration_minutes,
        "mission_id": s.mission_id, "habit_id": s.habit_id,
        "discarded": getattr(s, "discarded", False),
    }


def _active_session_dict(s):
    from datetime import datetime, timezone
    start = s.start_time if s.start_time.tzinfo else s.start_time.replace(tzinfo=timezone.utc)
    elapsed = max(0, int((datetime.now(timezone.utc) - start).total_seconds() // 60))
    d = {"id": s.id, "elapsed_minutes": elapsed, "mission_id": s.mission_id,
         "habit_id": s.habit_id, "planned_minutes": s.planned_minutes}
    if s.planned_minutes:
        d["remaining_minutes"] = max(0, s.planned_minutes - elapsed)
    return d


def _briefing_dict(b):
    return {
        "kind": b.kind, "enabled": b.enabled, "send_time": b.send_time,
        "includes": {
            "missions": b.include_missions, "habits": b.include_habits,
            "events": b.include_events, "focus": b.include_focus, "news": b.include_news,
        },
        "news_topics": b.news_topics,
    }


def _reminder_dict(r):
    d = {
        "id": r.id, "message": r.message, "enabled": r.enabled,
        "recurrence": r.recurrence, "send_time": r.send_time,
        # The schedule as a phrase, because "08:00" alone is a lie for a
        # relative reminder — it says nothing about which day it lands on.
        "when": briefing_service.when_label(r),
        "ends_on": getattr(r, "ends_on", None) or "no end date",
        # What it is about, if anything. A linked reminder can offer to start
        # the work; one about taking a tablet cannot and should not.
        "about": (lambda l: f"{l[0]} {l[1]}" if l else None)(reminder_feedback.link_of(r)),
        # Whether it is actually working. A reminder nobody answers is the
        # one thing he could never see, so he went on treating a dead cue and
        # a relied-on one as the same thing.
        "consecutive_ignored": getattr(r, "consecutive_ignored", 0) or 0,
        "suspended": getattr(r, "suspended_at", None) is not None,
    }
    if r.recurrence == "weekly":
        d["weekdays"] = briefing_service.weekdays_label(r.weekdays)
    elif r.recurrence == "monthly":
        d["day_of_month"] = r.day_of_month
    elif r.recurrence == "once":
        d["run_date"] = r.run_date
    elif r.recurrence == "relative":
        d["offset_days"] = r.offset_days
    return d


def _parse_dt_local(value, field_name, current_user):
    """Parse a datetime the model wrote, reading a naive one as THEIR clock.

    He is handed the time as a local wall clock ("2:47 AM, Asia/Tashkent,
    UTC+05:00") and the tool schema only ever said "ISO datetime", so he
    writes back the local time he was thinking in. Storing that as UTC moved
    every event he made by the account's offset — five hours for Tashkent,
    silently, with the board and Alfred each insisting they were right.

    Only for instants (an event's start and end). A mission's due_date is a
    calendar DATE stored at UTC midnight and read back by its date part;
    shifting that would move it a day.
    """
    dt = _parse_dt(value, field_name)
    if dt is None or dt.tzinfo is not None:
        return dt
    return dt.replace(tzinfo=user_tz(current_user)).astimezone(timezone.utc)


def _habit_end(args, current_user):
    """A habit's last day, from a date or from "for N days".

    The counting is done here because a model asked to add fifteen days to a
    date gets it wrong often enough to matter, and nobody would notice until
    the habit stopped on the wrong day.
    """
    if args.get("for_days") is not None:
        if args.get("target_date"):
            raise ValueError("Give a number of days or an end date, not both.")
        last = habit_schedule.last_day_of(local_today(current_user), args["for_days"])
        return datetime(last.year, last.month, last.day)
    return _parse_dt(args.get("target_date") or None, "target_date")


def _parse_dt(value, field_name):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"Invalid datetime for {field_name}: {value!r}")


READ_TOOLS = [
    {"name": "list_missions", "description": "List the user's missions AND get exact counts. Returns `missions` (filtered by `status`, default pending/active) plus `counts` {pending, completed, dismissed, total} computed server-side. For ANY 'how many missions' question, report the number straight from `counts` — never tally the list yourself. The default pending count matches the dashboard's Active Missions.",
     "parameters": {"type": "object", "properties": {
         "due_date": {"type": "string", "description": "ISO date to filter missions due on that day."},
         "status": {"type": "string", "enum": ["pending", "completed", "all"], "description": "Which missions to return (default pending). `counts` always covers everything regardless."},
     }}},
    {"name": "get_mission", "description": "One mission in full, by id. The way to re-read a mission's notes, subtasks or location after writing them — list_missions is a summary and a long board does not need fetching whole to answer a question about one row.",
     "parameters": {"type": "object", "properties": {
         "mission_id": {"type": "integer"},
     }, "required": ["mission_id"]}},
    {"name": "list_library", "description": "Everything the user is working through: books, courses, labs, sets of challenges. Each carries `done`, `total`, `remaining` and `percent` in its own unit, plus the habit moving it. `total` and `percent` are null when the length is unknown, which is a real answer and not a gap — never invent one. A material moves ONLY through its linked habit, so to add progress, log an amount against that habit.",
     "parameters": {"type": "object", "properties": {
         "include_finished": {"type": "boolean", "description": "Default true. Finished things stay in the library."},
     }}},
    {"name": "get_material", "description": "One thing in the library and where it stands, with the habit working through it.",
     "parameters": {"type": "object", "properties": {
         "material_id": {"type": "integer"},
     }, "required": ["material_id"]}},
    {"name": "list_habits", "description": "List the user's habits with their streaks and a short adherence summary. A streak is only what is unbroken RIGHT NOW, and it reads a deliberate rest and a collapse identically — for how a habit has actually been going, read get_habit_history.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "get_habit_history", "description": "One month of a habit's actual record, day by day — the thing to read when asked how a habit is REALLY going. The streak says only what is unbroken right now; this says what happened. Each day carries a `state`, and only `missed` is a failure: `rested` is a rest the user called deliberately, `not_due` is a day the habit never asked for, `before` predates the habit existing, and `upcoming` includes today, which is still running. Never describe any of those four as a miss or a gap — report `missed_this_month` for that. `check_in_rate` is out of the occasions that actually asked, rest days excluded, and is null (NOT 0) when nothing was due yet.",
     "parameters": {"type": "object", "properties": {
         "habit_id": {"type": "integer"},
         "month": {"type": "string", "description": "YYYY-MM. Defaults to the current month in the user's timezone."},
     }, "required": ["habit_id"]}},
    {"name": "get_habit_rest_days", "description": "The days the user deliberately rested this habit, newest first, with whatever reason they gave. A rest is a decision they made, never a lapse — read these before saying anything about a gap in a habit.",
     "parameters": {"type": "object", "properties": {
         "habit_id": {"type": "integer"},
         "limit": {"type": "integer", "description": "How many to return, newest first. Defaults to 60."},
     }, "required": ["habit_id"]}},
    {"name": "get_focus_day", "description": "Every focus block that touched one local day, in order, with what each was on. THE tool for \"what did I actually do yesterday?\" — it is the record of the day, where get_focus_stats is only a total. Blocks are already placed on the user's own clock; never convert times yourself.",
     "parameters": {"type": "object", "properties": {
         "day": {"type": "string", "description": "YYYY-MM-DD. Defaults to today in the user's timezone."},
     }}},
    {"name": "list_focus_sessions", "description": "The focus session log, newest first, each with its length and the mission or habit it was on. Use it to talk about particular sessions; use get_focus_stats for totals and get_focus_day for one day laid out in order.",
     "parameters": {"type": "object", "properties": {
         "limit": {"type": "integer", "description": "1-100. Defaults to 20."},
         "offset": {"type": "integer", "description": "Skip this many, for going further back."},
     }}},
    {"name": "get_day_stats", "description": "What one day asked of them and what came of it: how many missions were due, how many were kept, on time or late, and the breakdown by type and tag. `completion_rate` is out of what was due that day — report it as given and never recompute it.",
     "parameters": {"type": "object", "properties": {
         "day": {"type": "string", "description": "YYYY-MM-DD. Defaults to today in the user's timezone."},
     }}},
    {"name": "get_year_activity", "description": "A whole year, day by day: focus minutes and things finished. Sparse — only days with something in them come back, so a quiet year is a short answer, not an error. This is for questions about a year or a season; for one day use get_day_stats or get_focus_day rather than fetching a year and picking through it.",
     "parameters": {"type": "object", "properties": {
         "year": {"type": "integer", "description": "Four digits, 2000-2100."},
     }, "required": ["year"]}},
    {"name": "get_setup_state", "description": "How this user is set up: whether Telegram is linked, their timezone and what to call them, which tracks are switched on, and whether an AI provider is configured. Read it BEFORE promising that a briefing or a reminder will arrive — those are delivered over Telegram and nowhere else, so if `telegram_linked` is false the thing you just scheduled will reach nobody, and saying so is the honest answer to \"will that reach me?\". Never contains their API key.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "get_finance_overview", "description": "The money picture WITHOUT individual transactions: every account with its balance, the category tree, and income/expense/net so far this budget month. Read this first — it is the right answer to almost any question about money, and it shows you the categories you are allowed to file into. Every figure arrives written out in `said` (\"599 000,00 UZS\") — quote THAT, exactly as given. The `*_minor` integers beside it are the raw stored units, a hundred times larger, and are there for the system, not for you: saying one aloud reports a month's spending as a hundred months of it. If `month_to_date` has no `income`/`expense`/`net`, their currencies genuinely do not add up — give the `by_currency` lines instead and never sum them yourself.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "get_money_shape", "description": "What a NORMAL month costs this person and what a BAD one costs, worked out from their own complete budget months. The right answer to \"how much should I keep in cash\", \"what does a normal month cost me\", \"could I absorb a bad month\" and anything else about a buffer or a safety net — never answer one of those from a rule of thumb. Returns `basis`: \"history\" when there is enough record to read, \"thin\" when there are too few months (say so and name `periods`, do not substitute a figure from anywhere else), or \"mixed_currencies\" when their accounts span currencies with none set as the main one. On \"history\" you get `normal_month` (the median month\u2019s spending), `worst_month`, `normal_income`, `leanest_income`, `bad_month` (the worst spending met by the leanest earnings \u2014 a construction, not a month that happened, so call it that), `worst_actual` (the real month that cost them most, which DID happen), `on_hand` (cash and bank only), `covered`, `shortfall`, and `spike_ratio` \u2014 what their worst month cost as a multiple of a normal one, which is the one rule you are allowed to quote. Every figure arrives written out in `said`; quote that and never a `minor` integer. `periods` is how many months it rests on and belongs in your answer.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "list_goals", "description": "Things they are saving for, with how far along each one is. Use it for \"how is the car fund going\", \"when can I afford it\", \"am I on track\". Each goal carries `saved`, `target` and `remaining` already written out in `said`, plus `progress` (0 to 1). `pace` says how fast it is actually going: basis \"history\" gives `monthly_surplus` and `months_to_target`; basis \"thin\" means there are too few complete months to say — tell them that rather than estimating; basis \"other_currency\" means the goal is not in their main currency, so the progress is exact but a number of months is not something anyone can honestly give. `verdict` appears when they set a date: `required_monthly` is what it demands, and `cleared_in` out of `out_of` is how many of their recent months actually reached that — SAY BOTH, because a figure they have never once managed is a different answer from one they clear most months.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "create_goal", "description": "Start saving for something. Needs a name, a target amount in real money (not minor units), and the currency. `account_ids` are the accounts that count toward it — EVERY one must already be in the goal's currency, so read get_finance_overview first and pick accounts that match. A target date is optional and should stay empty unless they named one; a goal with no date is the commonest kind and inventing a deadline for them is not your business. The goal holds no money and moves none: it only watches accounts they already have.",
     "parameters": {"type": "object", "properties": {
         "name": {"type": "string", "description": "What they are saving for, in their words. \"The car\", \"Wedding\"."},
         "amount": {"type": "number", "description": "The target, in real money as they would say it: 18000 means eighteen thousand."},
         "currency": {"type": "string", "description": "Three-letter code. Must match the accounts given."},
         "target_date": {"type": "string", "description": "YYYY-MM-DD. Only if they named one."},
         "account_ids": {"type": "array", "items": {"type": "integer"}, "description": "Accounts that count toward it, from get_finance_overview."},
     }, "required": ["name", "amount", "currency"]}},
    {"name": "update_goal", "description": "Change a goal: its name, its target, its date, or which accounts count toward it. Pass only what is changing. `clear_target_date` takes a date off without setting a new one. The currency cannot be changed — making a new goal is the honest way to switch it, because the attached accounts are in the old one.",
     "parameters": {"type": "object", "properties": {
         "goal_id": {"type": "integer"},
         "expected_title": {"type": "string", "description": "The exact name of the goal you believe you are changing, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ."},
         "name": {"type": "string"},
         "amount": {"type": "number", "description": "A new target, in real money."},
         "target_date": {"type": "string", "description": "YYYY-MM-DD."},
         "clear_target_date": {"type": "boolean", "description": "Take the date off."},
         "account_ids": {"type": "array", "items": {"type": "integer"}, "description": "Replaces the whole set, so include the ones that are staying."},
     }, "required": ["goal_id", "expected_title"]}},
    {"name": "list_transactions", "description": "Individual money records, newest first. Only when they ask about particular transactions — 'what did I spend on Tuesday', 'find that transfer'. For anything about totals, balances or a month, use get_finance_overview instead: these rows are the most private thing on the board and there is no reason to pull a merchant-by-merchant list to answer a question about a sum.",
     "parameters": {"type": "object", "properties": {
         "start": {"type": "string", "description": "YYYY-MM-DD, inclusive."},
         "end": {"type": "string", "description": "YYYY-MM-DD, inclusive."},
         "limit": {"type": "integer", "description": "1-100. Defaults to 20."},
     }}},
    {"name": "list_upcoming_events", "description": "List calendar events that have not finished yet, soonest first. Each event carries `starts`/`ends` already converted to the user's own clock — read those, never convert `start_time` yourself. Use `days` for 'this week' or 'today', and `include_past` only when they ask about events that have already happened.",
     "parameters": {"type": "object", "properties": {
         "days": {"type": "integer", "description": "Only events starting within this many days from now."},
         "include_past": {"type": "boolean", "description": "Include events that have already finished. Default false."},
     }}},
    {"name": "list_notes", "description": "List notes. Optional substring search over title/body and sort.",
     "parameters": {"type": "object", "properties": {
         "search": {"type": "string", "description": "Substring to match in title or body."},
         "sort": {"type": "string", "enum": ["updated", "created", "title"]},
     }}},
    {"name": "list_countdowns", "description": "List countdowns, soonest first, with days_remaining.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "list_recent_logs", "description": "List recent activity log entries.",
     "parameters": {"type": "object", "properties": {
         "limit": {"type": "integer", "description": "Max entries (default 50)."},
         "start_date": {"type": "string", "description": "ISO datetime lower bound."},
         "end_date": {"type": "string", "description": "ISO datetime upper bound."},
     }}},
    {"name": "review_loose_ends", "description": "Everything on the board that is missing the one field that gives it traction: open missions with no date, habits with no cue, notes gone cold. Returns the items, why each gap matters and the question worth asking. Use it when they ask what needs attention, when a list feels stale, or before offering to tidy up. These are offers, never demands — one kind at a time, named items, and 'leave it' is a complete answer.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "find_on_board", "description": "Find anything the user has, by whatever they called it — a mission, habit, note, event or countdown. Matching is generous about wording, articles, typos and language, so use this whenever they refer to something by name instead of listing everything and matching by eye. Returns id, kind, exact stored title and a match score. ALWAYS use the returned exact title as expected_title when you then act on it. If nothing matches, list that kind of item and read the titles yourself before telling them it does not exist.",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string", "description": "What the user called it, in their words."},
         "kinds": {"type": "array", "items": {"type": "string", "enum": ["mission", "habit", "note", "event", "countdown"]},
                   "description": "Optional filter. Omit to search everything."},
     }, "required": ["query"]}},
    {"name": "suggest_focus_length", "description": "How long to suggest this user focuses for, based on their OWN completed sessions. Returns {minutes, basis, sessions}: basis='history' means it is their real median, basis='default' means they have too little record yet and the number is only a starting point — say which it is. There is no universally correct session length, so never quote 25 minutes, 52/17, 90 minutes or any other stock figure as if it were established.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "get_active_focus_session", "description": "Check whether a focus session is currently running, with elapsed and (for timed sessions) remaining minutes. Use for 'am I focusing?', 'how long left?'.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "get_focus_stats", "description": "Focus statistics for a period.",
     "parameters": {"type": "object", "properties": {
         "period": {"type": "string", "enum": ["day", "week", "month", "year", "all"]},
     }}},
    {"name": "get_profile", "description": "The user's profile: points and bat level.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "alfred_list_memory_topics", "description": "List Alfred's private memory topics (titles + one-line descriptions only). Call first to see what is already known before reading further or writing.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "alfred_recall", "description": "Search Alfred's private memory notes by title/body match. Returns matching bodies. Never includes the user's own notes.",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string", "description": "Substring to match in memory title or body."},
     }, "required": ["query"]}},
    {"name": "show_focus_chart", "description": "Send the user an image chart of their focus time over the last 7 days (bars per day, total, streak). Use when they ask to see/visualise their focus or a weekly focus summary.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "get_briefings", "description": "Show the user's morning/night briefing settings: whether each is on, its time, which sections it includes, and news topics. Use when they ask about their briefings or before editing one.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "list_reminders", "description": "List the user's reminders (message, schedule, enabled), each with `consecutive_ignored` and `suspended`. A suspended one stopped itself after going unanswered repeatedly — it is still saved, and resuming it unchanged would only repeat what did not work.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "reminder_history", "description": "How a reminder has actually been going: each occurrence with its outcome (done / skipped / snoozed / ignored), plus counts. 'ignored' means it was sent and never answered either way. Read this BEFORE suggesting anything about a reminder — whether it is working is a fact you can check, not something to guess at.",
     "parameters": {"type": "object", "properties": {
         "reminder_id": {"type": "integer"},
         "limit": {"type": "integer", "description": "How many recent occurrences. Default 30."},
     }, "required": ["reminder_id"]}},
    {"name": "list_work", "description": "The work you were given: what is being done, what is finished and whether it needs an answer, and the regular jobs with their days and times.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "get_nudge_settings", "description": "Show how you check in on the user unprompted: whether it's on, their quiet hours, and the daily limit. Read before changing it.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "show_daily_brief", "description": "Send the user a daily brief card (image): missions due today, habits still to do, next calendar event and countdown, points and level. Use for 'my day', 'daily brief', 'what's on today', 'morning summary'.",
     "parameters": {"type": "object", "properties": {}}},
]

WRITE_TOOLS = [
    {"name": "add_material", "description": "Add something finite to work through. `unit` is what one of it is called — pages, videos, labs, challenges. `total` may be omitted when the length is genuinely unknown; do not guess one. `opening` is how much was already done before tracking started. This links no habit: use link_habit_to_material after, with a habit that counts the SAME unit.",
     "parameters": {"type": "object", "properties": {
         "title": {"type": "string"},
         "unit": {"type": "string"},
         "kind": {"type": "string", "description": "book, course, training, ctf — free text."},
         "author": {"type": "string"},
         "total": {"type": "number"},
         "opening": {"type": "number"},
     }, "required": ["title", "unit"]}},
    {"name": "link_habit_to_material", "description": "Point a quantified habit at something in the library, so its amounts move it. The habit must count the same unit, must have a goal, must not already be working through something else, and the material must not be finished. One habit to one material.",
     "parameters": {"type": "object", "properties": {
         "material_id": {"type": "integer"},
         "habit_id": {"type": "integer"},
     }, "required": ["material_id", "habit_id"]}},
    {"name": "unlink_habit_from_material", "description": "Stop a habit moving a material. Nothing already counted is lost. This is also the step before a linked habit can be deleted.",
     "parameters": {"type": "object", "properties": {
         "material_id": {"type": "integer"},
     }, "required": ["material_id"]}},
    {"name": "resume_reminder", "description": "Un-suspend a reminder that stopped itself. Only after the user has said what should change about it — resuming one unchanged puts back exactly the thing they were already ignoring. Change the time or the wording first if that is what they asked for.",
     "parameters": {"type": "object", "properties": {
         "reminder_id": {"type": "integer"},
     }, "required": ["reminder_id"]}},
    {"name": "create_mission", "description": "Create a new mission. Ask first for priority and due date when missing; other fields optional.",
     "parameters": {"type": "object", "properties": {
         "title": {"type": "string"}, "description": {"type": "string"},
         "due_date": {"type": "string", "description": "ISO datetime."},
         "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
         "tags": {"type": "string", "description": "Comma-separated tags."},
         "location": {"type": "string"}, "notes": {"type": "string", "description": "Mission intel."},
         "subtasks": {"type": "string", "description": "JSON array of {title, done}."},
         "is_pinned": {"type": "boolean"},
         "list": {"type": "string", "description": "The NAME of the list this belongs in, as the user says it. Omit, or 'Inbox', for unfiled. Must already exist — use get_lists to see them and create_list to add one."},
         "section": {"type": "string", "description": "The NAME of a section WITHIN that list. Needs `list` too. Omit to put it straight in the list."},
     }, "required": ["title"]}},
    {"name": "create_missions", "description": "Create SEVERAL missions at once in a single call. ALWAYS use this (not repeated create_mission) when the user lists more than one mission in a message. Duplicates of existing or repeated titles are skipped automatically. Don't ask about each one — apply sensible defaults (priority medium, no due date unless stated) and report what you added.",
     "parameters": {"type": "object", "properties": {
         "missions": {"type": "array", "description": "The missions to create.", "items": {
             "type": "object", "properties": {
                 "title": {"type": "string"},
                 "description": {"type": "string"},
                 "due_date": {"type": "string", "description": "ISO datetime."},
                 "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
                 "tags": {"type": "string", "description": "Comma-separated tags."},
                 "location": {"type": "string"}, "notes": {"type": "string"},
                 "list": {"type": "string", "description": "The NAME of the list this belongs in. Omit for unfiled."},
                 "section": {"type": "string", "description": "The NAME of a section within that list."},
             }, "required": ["title"]}},
     }, "required": ["missions"]}},
    {"name": "complete_mission", "description": "Mark a mission completed (awards points).",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."}, 
         "mission_id": {"type": "integer"},
     }, "required": ["mission_id"]}},
    {"name": "update_list", "description": "Rename a list or change its colour. Identify it by its CURRENT name, from get_lists. Does not touch the missions in it.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact name of the record you believe you are acting on, copied from a get_lists you have JUST read. The system compares it with the real record and refuses if they differ, so a mix-up between two lines of that list is caught rather than acted on."}, 
         "list": {"type": "string", "description": "The list's current NAME."},
         "name": {"type": "string", "description": "Its new name."},
         "color": {"type": "string", "description": "A new colour."},
     }, "required": ["list"]}},
    {"name": "rename_section", "description": "Rename a section inside one of their lists. Identify both by name, from get_lists. Does not touch the missions in it.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact name of the record you believe you are acting on, copied from a get_lists you have JUST read. The system compares it with the real record and refuses if they differ, so a mix-up between two lines of that list is caught rather than acted on."}, 
         "list": {"type": "string", "description": "The NAME of the list the section is in."},
         "section": {"type": "string", "description": "The section's current NAME."},
         "name": {"type": "string", "description": "Its new name."},
     }, "required": ["list", "section", "name"]}},
    {"name": "update_mission", "description": "Update an existing mission's fields (due date, priority, title, etc).",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."}, 
         "mission_id": {"type": "integer"},
         "title": {"type": "string"}, "description": {"type": "string"},
         "due_date": {"type": "string", "description": "ISO datetime."},
         "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
         "tags": {"type": "string"}, "location": {"type": "string"},
         "notes": {"type": "string"}, "subtasks": {"type": "string"},
         "is_pinned": {"type": "boolean"}, "is_dismissed": {"type": "boolean"},
         "list": {"type": "string", "description": "Move it to this list, by NAME. 'Inbox' takes it out of whatever list it is in."},
         "section": {"type": "string", "description": "Move it to this section of its list, by NAME. 'none' takes it out of its section but leaves it in the list."},
     }, "required": ["mission_id"]}},
    {"name": "reopen_mission", "description": "Move a completed mission back to an open status, for when they say they ticked something by mistake. This TAKES BACK the points the completion awarded, so say so. Not for abandoning a mission — that is update_mission with is_dismissed.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."}, 
         "mission_id": {"type": "integer"},
         "status": {"type": "string", "enum": ["pending", "active"], "description": "What to reopen it as. Defaults to pending."},
     }, "required": ["mission_id"]}},
    {"name": "log_expense", "description": "Record money spent. Name the account it came out of; if they only have one, you may leave it out. File it under the most specific category that genuinely fits — the subcategory, not its parent, when one matches. If NOTHING fits, leave the category out: a record with no category is visible and fixable in one tap, while a wrong one is invisible and quietly poisons every report. Never pick a near-miss to avoid an empty field.",
     "parameters": {"type": "object", "properties": {
         "amount": {"type": "string", "description": "The amount in the account's OWN currency, as the person said it — \"45000\", \"12.50\". Not minor units: the system converts, and it refuses rather than rounds. Never a negative number; the kind of record carries the direction."},
         "from_account": {"type": "string", "description": "The account it came out of, by name as they say it (\"Cash\", \"Humo\"). An id works too. Omit it only when they have exactly one account."},
         "category": {"type": "string", "description": "The expense category, by name — a subcategory name such as \"Clothes\" or \"Lunch\" where one fits. Leave it out rather than guessing."},
         "note": {"type": "string", "description": "What it was, in their words. At most 200 characters."},
         "when": {"type": "string", "description": "YYYY-MM-DD. Defaults to today on their own clock."},
     }, "required": ["amount", "from_account"]}},
    {"name": "read_receipt", "description": "They have sent a PHOTOGRAPH of a receipt, cheque or bill and want it logged. Read the picture, then call this with what you actually read. It does NOT write the record: it stages it and asks them to confirm, because the figure came out of a picture rather than out of their mouth. Never call it for anything but an image they just sent. If you cannot read the total, do not call it at all — say which part defeated you and ask them.",
     "parameters": {"type": "object", "properties": {
         "kind": {"type": "string", "enum": ["expense", "income"], "description": "Almost always expense. A receipt records a dealing with somebody else, so it is never a transfer."},
         "amount": {"type": "string", "description": "The TOTAL actually printed on it, in the account's own currency — not a subtotal, not a line item, not the change given. If two numbers are both plausible as the total, do not choose: leave this out, name both to them, and ask."},
         "when": {"type": "string", "description": "YYYY-MM-DD, the date printed on the receipt. Omit it if the receipt does not show one or you cannot read it — and then say so in could_not_read, because today is a guess, not a reading."},
         "from_account": {"type": "string", "description": "For an expense: which account it came out of, if the receipt says (a card's last digits, \"CASH\"). Omit it when they have exactly one account, or when you cannot tell."},
         "to_account": {"type": "string", "description": "For an income: which account it landed in."},
         "category": {"type": "string", "description": "The category the merchant and the items suggest, by name. Leave it out rather than guessing — an uncategorised record is visible and fixable, a wrongly categorised one is not."},
         "note": {"type": "string", "description": "The merchant, and what was bought if the receipt makes it plain. Their words where you have them, at most 200 characters."},
         "could_not_read": {"type": "array", "items": {"type": "string", "enum": ["amount", "date", "merchant", "category", "account"]}, "description": "Every field you did NOT genuinely read off the picture — blurred, cut off, absent, or ambiguous. This is not an admission of failure, it is the point: what you name here is shown to them as yours rather than the receipt's, so they know what to check. Inventing a confident date is a worse outcome than saying you could not see one."},
     }, "required": ["kind", "amount"]}},
    {"name": "log_income", "description": "Record money received. Name the account it landed in; if they only have one, you may leave it out. Same category rule as log_expense: the most specific one that truly fits, or none at all.",
     "parameters": {"type": "object", "properties": {
         "amount": {"type": "string", "description": "The amount in the account's OWN currency, as the person said it — \"45000\", \"12.50\". Not minor units: the system converts, and it refuses rather than rounds. Never a negative number; the kind of record carries the direction."},
         "to_account": {"type": "string", "description": "The account it landed in, by name as they say it. An id works too. Omit it only when they have exactly one account."},
         "category": {"type": "string", "description": "The income category, by name. Leave it out rather than guessing."},
         "note": {"type": "string"},
         "when": {"type": "string", "description": "YYYY-MM-DD. Defaults to today on their own clock."},
     }, "required": ["amount", "to_account"]}},
    {"name": "update_transaction", "description": "Correct a money record that is already there — \"that bus one was 8 000, not 6 000\", \"the clothes went under Food, it should be Clothes\". Send ONLY the fields that change; everything you leave out stays as it is. Read the record first with list_transactions so you are correcting the one they mean. Prefer this to deleting and re-logging: a delete throws away the receipt photo attached to the row.",
     "parameters": {"type": "object", "properties": {
         "expected_title": {"type": "string", "description": "How the record reads in the list you JUST read, e.g. 'expense of 6000.00 UZS — Bus'. The system compares it with the real record and refuses if they differ, so never guess an id from memory."},
         "transaction_id": {"type": "integer"},
         "amount": {"type": "string", "description": "The new amount in the account's own currency, as they say it. Never negative — the kind carries the direction."},
         "category": {"type": "string", "description": "The new category, by name. Send an empty string to clear it."},
         "from_account": {"type": "string", "description": "The account it came out of, by name."},
         "to_account": {"type": "string", "description": "The account it landed in, by name."},
         "when": {"type": "string", "description": "YYYY-MM-DD."},
         "note": {"type": "string"},
         "kind": {"type": "string", "enum": ["income", "expense", "transfer"], "description": "Only when they say the record is the wrong sort entirely. Changing it rearranges which accounts the record may have, so send the accounts with it."},
     }, "required": ["transaction_id", "expected_title"]}},
    {"name": "log_transfer", "description": "Record money moved between two of their own accounts — paying a card off is this, not an expense. A transfer has no category, because moving your own money is not spending and counting it would double it in every report. Both accounts must be in the same currency.",
     "parameters": {"type": "object", "properties": {
         "amount": {"type": "string", "description": "The amount in the account's OWN currency, as the person said it — \"45000\", \"12.50\". Not minor units: the system converts, and it refuses rather than rounds. Never a negative number; the kind of record carries the direction."},
         "from_account": {"type": "string", "description": "The account it leaves, by name."},
         "to_account": {"type": "string", "description": "The account it arrives in, by name."},
         "fee": {"type": "string", "description": "Commission taken out of the amount on the way, in the same currency. The amount is what leaves the sending account; the receiving one gains the amount less this. Must be less than the amount."},
         "note": {"type": "string"},
         "when": {"type": "string", "description": "YYYY-MM-DD. Defaults to today on their own clock."},
     }, "required": ["amount", "from_account", "to_account"]}},
    {"name": "create_section", "description": "Create a section inside one of their lists. Only when they asked for one.",
     "parameters": {"type": "object", "properties": {
         "list": {"type": "string", "description": "The NAME of the list it goes in."},
         "name": {"type": "string"},
     }, "required": ["list", "name"]}},
    {"name": "get_lists", "description": "The user's mission lists, with how many open missions are in each. Read this before filing a mission into a list by name.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "create_list", "description": "Create a new mission list. Only when the user has asked for one — do not invent lists to tidy their board.",
     "parameters": {"type": "object", "properties": {
         "name": {"type": "string"},
         "color": {"type": "string", "description": "Hex colour, optional."},
     }, "required": ["name"]}},
    {"name": "create_habit", "description": "Create a new habit. Ask for a `cue` if they have not given one — it matters more than any other field.",
     "parameters": {"type": "object", "properties": {
         "name": {"type": "string"}, "description": {"type": "string"},
         "frequency": {"type": "string", "enum": ["daily", "weekly", "monthly", "interval"]},
         "cue": {"type": "string", "description": "When and where this will actually happen, in their own words — 'after I put the kettle on', 'at the desk before email'. Naming a specific trigger is the single most effective thing you can attach to a habit, so ask for one when creating it. Keep the trigger fixed but never enforce a narrow clock window."},
         "minimum_viable": {"type": "string", "description": "The two-minute version, in THEIR words: 'put the shoes on', 'one page', 'five press-ups'. On a day the full thing is out of reach, doing this still starts the cue and closes the reward, and that loop is the thing being built. Ask for it; do not invent one."},
         "goal": {"type": "number", "description": "Turn this into a habit that counts rather than one that is ticked: 5 pages, 2.5 km, 8 glasses. Only when they said an amount — most habits should stay a tick, and `minimum_viable` is the better tool for one that keeps failing. 0 turns a counting habit back into a tick."},
         "step": {"type": "number", "description": "What one tap adds, if they want to log it in parts: 1 page at a time toward 5. Leave it out and a tap logs the whole goal. Cannot be bigger than the goal."},
         "unit": {"type": "string", "description": "What is being counted, in their own word: pages, km, glasses, minutes. Short, lower case, no number in it."},
         "entry_mode": {"type": "string", "enum": ["auto", "manual", "all"], "description": "How they add to it: auto (a tap adds one step), manual (they type the amount), all (a tap logs the whole goal at once). Defaults to auto."},
              "weekdays": {"type": "string", "description": "weekly only: which days, e.g. 'Mon,Thu' or '0,3' (Mon=0). ASK which days rather than leaving it out — 'every week' with no day means the habit shows as outstanding all seven days until it is ticked once, which is almost never what someone means."},
         "day_of_month": {"type": "integer", "description": "monthly only: 1-31. The 31st is clamped to the month's last day, so it still happens in February."},
         "interval_days": {"type": "integer", "description": "interval only: every N days, counted from the day the habit was created."},
         "times_per_period": {"type": "integer", "description": "\"N times a week\", whichever days they land on — the keepable version of a habit somebody does not want pinned to fixed days. Use this OR weekdays, never both: naming the days already says how many. Omit for once per period. Not for an 'interval' habit, which happens once each time it comes round."},
         "target_date": {"type": "string", "description": "The last day it asks for anything, YYYY-MM-DD. Only if they named a date. Leave both out and it keeps going."},
         "for_days": {"type": "integer", "description": "How many days it should last, counting today as day 1 — for 'read for 15 days'. Pass their number and never work the date out yourself; the system does. Use this OR target_date."},
}, "required": ["name"]}},
    {"name": "check_in_habit", "description": "Check in to a habit (streak + points).",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."}, 
         "habit_id": {"type": "integer"},
     }, "required": ["habit_id"]}},
    {"name": "log_habit_amount", "description": "Log an amount against a habit that counts rather than ticks — three pages, 2 km, two glasses. Use this instead of check_in_habit whenever the habit has a `goal`. Partial progress is real and is recorded, but it earns nothing and keeps nothing until the amount REACHES the goal: say what the total now stands at against the goal, never that the day is done when it is not. To correct a mistyped amount use mode `set`, which replaces that day's total — never a negative amount.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."},
         "habit_id": {"type": "integer"},
         "amount": {"type": "number", "description": "How much, in the habit's own unit. Leave it out to log one step, which is what a tap does."},
         "on": {"type": "string", "description": "Their local day as YYYY-MM-DD, for something they did and did not log. Omit for today. Never a day that has not happened."},
         "mode": {"type": "string", "enum": ["add", "set"], "description": "add (default) puts this on top of what is already logged that day. set replaces that day's total — the way to fix a number typed wrong."},
     }, "required": ["habit_id"]}},
    {"name": "rest_habit", "description": "Mark a habit as deliberately rested for a day. A planned rest is NOT a failure: the occasion leaves the adherence denominator instead of counting against them, and the run steps over it rather than breaking. Offer this when somebody is ill, travelling or has decided to take a day — it is the honest alternative to either a broken streak or a dishonest check-in. Never use it to paper over a day they simply missed: that is their record, and quietly rewriting it would make every other number meaningless.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."},
         "habit_id": {"type": "integer"},
         "on": {"type": "string", "description": "Their local day as YYYY-MM-DD. Omit for today."},
         "note": {"type": "string", "description": "Why, in their words — 'ill', 'travelling'. Only if they said."},
     }, "required": ["habit_id"]}},
    {"name": "unrest_habit", "description": "Take back a rest day, so the occasion counts again.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."},
         "habit_id": {"type": "integer"},
         "on": {"type": "string", "description": "Their local day as YYYY-MM-DD. Omit for today."},
     }, "required": ["habit_id"]}},
    {"name": "update_habit", "description": "Update an existing habit's name, description, frequency, cue or minimum_viable. Shrinking a habit that keeps failing (a smaller version, a gentler frequency) is a legitimate fix — offer it, never impose it.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."}, 
         "habit_id": {"type": "integer"},
         "name": {"type": "string"}, "description": {"type": "string"},
         "frequency": {"type": "string", "enum": ["daily", "weekly", "monthly", "interval"]},
         "cue": {"type": "string", "description": "When and where this will actually happen, in their own words — 'after I put the kettle on', 'at the desk before email'. Naming a specific trigger is the single most effective thing you can attach to a habit, so ask for one when creating it. Keep the trigger fixed but never enforce a narrow clock window. Pass an empty string to clear it."},
         "minimum_viable": {"type": "string", "description": "The two-minute version, in THEIR words: 'put the shoes on', 'one page', 'five press-ups'. On a day the full thing is out of reach, doing this still starts the cue and closes the reward, and that loop is the thing being built. Ask for it; do not invent one."},
         "goal": {"type": "number", "description": "Turn this into a habit that counts rather than one that is ticked: 5 pages, 2.5 km, 8 glasses. Only when they said an amount — most habits should stay a tick, and `minimum_viable` is the better tool for one that keeps failing. 0 turns a counting habit back into a tick."},
         "step": {"type": "number", "description": "What one tap adds, if they want to log it in parts: 1 page at a time toward 5. Leave it out and a tap logs the whole goal. Cannot be bigger than the goal."},
         "unit": {"type": "string", "description": "What is being counted, in their own word: pages, km, glasses, minutes. Short, lower case, no number in it."},
         "entry_mode": {"type": "string", "enum": ["auto", "manual", "all"], "description": "How they add to it: auto (a tap adds one step), manual (they type the amount), all (a tap logs the whole goal at once). Defaults to auto."},
         "target_date": {"type": "string", "description": "The last day it asks for anything, YYYY-MM-DD. Only if they named a date. Leave both out and it keeps going."},
         "for_days": {"type": "integer", "description": "How many days it should last, counting today as day 1 — for 'read for 15 days'. Pass their number and never work the date out yourself; the system does. Use this OR target_date."},
         "clear_target_date": {"type": "boolean", "description": "Take the end date off, so the habit carries on."},
              "weekdays": {"type": "string", "description": "weekly only: which days, e.g. 'Mon,Thu' or '0,3' (Mon=0). ASK which days rather than leaving it out — 'every week' with no day means the habit shows as outstanding all seven days until it is ticked once, which is almost never what someone means."},
         "day_of_month": {"type": "integer", "description": "monthly only: 1-31. The 31st is clamped to the month's last day, so it still happens in February."},
         "interval_days": {"type": "integer", "description": "interval only: every N days, counted from the day the habit was created."},
         "times_per_period": {"type": "integer", "description": "\"N times a week\", whichever days they land on — the keepable version of a habit somebody does not want pinned to fixed days. Use this OR weekdays, never both: naming the days already says how many. Omit for once per period. Not for an 'interval' habit, which happens once each time it comes round."},
}, "required": ["habit_id"]}},
    {"name": "create_event", "description": "Create a calendar event. Ask for the start time when it is missing. For something that repeats every week (a class, a course), pass repeat_weekly_until: one call per weekly slot puts EVERY week on the calendar and returns how many it made.",
     "parameters": {"type": "object", "properties": {
         "title": {"type": "string"}, "start_time": {"type": "string", "description": "ISO datetime. Write it on the user's own clock, with no timezone suffix (2026-11-10T15:00 means 3pm where they are). Add an offset only if they actually named another zone."},
         "description": {"type": "string"}, "end_time": {"type": "string", "description": "ISO datetime, on the user's clock like start_time. Must not be before it."},
         "color": {"type": "string"}, "mission_id": {"type": "integer", "description": "Link to a mission."},
         "repeat_weekly_until": {"type": "string", "description": "YYYY-MM-DD, the last day it may fall on. Repeats every 7 days from start_time at the same clock time."},
     }, "required": ["title", "start_time"]}},
    {"name": "update_event", "description": "Update an existing calendar event.",
     "parameters": {"type": "object", "properties": {
         "event_id": {"type": "integer"},
         "title": {"type": "string"}, "description": {"type": "string"},
         "start_time": {"type": "string", "description": "ISO datetime on the user's own clock, no timezone suffix."},
         "end_time": {"type": "string", "description": "ISO datetime on the user's own clock. Must not be before the start."},
         "color": {"type": "string"}, "mission_id": {"type": "integer"},
     }, "required": ["event_id"]}},
    {"name": "create_note", "description": "Create a note.",
     "parameters": {"type": "object", "properties": {
         "title": {"type": "string"}, "body": {"type": "string"},
         "category": {"type": "string"}, "tags": {"type": "string", "description": "Comma-separated."},
     }, "required": ["title"]}},
    {"name": "update_note", "description": "Partially update a note.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the record you believe this id refers to, copied from a list you have JUST read. The system compares it with the real record and refuses if they differ."}, 
         "note_id": {"type": "integer"}, "title": {"type": "string"},
         "body": {"type": "string"}, "category": {"type": "string"},
         "tags": {"type": "string", "description": "Comma-separated."},
         "is_pinned": {"type": "boolean"},
     }, "required": ["note_id"]}},
    {"name": "toggle_pin", "description": "Toggle a note's pinned state.",
     "parameters": {"type": "object", "properties": {
         "note_id": {"type": "integer"},
     }, "required": ["note_id"]}},
    {"name": "alfred_remember", "description": "Write or update one of Alfred's private memory notes (upsert by exact title). One note per topic — update the existing topic note rather than creating near-duplicates. Only store what the user actually stated, never inferences.",
     "parameters": {"type": "object", "properties": {
         "title": {"type": "string", "description": "Clear, specific topic title."},
         "content": {"type": "string", "description": "The stated fact, verbatim-ish."},
     }, "required": ["title", "content"]}},
    {"name": "create_countdown", "description": "Create a countdown to a target date.",
     "parameters": {"type": "object", "properties": {
         "title": {"type": "string"}, "target_date": {"type": "string", "description": "ISO datetime on the user's own clock, no timezone suffix."},
     }, "required": ["title", "target_date"]}},
    {"name": "update_countdown", "description": "Update an existing countdown's title or target date.",
     "parameters": {"type": "object", "properties": {
         "countdown_id": {"type": "integer"},
         "title": {"type": "string"}, "target_date": {"type": "string", "description": "ISO datetime."},
     }, "required": ["countdown_id"]}},
    {"name": "set_briefing", "description": "Create or update a morning or night briefing that Alfred sends over Telegram on a schedule. Ask the user which kind, what time, and what to include before setting it. Briefings require a linked Telegram. Only pass fields the user specified; omitted toggles are left unchanged. To include news, set include_news true AND provide news_topics.",
     "parameters": {"type": "object", "properties": {
         "kind": {"type": "string", "enum": ["morning", "night"]},
         "enabled": {"type": "boolean"},
         "send_time": {"type": "string", "description": "HH:MM, 24-hour, in the user's timezone."},
         "include_missions": {"type": "boolean"}, "include_habits": {"type": "boolean"},
         "include_events": {"type": "boolean"}, "include_focus": {"type": "boolean"},
         "include_news": {"type": "boolean"},
         "news_topics": {"type": "string", "description": "Comma-separated topics, e.g. 'AI, cybersecurity, defense'. Required if include_news."},
     }, "required": ["kind"]}},
    {"name": "set_nudge_settings", "description": "Change how you check in unprompted. Use when they say things like 'check in on me less', 'stop messaging me', 'don't message me after 9', 'you can nudge me more'. Only pass what they asked to change.",
     "parameters": {"type": "object", "properties": {
         "enabled": {"type": "boolean", "description": "False stops all unprompted check-ins."},
         "quiet_start": {"type": "string", "description": "HH:MM local — start of quiet hours (no messages)."},
         "quiet_end": {"type": "string", "description": "HH:MM local — end of quiet hours."},
         "per_day": {"type": "integer", "description": "Max unprompted check-ins per day (1-10)."},
         "sort_small_late": {"type": "boolean", "description": "True lets you move up to two small late missions a day to a free day by yourself, before the morning brief, always told and always undoable. Only when they say so."},
         "work_overnight": {"type": "boolean", "description": "True lets you pick one mission a night that is writing, research or planning, do it, and have it ready in the morning. Only when they say so."},
     }}},
    {"name": "start_work", "description": "Do a piece of work for them in the background: research, a comparison, a draft, a study sheet, practice questions, a plan. The finished result is saved as a note and sent to them, usually within a few minutes. Use it when the answer needs more than a short reply, when they hand you a mission ('do number 2', 'you do it'), or to improve work you already did. With 'at' it becomes a regular job instead, done again on those days. It cannot send, book or buy anything.",
     "parameters": {"type": "object", "properties": {
         "title": {"type": "string", "description": "Short name, e.g. 'Compare three budget laptops'. Not needed with improve_job_id."},
         "instructions": {"type": "string", "description": "Everything needed to do it well, with what they said about it: purpose, length, level, language, limits. Whoever does it cannot see this chat."},
         "mission_id": {"type": "integer", "description": "The mission it is for, if there is one on the board."},
         "improve_job_id": {"type": "integer", "description": "Do an earlier job again with changes, or with the answer to your question. Put what they said in instructions."},
         "at": {"type": "string", "description": "Regular work only: HH:MM, their time."},
         "weekdays": {"type": "string", "description": "Regular work only: e.g. 'Mon,Thu'. Leave out for every day."},
     }}},
    {"name": "stop_work", "description": "Stop a job that is still being done (job_id), or a regular job so it does not come round again (regular_id). Ids come from list_work.",
     "parameters": {"type": "object", "properties": {
         "job_id": {"type": "integer"}, "regular_id": {"type": "integer"}}}},
    {"name": "undo_last_action", "description": "Take back the last thing you (or a button) changed on a mission or habit in the past day: a move, a tick, a drop, an edit. Use for 'undo that', 'no, put it back'. Everything changed in the same go is taken back together.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "create_reminder", "description": "Create a reminder Alfred pushes over Telegram on a schedule (e.g. 'take medicine' every morning, 'call mum' every Sunday). Ask for the time and how often it should repeat when missing. Requires a linked Telegram.",
     "parameters": {"type": "object", "properties": {
         "message": {"type": "string", "description": "What to remind the user about."},
         "recurrence": {"type": "string", "enum": ["once", "daily", "weekly", "monthly", "relative"], "description": "Use 'relative' for a warning before a mission's due date — it then needs mission_id and offset_days, and it MOVES with the mission, so rescheduling never leaves a stale reminder behind. Use a fixed recurrence only for things with a time of their own, like medicine."},
         "send_time": {"type": "string", "description": "HH:MM, 24-hour, user's timezone. For 'relative' this is the time of day the warning arrives on its day."},
         "weekdays": {"type": "string", "description": "weekly only: comma-separated, e.g. 'Mon,Thu' or '0,3' (Mon=0)."},
         "day_of_month": {"type": "integer", "description": "monthly only: 1-31 (clamped to month end)."},
         "run_date": {"type": "string", "description": "once only: YYYY-MM-DD."},
         "offset_days": {"type": "integer", "description": "relative only: how many days before the due date to warn. 0 = on the day it is due, 1 = the day before. \"A day ahead and again on the day\" is TWO reminders, one with 1 and one with 0."},
         "ends_on": {"type": "string", "description": "Optional last day, YYYY-MM-DD, inclusive. Use whenever the user bounds it in time ('for one month', 'for two weeks', 'until 1 December') — work out the date from today. Omit for an open-ended reminder."},
         "mission_id": {"type": "integer", "description": "Point the reminder at a mission. A linked reminder gets a 'Start focus' button, so use this whenever the reminder is about doing a specific piece of work. Leave it out for anything that is not work — taking medicine is not a focus session."},
         "habit_id": {"type": "integer", "description": "Point the reminder at a habit. Tapping 'Done' then checks the habit in as well, so the reminder finishes the thing it exists to start."},
}, "required": ["message", "recurrence", "send_time"]}},
    {"name": "update_reminder", "description": "Update an existing reminder (message, time, recurrence, enable/disable). Only pass fields to change.",
     "parameters": {"type": "object", "properties": {
         "reminder_id": {"type": "integer"},
         "message": {"type": "string"}, "enabled": {"type": "boolean"},
         "recurrence": {"type": "string", "enum": ["once", "daily", "weekly", "monthly", "relative"]},
         "send_time": {"type": "string", "description": "HH:MM."},
         "weekdays": {"type": "string"}, "day_of_month": {"type": "integer"},
         "run_date": {"type": "string", "description": "YYYY-MM-DD."},
         "offset_days": {"type": "integer", "description": "relative only: how many days before the due date to warn. 0 = on the day it is due, 1 = the day before. \"A day ahead and again on the day\" is TWO reminders, one with 1 and one with 0."},
         "ends_on": {"type": "string", "description": "New last day (YYYY-MM-DD), or 'none' to make it open-ended again."},
              "mission_id": {"type": "integer", "description": "Point the reminder at a mission. A linked reminder gets a 'Start focus' button, so use this whenever the reminder is about doing a specific piece of work. Leave it out for anything that is not work — taking medicine is not a focus session."},
         "habit_id": {"type": "integer", "description": "Point the reminder at a habit. Tapping 'Done' then checks the habit in as well, so the reminder finishes the thing it exists to start."},
}, "required": ["reminder_id"]}},
    {"name": "log_past_focus", "description": "Record focus time that ALREADY happened — 'I did two hours on this yesterday', 'log 10 hours across the 17th and 18th'. One call per block of time: for several days or several tasks, issue several calls in the SAME reply. Blocks may not overlap each other (nobody focuses on two things at once) and may not run into the future — if either happens the call is refused and tells you why, so place consecutive blocks end-to-end rather than all at the same hour. Attach it to a mission or a habit by id, one of the two. No Bat Points for backfilled time.",
     "parameters": {"type": "object", "properties": {
         "minutes": {"type": "integer", "description": "Length of that block in minutes."},
         "when": {"type": "string", "description": "ISO datetime when the block STARTED, in the user's own timezone, e.g. 2026-10-17T14:00. Omit it and the block is placed ending now, which is right for 'I just did two hours'. If they name only a day, place it inside their working hours and say which hours you assumed."},
         "mission_id": {"type": "integer"},
         "habit_id": {"type": "integer"},
     }, "required": ["minutes", "when"]}},
    {"name": "start_focus_session", "description": "Start a focus session, optionally timed. Set `planned_minutes` (5-180) for a timer that auto-ends after that long and pings the user on Telegram when complete — prefer this. If the user names no duration, call suggest_focus_length first and use what it returns — never assume 25 minutes or any other stock figure. Optionally link a mission or habit. Only one session runs at a time.",
     "parameters": {"type": "object", "properties": {
         "mission_id": {"type": "integer"}, "habit_id": {"type": "integer"},
         "planned_minutes": {"type": "integer", "description": "Timer length in minutes (5-180). Omit for an open-ended stopwatch the user must stop manually."},
     }}},
    {"name": "stop_focus_session", "description": "Stop the user's current open focus session now and log the elapsed time (no id needed). Use for 'I'm done', 'stop focus', 'end my session'. Under 5 minutes is discarded.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "end_focus_session", "description": "End a specific focus session by id; duration from wall clock. Prefer stop_focus_session for 'I'm done'.",
     "parameters": {"type": "object", "properties": {
         "session_id": {"type": "integer"},
     }, "required": ["session_id"]}},
]

DESTRUCTIVE_TOOLS = [
    {"name": "delete_material", "description": "Remove something from the library entirely. Requires user confirmation — never call directly. Refused while a habit is still pointed at it: unlink it first, which keeps the progress. Deleting it does NOT delete the days somebody worked on it — the habit keeps its record.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the item you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."},
         "material_id": {"type": "integer"},
     }, "required": ["material_id", "expected_title"]}},
    {"name": "delete_note", "description": "Delete a note. Requires user confirmation — never call directly.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the item you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."}, 
         "note_id": {"type": "integer"},
     }, "required": ["note_id", "expected_title"]}},
    {"name": "delete_countdown", "description": "Delete a countdown. Requires user confirmation — never call directly.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the item you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."}, 
         "countdown_id": {"type": "integer"},
     }, "required": ["countdown_id", "expected_title"]}},
    {"name": "delete_mission", "description": "Delete a mission. Requires user confirmation — never call directly.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the item you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."}, 
         "mission_id": {"type": "integer"},
     }, "required": ["mission_id", "expected_title"]}},
    {"name": "delete_habit", "description": "Delete a habit and its completion history. Requires user confirmation — never call directly.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the item you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."}, 
         "habit_id": {"type": "integer"},
     }, "required": ["habit_id", "expected_title"]}},
    {"name": "delete_event", "description": "Delete a calendar event. Requires user confirmation — never call directly.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the item you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."}, 
         "event_id": {"type": "integer"},
     }, "required": ["event_id", "expected_title"]}},
    {"name": "delete_transaction", "description": "Delete one money record. Requires user confirmation — never call directly. Deleting a record changes every total after it, so be sure it is the one they meant.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "How the record reads in the list you JUST read, e.g. 'expense of 45000.00 UZS'. The system compares it with the real record and refuses if they differ."}, 
         "transaction_id": {"type": "integer"},
     }, "required": ["transaction_id", "expected_title"]}},
    {"name": "delete_list", "description": "Delete one of their lists. Requires user confirmation — never call directly. The missions in it are NOT deleted: they move to the Inbox. Any sections in it do go. Tell them that, in those words, rather than warning that it cannot be undone — the list cannot, the work can.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact name of the record you believe you are acting on, copied from a get_lists you have JUST read. The system compares it with the real record and refuses if they differ, so a mix-up between two lines of that list is caught rather than acted on."}, 
         "list": {"type": "string", "description": "The list's NAME, copied from a get_lists you have JUST read."},
     }, "required": ["list", "expected_title"]}},
    {"name": "delete_section", "description": "Delete a section inside one of their lists. Requires user confirmation — never call directly. The missions in it are NOT deleted and do not move list: they are simply no longer grouped.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact name of the record you believe you are acting on, copied from a get_lists you have JUST read. The system compares it with the real record and refuses if they differ, so a mix-up between two lines of that list is caught rather than acted on."}, 
         "list": {"type": "string", "description": "The NAME of the list it is in."},
         "section": {"type": "string", "description": "The section's NAME, copied from a get_lists you have JUST read."},
     }, "required": ["list", "section", "expected_title"]}},
    {"name": "delete_goal", "description": "Stop saving for something. Deletes the goal only — it holds no money, so every account keeps exactly what is in it and nothing is moved. Requires user confirmation — never call directly.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact name of the goal you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."},
         "goal_id": {"type": "integer"},
     }, "required": ["goal_id", "expected_title"]}},
    {"name": "delete_briefing", "description": "Delete (turn off and remove) a morning or night briefing. Requires user confirmation — never call directly.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the item you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."}, 
         "kind": {"type": "string", "enum": ["morning", "night"]},
     }, "required": ["kind", "expected_title"]}},
    {"name": "delete_reminder", "description": "Delete a reminder. Requires user confirmation — never call directly.",
     "parameters": {"type": "object", "properties": {"expected_title": {"type": "string", "description": "The exact title of the item you believe you are deleting, copied from a list you have JUST read. The system compares it with the real record and REFUSES if they differ, so never guess an id from memory."}, 
         "reminder_id": {"type": "integer"},
     }, "required": ["reminder_id", "expected_title"]}},
]

ALL_TOOLS = READ_TOOLS + WRITE_TOOLS + DESTRUCTIVE_TOOLS
DESTRUCTIVE_TOOL_NAMES = {t["name"] for t in DESTRUCTIVE_TOOLS}
TOOL_NAMES = {t["name"] for t in ALL_TOOLS}

# --- what he can actually do ----------------------------------------------
# Alfred kept refusing things he was perfectly able to do — "I cannot delete
# them all at once", when deleting six is six calls. A hand-written list of
# abilities would drift away from the registry within a release, so this is
# GENERATED from the live tools and cannot go stale. If a tool is added and
# not placed in a group, the assert below fails the import rather than letting
# him quietly lose track of it.

CAPABILITY_GROUPS = [
    ("Missions (their own work)", [
        "list_missions", "create_mission", "create_missions", "update_mission",
        "complete_mission", "reopen_mission", "get_mission",
        "delete_mission", "get_lists", "create_list", "update_list",
        "delete_list", "create_section", "rename_section", "delete_section"]),
    ("Habits", [
        "list_habits", "get_habit_history", "get_habit_rest_days",
        "create_habit", "update_habit", "check_in_habit",
        "log_habit_amount", "rest_habit", "unrest_habit", "delete_habit"]),
    ("The library", [
        "list_library", "get_material", "add_material",
        "link_habit_to_material", "unlink_habit_from_material",
        "delete_material"]),
    ("Focus sessions", [
        "start_focus_session", "stop_focus_session", "end_focus_session",
        "get_active_focus_session", "log_past_focus", "suggest_focus_length",
        "get_focus_stats", "show_focus_chart",
        "get_focus_day", "list_focus_sessions", "get_day_stats",
        "get_year_activity"]),
    ("Notes", ["list_notes", "create_note", "update_note", "delete_note", "toggle_pin"]),
    ("Calendar and countdowns", [
        "list_upcoming_events", "create_event", "update_event", "delete_event",
        "list_countdowns", "create_countdown", "update_countdown", "delete_countdown"]),
    ("Briefings and reminders (scheduled, over Telegram)", [
        "get_briefings", "set_briefing", "delete_briefing",
        "list_reminders", "create_reminder", "update_reminder", "delete_reminder",
        "reminder_history", "resume_reminder",
        "show_daily_brief"]),
    ("Money (only if their finance track is on)", [
        "get_finance_overview", "get_money_shape", "list_transactions",
        "log_expense", "log_income", "log_transfer", "read_receipt",
        "update_transaction", "delete_transaction",
        "list_goals", "create_goal", "update_goal", "delete_goal"]),
    ("Doing the work itself, in the background", [
        "start_work", "list_work", "stop_work"]),
    ("Himself and the board at large", [
        "find_on_board", "alfred_remember", "alfred_recall", "alfred_list_memory_topics",
        "get_profile", "get_setup_state", "list_recent_logs",
        "review_loose_ends",
        "get_nudge_settings", "set_nudge_settings", "undo_last_action"]),
]

_GROUPED = {n for _, names in CAPABILITY_GROUPS for n in names}
assert _GROUPED == TOOL_NAMES, (
    f"ungrouped tools: {TOOL_NAMES - _GROUPED}; unknown in groups: {_GROUPED - TOOL_NAMES}")


def capability_summary(available: Optional[set] = None) -> str:
    """A compact, always-accurate inventory for the system prompt.

    `available` filters to the tools this user actually has, so a filtered
    tool set is never advertised as something he can do.
    """
    names = available if available is not None else TOOL_NAMES
    lines = []
    for heading, group in CAPABILITY_GROUPS:
        present = [n for n in group if n in names]
        if present:
            lines.append(f"- {heading}: {', '.join(present)}")
    return "\n".join(lines)


# The tools carried when the provider has already refused a full-sized
# request. EVERY READ stays in: a read is what people ask for most, its schema
# is small, and a missing read is the worst possible saving — asked to list
# something with no tool available, Alfred once invented eight plausible rows
# rather than admitting he could not look. Only the rarer WRITES
# are dropped, and losing one of those for a single retry costs a follow-up
# message, not the truth.
_LEAN_DROPPED = {
    # Configuration and setup — never urgent, and wordy schemas.
    "set_briefing", "delete_briefing",
    "set_nudge_settings", "create_reminder", "update_reminder", "delete_reminder",
    # Alfred's own bookkeeping, which can wait for the next turn.
    "alfred_remember", "show_daily_brief", "show_focus_chart", "toggle_pin",
    "update_countdown", "delete_countdown",
}
LEAN_TOOL_NAMES = TOOL_NAMES - _LEAN_DROPPED

assert LEAN_TOOL_NAMES <= TOOL_NAMES, LEAN_TOOL_NAMES - TOOL_NAMES


def lean_tools(db: Session, current_user: models.BatAccount) -> list:
    """A smaller tool set for the retry after a provider failure."""
    return [t for t in tools_for(db, current_user) if t["name"] in LEAN_TOOL_NAMES]


def tools_for(db: Session, current_user: models.BatAccount) -> list:
    """The tool list this user should see.

    Kept as a function rather than exposing ALL_TOOLS directly: it is the one
    place a per-user filter belongs, and finance is switchable off per user.

    "Off" has to mean off everywhere (rule 5), and the honest way to do that
    is to never show him the tools: a model that cannot see a tool does not
    offer it, apologise for it, or argue about it. The refusal in
    `execute_tool` is the second line, for a stale tool list or a hallucinated
    name — not the first.
    """
    if not finance_service.is_enabled(db, current_user):
        return [t for t in ALL_TOOLS if t["name"] not in FINANCE_TOOL_NAMES]
    if not finance_service.alfred_sees_rows(current_user):
        return [t for t in ALL_TOOLS if t["name"] not in ROW_LEVEL_TOOL_NAMES]
    return ALL_TOOLS


# Hidden from a user who has asked Alfred to see aggregates rather than rows.
# Exactly one tool, because exactly one is the harm the report names: sending
# a merchant-by-merchant list of somebody's spending to an LLM provider.
#
# update_transaction and delete_transaction are deliberately NOT here. They
# need an id Alfred can only have because he just created that row in this
# conversation, so they enumerate nothing — and taking them out would mean
# that correcting a receipt he had misread a moment earlier became impossible,
# which is a worse outcome than the one being prevented.
ROW_LEVEL_TOOL_NAMES = {"list_transactions"}


FINANCE_TOOL_NAMES = {
    "get_finance_overview", "get_money_shape", "list_transactions",
    "log_expense", "log_income", "log_transfer", "read_receipt",
    "update_transaction", "delete_transaction",
    "list_goals", "create_goal", "update_goal", "delete_goal",
}


def _money(amount_minor, currency) -> dict:
    """Both forms: the string to say, and the integer the ledger stores.

    He is given the string so he never multiplies or divides a currency in
    his head — the figure a person hears should be the one the row holds.
    """
    return {"said": finance_service.say_amount(amount_minor, currency),
            "amount": finance_service.from_minor(amount_minor, currency),
            "currency": currency, "amount_minor": int(amount_minor)}


def _month_to_date(db, current_user, totals, start, today, main) -> dict:
    """The window's three figures, in a currency that exists or not at all.

    `period_totals` converts each row by its `rate_to_main`, so the sum only
    means something once there is a main currency to convert into. The first
    draft of this formatted it as USD when none was set — a stock default
    standing in for the user's own choice. The second kept the minor units
    and attached a note asking the reader not to quote them as one figure,
    and the reader quoted them anyway: 39 900 000 offered as a month's
    spending when the real figure was 399 000,00, out by a hundred and
    sounding authoritative.

    So the mixed minor-unit sum is no longer published at all. What goes out
    instead is `by_currency`, which is true without anybody setting anything:
    one line per currency, each already written the way the app writes it.
    And somebody whose accounts are all in one currency gets their total,
    because that ledger was never mixed — it only lacked a settings field.
    """
    currency = main or finance_service.sole_currency(db, current_user)
    out = {"from": start.isoformat(), "to": today.isoformat(),
           "currency": currency,
           "by_currency": finance_service.totals_by_currency(
               db, current_user, start, today)}
    if currency:
        out["income"] = finance_service.say_amount(totals["income_minor"], currency)
        out["expense"] = finance_service.say_amount(totals["expense_minor"], currency)
        out["net"] = finance_service.say_amount(totals["net_minor"], currency)
    else:
        out["note"] = ("Their accounts are in more than one currency and no "
                       "main currency is set, so there is no single total to "
                       "give. Quote the by_currency lines, and say that "
                       "choosing a main currency would let you add them up.")
    return out


def _account_name(db, user, account_id):
    account = (finance_service.get_account(db, user, account_id)
               if account_id else None)
    return account.name if account else None


def _txn_dict(db, user, txn) -> dict:
    """One record, carrying the names as well as the ids.

    The ids are still here because the write tools take them; the names are
    here because a reader given only ids either says them out loud — "1 for
    Cash, 2 for your Card" — or has to guess what a row was filed under, and
    guessing is how a coat ended up under Food.
    """
    out = {"id": txn.id, "kind": txn.kind,
           "occurred_on": txn.occurred_on.isoformat() if txn.occurred_on else None,
           "note": txn.note, "description": txn.description,
           "category": finance_service.category_path(db, user, txn.category_id),
           "from_account": _account_name(db, user, txn.from_account_id),
           "to_account": _account_name(db, user, txn.to_account_id),
           "from_account_id": txn.from_account_id,
           "to_account_id": txn.to_account_id,
           "category_id": txn.category_id}
    out.update(_money(txn.amount_minor, txn.currency))
    if txn.fee_minor:
        out["fee"] = finance_service.from_minor(txn.fee_minor, txn.currency)
    return out


def _log_money(db, current_user, kind: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """One path for all three kinds, through `resolve_posting` like every
    other writer. The currency is the ANCHOR ACCOUNT'S, never the caller's:
    converting "45000" needs to know how many minor digits it has, and
    guessing that is how a ledger ends up out by a factor of a hundred."""
    accounts = finance_service.list_accounts(db, current_user)
    try:
        from_id = finance_service.resolve_account_ref(
            db, current_user, args.get("from_account"))
        to_id = finance_service.resolve_account_ref(
            db, current_user, args.get("to_account"))
    except ValueError as exc:
        return {"error": str(exc)}

    # One wallet is not a choice. Asking somebody with a single account which
    # account they meant is a question with one possible answer, and asking
    # it is exactly the friction these tools exist to remove. A transfer is
    # exempt on purpose: it needs two ends, so one account cannot stand in.
    if kind != "transfer" and len(accounts) == 1:
        if kind == "income" and to_id is None:
            to_id = accounts[0].id
        elif kind == "expense" and from_id is None:
            from_id = accounts[0].id

    anchor_id = to_id if kind == "income" else from_id
    if anchor_id is None:
        names = ", ".join(a.name for a in accounts)
        return {"error": ("Which account? Ask them by name — theirs are: "
                          + (names or "none yet, so there is nowhere to put this."))}
    anchor = finance_service.get_account(db, current_user, anchor_id)

    try:
        # A transfer's category is passed STRAIGHT through, unresolved, so
        # `resolve_posting` can refuse it. Quietly dropping it would hide the
        # mistake: the person would be told their transfer was categorised
        # when it was not, and the invariant would be enforced by silence.
        category_id = (args.get("category") if kind == "transfer" else
                       finance_service.resolve_category_ref(
                           db, current_user, args.get("category"), kind))
        amount_minor = finance_service.to_minor(args.get("amount"), anchor.currency)
        fee_minor = (finance_service.to_minor(args["fee"], anchor.currency)
                     if args.get("fee") else None)
        when = (date.fromisoformat(args["when"]) if args.get("when")
                else local_today(current_user))
        txn = finance_service.create_transaction(
            db, current_user, kind, amount_minor, when,
            from_account=from_id, to_account=to_id,
            category=category_id,
            note=args.get("note"), fee_minor=fee_minor)
    except ValueError as exc:
        return {"error": str(exc)}

    path = finance_service.category_path(db, current_user, txn.category_id)
    if kind == "transfer":
        where = f"from {_account_name(db, current_user, from_id)} to {_account_name(db, current_user, to_id)}"
    elif kind == "income":
        where = f"into {anchor.name}"
    else:
        where = f"from {anchor.name}"
    return {"transaction": _txn_dict(db, current_user, txn),
            # The sentence to confirm with, built here so that it cannot omit
            # the category. "Logged 200 000 for your clothes" is what hid a
            # coat filed under Food; naming the category in the same breath
            # makes a misfile visible the moment it is made.
            "summary": (f"{kind} of {finance_service.say_amount(txn.amount_minor, txn.currency)} "
                        f"{where}"
                        + (f", {path}" if path else ", no category")
                        + f", on {txn.occurred_on.isoformat()}"),
            "uncategorised": txn.category_id is None,
            "account_balance": _money(
                finance_service.account_balance_minor(db, current_user, anchor_id),
                anchor.currency)}


def _read_receipt(db, current_user, args: Dict[str, Any],
                  inbound_images: Optional[list]) -> Dict[str, Any]:
    """Stage a row read off a photograph. Writes nothing to the ledger.

    The image is taken from the TURN, never from the model's arguments. A
    model that could name which picture to file would be able to file one
    it was not handed — and the receipt is the most sensitive image in the
    app, since it can carry a card number, a name and a signature.
    """
    if not inbound_images:
        return {"error": ("There is no photograph in this message. This tool "
                          "is only for an image they have just sent.")}

    anchor = (finance_service.get_account(
        db, current_user,
        finance_service.resolve_account_ref(db, current_user,
                                            args.get("from_account")
                                            or args.get("to_account")))
        if (args.get("from_account") or args.get("to_account")) else None)
    accounts = finance_service.list_accounts(db, current_user)
    if anchor is None and len(accounts) == 1:
        anchor = accounts[0]
    if anchor is None:
        names = ", ".join(a.name for a in accounts)
        return {"error": ("Which account was it paid from? Theirs are: "
                          + (names or "none yet, so there is nowhere to put this."))}

    try:
        amount_minor = finance_service.to_minor(args.get("amount"), anchor.currency)
    except ValueError as exc:
        return {"error": str(exc)}

    first = inbound_images[0]
    attachment_id = receipt_service.stage_image(
        db, current_user, data=first.get("data") or b"",
        content_type=first.get("mime_type") or "image/jpeg")

    try:
        return receipt_service.propose(
            db, current_user,
            kind=str(args.get("kind") or "expense"),
            amount_minor=amount_minor,
            occurred_on=args.get("when"),
            from_account=args.get("from_account"),
            to_account=args.get("to_account"),
            category=args.get("category"),
            note=args.get("note"),
            could_not_read=args.get("could_not_read"),
            attachment_id=attachment_id)
    except ValueError as exc:
        return {"error": str(exc)}


def _correct_money(db, current_user, args: Dict[str, Any]) -> Dict[str, Any]:
    """Put a record right, without deleting it.

    Deliberately NOT a delete-and-relog. A delete takes the receipt photo
    with it, loses the row's import key — so the next import of the same file
    puts the old version back — and changes the id the person just referred
    to. The correction has to happen in place.

    Only what was sent is passed on. `update_transaction` tells "not sent"
    from "sent as empty" by a sentinel, so clearing a category is possible
    and leaving one alone is the default.
    """
    txn_id = args.get("transaction_id")
    txn = (db.query(models.FinanceTransaction)
           .filter(models.FinanceTransaction.id == int(txn_id or -1),
                   models.FinanceTransaction.owner_id == current_user.id).first()
           if txn_id is not None else None)
    if txn is None:
        return {"error": "No such record. Read the list again."}

    fields: Dict[str, Any] = {}
    try:
        for sent, field in (("from_account", "from_account"),
                            ("to_account", "to_account")):
            if sent in args:
                fields[field] = finance_service.resolve_account_ref(
                    db, current_user, args[sent])
        if "category" in args:
            kind = args.get("kind", txn.kind)
            fields["category"] = (
                None if not str(args["category"]).strip()
                else finance_service.resolve_category_ref(
                    db, current_user, args["category"], kind))
        if "amount" in args:
            # The currency of the account it will END UP in, which may be the
            # one being moved to in this very call.
            anchor_id = (fields.get("to_account", txn.to_account_id)
                         if args.get("kind", txn.kind) == "income"
                         else fields.get("from_account", txn.from_account_id))
            anchor = finance_service.get_account(db, current_user, anchor_id)
            fields["amount_minor"] = finance_service.to_minor(
                args["amount"], anchor.currency if anchor else txn.currency)
        if "when" in args:
            fields["occurred_on"] = date.fromisoformat(args["when"])
        for sent in ("note", "kind"):
            if sent in args:
                fields[sent] = args[sent]

        updated = finance_service.update_transaction(
            db, current_user, txn.id, **fields)
    except ValueError as exc:
        return {"error": str(exc)}

    path = finance_service.category_path(db, current_user, updated.category_id)
    return {"transaction": _txn_dict(db, current_user, updated),
            "summary": (f"{updated.kind} of "
                        f"{finance_service.say_amount(updated.amount_minor, updated.currency)}"
                        + (f", {path}" if path else ", no category")
                        + f", on {updated.occurred_on.isoformat()}")}


def describe_tool_target(
    db: Session, current_user: models.BatAccount, name: str, args: Dict[str, Any]
) -> Optional[str]:
    """Read-only fetch of a destructive tool's target title for the confirmation template.

    None when the target doesn't exist or the id argument is missing/invalid.
    """
    try:
        return _describe_tool_target(db, current_user, name, args)
    except (TypeError, ValueError):
        return None


def _describe_tool_target(
    db: Session, current_user: models.BatAccount, name: str, args: Dict[str, Any]
) -> Optional[str]:
    if name == "delete_note":
        note = notes_service.get_note(db, current_user, int(args.get("note_id")))
        return note.title if note else None
    if name == "delete_countdown":
        cd = countdown_service.get_countdown(db, current_user, int(args.get("countdown_id")))
        return cd.title if cd else None
    if name == "delete_mission":
        m = mission_service.list_missions(db, current_user)
        match = next((x for x in m if x.id == int(args.get("mission_id"))), None)
        return match.title if match else None
    if name == "delete_habit":
        h = habit_service.list_habits(db, current_user)
        match = next((x for x in h if x.id == int(args.get("habit_id"))), None)
        return match.name if match else None
    if name == "delete_material":
        m = library_service.get_material(db, current_user, args.get("material_id"))
        return m.title if m else None
    if name == "delete_event":
        e = calendar_service.list_all_events(db, current_user)
        match = next((x for x in e if x.id == int(args.get("event_id"))), None)
        return match.title if match else None
    if name == "delete_briefing":
        kind = str(args.get("kind") or "")
        b = briefing_service.get_briefing(db, current_user, kind)
        return f"{kind} briefing" if b else None
    if name == "delete_reminder":
        r = briefing_service.get_reminder(db, current_user, int(args.get("reminder_id")))
        return r.message if r else None

    # Mutations that are not deletions but still act on ONE record. Completing
    # or rewriting the wrong row is quieter than deleting it and just as wrong:
    # a task vanished from a list because "mark it done" landed on a neighbour.
    if name in ("complete_mission", "update_mission"):
        m = mission_service.list_missions(db, current_user)
        match = next((x for x in m if x.id == int(args.get("mission_id"))), None)
        return match.title if match else None
    if name in ("check_in_habit", "log_habit_amount", "update_habit",
                "rest_habit", "unrest_habit"):
        h = habit_service.list_habits(db, current_user)
        match = next((x for x in h if x.id == int(args.get("habit_id"))), None)
        return match.name if match else None
    if name == "update_note":
        note = notes_service.get_note(db, current_user, int(args.get("note_id")))
        return note.title if note else None
    if name in ("delete_goal", "update_goal"):
        goal = goal_service.get_goal(db, current_user, int(args.get("goal_id")))
        return goal.name if goal else None
    if name in ("delete_transaction", "update_transaction"):
        txn = (db.query(models.FinanceTransaction)
               .filter(models.FinanceTransaction.id == int(args.get("transaction_id")),
                       models.FinanceTransaction.owner_id == current_user.id)
               .first())
        if txn is None:
            return None
        # A transaction has no title. What identifies it to a person is the
        # kind, the amount and what they wrote on it — so that is what the
        # confirmation shows, rather than an id they cannot check.
        label = f"{txn.kind} of {finance_service.from_minor(txn.amount_minor, txn.currency)} {txn.currency}"
        return f"{label} — {txn.note}" if txn.note else label
    # Lists and sections are addressed by name throughout, because `get_lists`
    # gives him names and no ids. The name IS the title, so there is no stale
    # id to catch — but the gate still needs the REAL row's name to show, so a
    # near-miss of case or spacing is confirmed as what it actually matched.
    if name in ("delete_list", "update_list"):
        row = list_service.find_by_name(db, current_user, str(args.get("list") or ""))
        return row.name if row else None
    if name in ("delete_section", "rename_section"):
        parent = list_service.find_by_name(db, current_user, str(args.get("list") or ""))
        if parent is None:
            return None
        row = section_service.find_by_name(
            db, current_user, parent.id, str(args.get("section") or ""))
        return row.name if row else None
    # Its own fetch rather than the list above: this one's target is always a
    # COMPLETED mission, and a status filter added to list_missions later
    # would silently stop the guard resolving anything — which reads as
    # "checks out" rather than as a failure.
    if name == "reopen_mission":
        m = mission_service.get_mission(db, current_user, int(args.get("mission_id")))
        return m.title if m else None
    return None


# Tools that act on one existing record and must say which one they mean.
# Deletes are covered by DESTRUCTIVE_TOOL_NAMES and go through the same check.
TARGETED_TOOL_NAMES = {
    "complete_mission", "update_mission", "reopen_mission",
    "update_list", "rename_section",
    "check_in_habit", "log_habit_amount", "update_habit",
    "rest_habit", "unrest_habit",
    "update_note", "update_transaction", "update_goal",
}


def _work(db: Session, user: models.BatAccount, name: str, args: Dict[str, Any]) -> dict:
    from services import alfred_jobs as jobs

    if name == "list_work":
        return {
            "doing": [{"job_id": j.id, "title": j.title} for j in jobs.active(db, user)],
            "finished": [{"job_id": j.id, "title": j.title, "status": j.status,
                          "summary": j.summary, "note_id": j.note_id}
                         for j in jobs.finished(db, user)],
            "regular": [{"regular_id": s.id, "title": s.title, "days": jobs.day_words(s),
                         "at": s.send_time} for s in jobs.standing(db, user)],
        }
    if name == "stop_work":
        if args.get("regular_id") is not None:
            title = jobs.stop_standing(db, user, int(args["regular_id"]))
            return {"stopped": title} if title else {"error": "No regular job with that id."}
        if args.get("job_id") is None:
            return {"error": "Give a job_id or a regular_id from list_work."}
        if not jobs.stop(db, user, int(args["job_id"])):
            return {"error": "That one is not being done now, so there is nothing to stop."}
        return {"stopped": True}

    title, said = str(args.get("title") or ""), str(args.get("instructions") or "")
    if args.get("at"):
        row = jobs.add_standing(db, user, title=title, instructions=said,
                                at=str(args["at"]), weekdays=args.get("weekdays"))
        return {"regular_job": row.title, "days": jobs.day_words(row), "at": row.send_time}
    if args.get("improve_job_id") is not None:
        job = jobs.revise(db, user, int(args["improve_job_id"]), said)
    else:
        mission = args.get("mission_id")
        job = jobs.start(db, user, title=title, instructions=said,
                         mission_id=int(mission) if mission is not None else None)
    return {"started": job.title, "job_id": job.id,
            "note": "Not done yet. It will be sent to them when it is, so say only "
                    "that you have started."}


def execute_tool(
    db: Session, current_user: models.BatAccount, name: str, args: Dict[str, Any],
    media_sink: Optional[list] = None,
    inbound_images: Optional[list] = None,
) -> Dict[str, Any]:
    """Execute a non-destructive tool with the authenticated user injected.

    Destructive tools are refused here (defense in depth) — the agent loop
    must route them through the confirmation gate instead.
    """
    if name in DESTRUCTIVE_TOOL_NAMES:
        raise RuntimeError(f"Tool {name} requires confirmation and cannot execute directly")
    # Second line, not the first: `tools_for` already hides these from a user
    # with finance off. This catches a stale tool list or a guessed name, so
    # that "off" cannot be worked around by calling the tool anyway.
    if name in FINANCE_TOOL_NAMES and not finance_service.is_enabled(db, current_user):
        return {"error": "Their finance track is switched off, so there is no "
                         "ledger to read or write. Do not offer to turn it on "
                         "yourself — that is a choice they make in Settings."}
    if name in ROW_LEVEL_TOOL_NAMES and not finance_service.alfred_sees_rows(current_user):
        return {"error": "They have asked that you see totals rather than "
                         "individual transactions. Use get_finance_overview or "
                         "get_money_shape and answer from those. Say plainly "
                         "that you cannot see individual rows if it matters to "
                         "the answer, and do not offer to change the setting "
                         "yourself — it is theirs, in Settings."}


    if name == "list_missions":
        due = _parse_dt(args.get("due_date"), "due_date") if args.get("due_date") else None
        all_m = mission_service.list_missions(db, current_user, due_date=due)
        # Code-computed counts so Alfred never has to tally the list itself.
        # "pending" matches the dashboard's Active Missions (status == 'pending').
        pending = [m for m in all_m if m.status == "pending"]
        completed = [m for m in all_m if m.status == "completed"]
        dismissed = [m for m in all_m if m.status == "dismissed" or m.is_dismissed]
        status = (args.get("status") or "pending").lower()
        shown = completed if status == "completed" else all_m if status == "all" else pending
        return {
            "missions": [_mission_dict(m) for m in shown],
            "showing": status,
            "counts": {
                "pending": len(pending),
                "completed": len(completed),
                "dismissed": len(dismissed),
                "total": len(all_m),
            },
        }
    if name == "list_habits":
        habits = habit_service.list_habits(db, current_user)
        for h in habits:
            # Attached here, where there is a session to ask. A habit working
            # through a book and one that is not are different answers to
            # "how is it going", and he should not have to ask twice.
            m = library_service.material_of_habit(db, current_user, h)
            h.working_through = (
                {"material_id": m.id, "title": m.title,
                 **{k: v for k, v in library_service.progress(db, current_user, m).items()
                    if k in ("percent", "finished")}} if m else None)
        return {"habits": [_habit_dict(h) for h in habits]}

    if name == "list_library":
        include = args.get("include_finished")
        materials = library_service.list_materials(db, current_user)
        out = [_material_dict(db, current_user, m) for m in materials]
        if include is False:
            out = [m for m in out if not m["finished"]]
        return {"library": out}

    if name == "get_material":
        m = library_service.get_material(db, current_user, args.get("material_id"))
        if m is None:
            return {"error": "No such thing in the library"}
        return _material_dict(db, current_user, m)

    if name == "add_material":
        try:
            m = library_service.create_material(
                db, current_user, title=args.get("title"), unit=args.get("unit"),
                kind=args.get("kind") or "book", author=args.get("author"),
                total=args.get("total"), opening=args.get("opening"))
        except ValueError as exc:
            return {"error": str(exc)}
        db.commit()
        return _material_dict(db, current_user, m)

    if name == "link_habit_to_material":
        try:
            m = library_service.link_habit(db, current_user,
                                           args.get("material_id"), args.get("habit_id"))
        except ValueError as exc:
            return {"error": str(exc)}
        db.commit()
        return _material_dict(db, current_user, m)

    if name == "unlink_habit_from_material":
        try:
            m = library_service.unlink_habit(db, current_user, args.get("material_id"))
        except ValueError as exc:
            return {"error": str(exc)}
        db.commit()
        return _material_dict(db, current_user, m)
    if name == "list_upcoming_events":
        tz = user_tz(current_user)
        events = calendar_service.list_all_events(db, current_user)
        now = datetime.now(timezone.utc)

        if not args.get("include_past"):
            # An event still running has not been missed, so judge by its end
            # where it has one. This matches what the board shows.
            events = [e for e in events if _as_utc(e.end_time or e.start_time) >= now]
        days = args.get("days")
        if days is not None:
            horizon = now + timedelta(days=int(days))
            events = [e for e in events if _as_utc(e.start_time) <= horizon]

        return {"events": [_event_dict(e, tz) for e in events],
                "count": len(events),
                "now": _local_str(now, tz)}
    if name == "list_notes":
        return {"notes": [_note_dict(n) for n in notes_service.list_notes(
            db, current_user, search=args.get("search"),
            sort=args.get("sort") or "updated", scope="mine")]}
    if name == "list_countdowns":
        return {"countdowns": [_countdown_dict(c) for c in countdown_service.list_countdowns(db, current_user)]}
    if name == "list_recent_logs":
        return {"logs": [
            {"id": l.id, "timestamp": _iso(l.timestamp), "event_type": l.event_type, "details": l.details}
            for l in logs_service.list_recent_logs(
                db, current_user,
                limit=max(1, min(int(args.get("limit") or 50), 200)),
                start_date=_parse_dt(args.get("start_date"), "start_date") if args.get("start_date") else None,
                end_date=_parse_dt(args.get("end_date"), "end_date") if args.get("end_date") else None)
        ]}
    if name == "get_focus_stats":
        return stats_service.get_focus_stats(db, current_user, args.get("period") or "week")
    if name == "get_setup_state":
        cfg = provider_config_service.get_config_row(db, current_user)
        return {
            "address": current_user.alfred_address,
            # The EFFECTIVE zone, not the column: a null column means UTC is
            # being used, and reporting null would have him tell someone he
            # does not know what time it is for them when in fact he is
            # assuming. `timezone_is_default` is what makes "you have not told
            # me where you are" a true sentence rather than a guess.
            "timezone": str(user_tz(current_user)),
            "timezone_is_default": current_user.timezone is None,
            "telegram_linked": telegram_service.is_telegram_linked(db, current_user),
            "scheduled_delivery": "telegram_only",
            "tracks": {"finance": finance_service.is_enabled(db, current_user)},
            # The provider and model are the user's own choice and safe to
            # discuss. The key is not, in whole or in part: rule 6, and a
            # test asserts no fragment of it appears here.
            "ai_provider": {
                "configured": cfg is not None,
                "provider": cfg.provider if cfg else None,
                "model": cfg.model_name if cfg else None,
            },
        }
    if name == "get_profile":
        u = profile_service.get_profile(db, current_user)
        return {"username": u.username, "points": u.points, "bat_level": u.bat_level}
    if name in ("show_focus_chart", "show_daily_brief"):
        # Image deliverables: rendered to PNG and queued for Telegram delivery.
        # The web chat can't display them, so there media_sink is None.
        if media_sink is None:
            return {"status": "unavailable_here",
                    "note": "I deliver charts as images on Telegram — ask me there."}
        from services import visuals

        render = visuals.render_focus_week if name == "show_focus_chart" else visuals.render_daily_brief
        png, caption = render(db, current_user)
        media_sink.append({"png": png, "caption": caption})
        return {"status": "sent", "visual": name, "note": "Image sent to the user."}
    if name == "alfred_list_memory_topics":
        return {"topics": [
            {"title": n.title, "description": _memory_brief(n)}
            for n in _memory_notes(db, current_user)
        ]}
    if name == "alfred_recall":
        query = (args.get("query") or "").strip()
        if not query:
            return {"error": "query is required"}
        matches = [
            n for n in notes_service.list_notes(db, current_user, search=query)
            if _has_memory_tag(n)
        ]
        return {"memories": [{"title": n.title, "body": n.body} for n in matches]}

    if name == "get_briefings":
        briefs = briefing_service.list_briefings(db, current_user)
        return {"briefings": [_briefing_dict(b) for b in briefs],
                "telegram_linked": telegram_service.is_telegram_linked(db, current_user)}
    if name == "reminder_history":
        from services import reminder_feedback
        rid = int(args["reminder_id"])
        rows = reminder_feedback.history(db, current_user, rid, int(args.get("limit") or 30))
        if not rows:
            return {"error": "No record for that reminder — check the id with list_reminders."}
        return {"occurrences": rows,
                "summary": reminder_feedback.summary(db, current_user, rid)}

    if name == "resume_reminder":
        from services import reminder_feedback
        r = (db.query(models.BatReminder)
             .filter(models.BatReminder.id == int(args["reminder_id"]),
                     models.BatReminder.owner_id == current_user.id)
             .first())
        if r is None:
            return {"error": "Reminder not found"}
        r.suspended_at = None
        r.consecutive_ignored = 0
        r.enabled = True
        db.commit()
        db.refresh(r)
        return {"reminder": _reminder_dict(r), "resumed": True}

    if name == "list_reminders":
        rems = briefing_service.list_reminders(db, current_user)
        return {"reminders": [_reminder_dict(r) for r in rems],
                "telegram_linked": telegram_service.is_telegram_linked(db, current_user)}

    if name == "create_mission":
        title = (args.get("title") or "").strip()
        if not title:
            return {"error": "A mission needs a title."}
        existing = _open_mission_titles(db, current_user).get(_norm_title(title))
        if existing is not None:
            # Already on the board — don't make a second copy. This is NOT a
            # refusal: if the user's wording carries detail the existing mission
            # lacks, the right move is to enrich it with update_mission.
            return {
                "created": False,
                "reason": "A mission with this exact title is already open — not duplicated.",
                "existing_mission": _mission_dict(existing),
                "next_step": ("Compare what the user just said with existing_mission. If their "
                              "request adds anything new (a method, a tool, a date, a priority, "
                              "notes), call update_mission to add it and tell them precisely what "
                              "you changed. Only if nothing is new, say it's already on the board "
                              "and name it."),
            }
        m = _create_one_mission(db, current_user, {**args, "title": title})
        return {"mission": _mission_dict(m)}
    if name == "create_missions":
        items = args.get("missions") or []
        if not isinstance(items, list) or not items:
            return {"error": "Provide a non-empty 'missions' array."}
        existing = _open_mission_titles(db, current_user)
        seen = set()
        created, skipped = [], []
        for spec in items:
            if not isinstance(spec, dict):
                continue
            title = (spec.get("title") or "").strip()
            if not title:
                continue
            key = _norm_title(title)
            if key in seen or key in existing:
                skipped.append(title)
                continue
            seen.add(key)
            m = _create_one_mission(db, current_user, {**spec, "title": title})
            existing[key] = m  # guard against later dupes in the same batch
            created.append(_mission_dict(m))
        return {"created": created, "created_count": len(created),
                "skipped_duplicates": skipped}
    if name == "complete_mission":
        m = mission_service.complete_mission(db, current_user, int(args["mission_id"]))
        if m is None:
            return {"error": "Mission not found"}
        return {"mission": _mission_dict(m)}
    if name == "get_mission":
        m = mission_service.get_mission(db, current_user, int(args["mission_id"]))
        if m is None:
            return {"error": "Mission not found"}
        return {"mission": _mission_dict(m)}
    if name == "reopen_mission":
        m = mission_service.get_mission(db, current_user, int(args["mission_id"]))
        if m is None:
            return {"error": "Mission not found"}
        new_status = args.get("status") or "pending"
        if new_status not in ("pending", "active"):
            return {"error": "status must be 'pending' or 'active'."}
        points_before = current_user.points
        mission_service.reopen_mission(db, current_user, m, new_status)
        # reopen_mission flushes and leaves the commit to its caller, so
        # without this the points it took back are rolled away with the row.
        db.commit()
        db.refresh(m)
        return {"mission": _mission_dict(m),
                "points_taken_back": points_before - current_user.points}
    if name == "get_habit_history":
        try:
            # Returned verbatim. Reshaping it here would give the web API and
            # Alfred two different versions of the same record, and the states
            # are the whole point of 38b — a flattened `rested` would have him
            # re-tell someone the exact thing a rest day exists to stop saying.
            out = habit_service.history(
                db, current_user, int(args["habit_id"]), args.get("month"))
        except ValueError as exc:
            return {"error": str(exc)}
        if out is None:
            return {"error": "Habit not found"}
        return out
    if name == "get_habit_rest_days":
        rows = habit_service.rest_days(
            db, current_user, int(args["habit_id"]),
            limit=int(args["limit"]) if args.get("limit") else 60)
        if rows is None:
            return {"error": "Habit not found"}
        return {"habit_id": int(args["habit_id"]), "rest_days": rows,
                "count": len(rows)}
    if name in ("get_focus_day", "get_day_stats"):
        # A plain calendar date, not an instant: "yesterday" is a day on the
        # user's clock, and _parse_dt would hand back a moment in UTC.
        try:
            day = date.fromisoformat(args["day"]) if args.get("day") else None
        except (TypeError, ValueError):
            return {"error": "day must be YYYY-MM-DD."}
        if name == "get_focus_day":
            return focus_service.day_timeline(db, current_user, day)
        return stats_service.day_stats(db, current_user, day)
    if name == "list_focus_sessions":
        # Clamped to the same range the HTTP endpoint validates, so a tool
        # call cannot pull a page the API would have refused.
        limit = max(1, min(100, int(args["limit"]) if args.get("limit") else 20))
        offset = max(0, int(args["offset"]) if args.get("offset") else 0)
        return stats_service.focus_session_log(db, current_user, limit, offset)
    if name == "get_year_activity":
        year = int(args["year"])
        if not 2000 <= year <= 2100:
            return {"error": "year must be between 2000 and 2100."}
        return stats_service.year_activity(db, current_user, year)
    if name == "get_finance_overview":
        accounts = finance_service.list_accounts(db, current_user)
        today = local_today(current_user)
        # The budget month they are actually in, not the calendar one. If
        # their month starts on payday the header on their screen does too,
        # and an overview that disagreed with the screen would make every
        # answer arguable.
        start, _window_end = finance_service.current_window(current_user, today)
        totals = finance_service.period_totals(db, current_user, start, today)
        main = finance_service.main_currency(current_user)
        return {
            "main_currency": main,
            "accounts": [
                {"id": a.id, "name": a.name, "group": a.group,
                 **_money(finance_service.account_balance_minor(db, current_user, a.id),
                          a.currency)}
                for a in accounts],
            # Nested, because the nesting IS the information: a flat list
            # cannot tell anyone that Lunch belongs under Food or that there
            # is a Clothes to put clothes in.
            "expense_categories": finance_service.category_tree(
                db, current_user, "expense"),
            "income_categories": finance_service.category_tree(
                db, current_user, "income"),
            "month_to_date": _month_to_date(
                db, current_user, totals, start, today, main),
        }
    if name == "get_money_shape":
        # Deliberately thin: every judgement about what counts as a period,
        # what a median is taken over and what a bad month means lives in
        # money_shape, so the web API and Alfred can never be told different
        # things about the same ledger.
        return money_shape.shape(db, current_user, local_today(current_user))
    if name == "list_goals":
        return {"goals": goal_service.all_progress(
            db, current_user, local_today(current_user))}
    if name == "create_goal":
        currency = str(args.get("currency") or "").strip().upper()
        try:
            # He is given real money, never minor units, for the same reason
            # he is handed `said` to read back: a number he scaled himself is
            # a number that can be out by a factor of a hundred.
            target = finance_service.to_minor(args.get("amount"), currency)
            on = args.get("target_date")
            goal = goal_service.create_goal(
                db, current_user, str(args.get("name") or ""), target, currency,
                date.fromisoformat(on) if on else None,
                args.get("account_ids") or [])
        except ValueError as exc:
            return {"error": str(exc)}
        return {"goal": goal_service.progress(
            db, current_user, goal, local_today(current_user))}
    if name == "update_goal":
        kwargs = {}
        if args.get("name"):
            kwargs["name"] = str(args["name"])
        if "account_ids" in args:
            kwargs["account_ids"] = args.get("account_ids") or []
        if args.get("clear_target_date"):
            kwargs["target_date"] = None
        elif args.get("target_date"):
            try:
                kwargs["target_date"] = date.fromisoformat(str(args["target_date"]))
            except ValueError:
                return {"error": "A date is YYYY-MM-DD."}
        try:
            goal = goal_service.get_goal(db, current_user, int(args.get("goal_id", -1)))
            if goal is None:
                return {"error": "No such goal."}
            if args.get("amount") is not None:
                kwargs["target_minor"] = finance_service.to_minor(
                    args["amount"], goal.currency)
            goal = goal_service.update_goal(db, current_user, goal.id, **kwargs)
        except ValueError as exc:
            return {"error": str(exc)}
        return {"goal": goal_service.progress(
            db, current_user, goal, local_today(current_user))}
    if name == "list_transactions":
        try:
            start = date.fromisoformat(args["start"]) if args.get("start") else None
            end = date.fromisoformat(args["end"]) if args.get("end") else None
        except (TypeError, ValueError):
            return {"error": "start and end are YYYY-MM-DD."}
        limit = max(1, min(100, int(args["limit"]) if args.get("limit") else 20))
        rows = finance_service.list_transactions(db, current_user, start, end, limit)
        return {"transactions": [_txn_dict(db, current_user, t) for t in rows],
                "count": len(rows)}
    if name == "update_transaction":
        return _correct_money(db, current_user, args)
    if name == "read_receipt":
        return _read_receipt(db, current_user, args, inbound_images)
    if name in ("log_expense", "log_income", "log_transfer"):
        return _log_money(db, current_user,
                          {"log_expense": "expense", "log_income": "income",
                           "log_transfer": "transfer"}[name], args)
    if name == "get_lists":
        rows = list_service.list_lists(db, current_user)
        counts = list_service.open_counts(db, current_user)
        # Sections come back with the lists rather than behind another tool
        # call: he needs them in the same breath to file anything.
        return {"lists": [{"name": r.name, "open_missions": counts.get(str(r.id), 0),
                           "sections": [sec.name for sec
                                        in section_service.list_sections(db, current_user, r.id)]}
                          for r in rows],
                "inbox_open_missions": counts.get(list_service.INBOX, 0)}
    if name == "create_list":
        try:
            row = list_service.create_list(
                db, current_user, name=args.get("name"), color=args.get("color"))
        except ValueError as exc:
            return {"error": str(exc)}
        return {"list": {"name": row.name}}
    if name == "create_section":
        try:
            list_id = _list_id_from_name(db, current_user, args.get("list"))
            row = section_service.create_section(
                db, current_user, list_id=list_id, name=args.get("name"))
        except ValueError as exc:
            return {"error": str(exc)}
        return {"section": {"name": row.name, "list": row.bat_list.name}}
    if name == "update_list":
        try:
            list_id = _list_id_from_name(db, current_user, args.get("list"))
            if list_id is None:
                return {"error": "The Inbox is not a list — it is where unfiled "
                                 "missions sit, so it cannot be renamed or deleted."}
            extra = {}
            if "name" in args:
                extra["name"] = args["name"]
            if "color" in args:
                extra["color"] = args["color"]
            if not extra:
                return {"error": "Give a new name or a new colour."}
            row = list_service.update_list(db, current_user, list_id, **extra)
        except ValueError as exc:
            return {"error": str(exc)}
        if row is None:
            return {"error": "List not found"}
        return {"list": {"name": row.name}}
    if name == "rename_section":
        try:
            list_id = _list_id_from_name(db, current_user, args.get("list"))
            section_id = _section_id_from_name(
                db, current_user, args.get("section"), list_id)
            if section_id is None:
                return {"error": "Name the section to rename."}
            row = section_service.rename_section(
                db, current_user, section_id, args.get("name"))
        except ValueError as exc:
            return {"error": str(exc)}
        if row is None:
            return {"error": "Section not found"}
        return {"section": {"name": row.name, "list": row.bat_list.name}}
    if name == "update_mission":
        # Only passed on when he actually sent it: `update_mission` leaves a
        # field alone when it is absent, and `list: "Inbox"` has to stay
        # distinguishable from "he said nothing about the list".
        extra = {}
        if "list" in args:
            extra["list_id"] = _list_id_from_name(db, current_user, args["list"])
        if "section" in args:
            # Against the list it is ENDING UP in: he may move it and set a
            # section in one call, and the section must exist in the new list.
            target_list = extra.get("list_id", _NOT_GIVEN)
            if target_list is _NOT_GIVEN:
                current = mission_service.get_mission(db, current_user, int(args["mission_id"]))
                target_list = current.list_id if current else None
            extra["section_id"] = _section_id_from_name(
                db, current_user, args["section"], target_list)
        m = mission_service.update_mission(
            db, current_user, int(args["mission_id"]),
            title=args.get("title"), description=args.get("description"),
            due_date=_parse_dt(args.get("due_date"), "due_date") if args.get("due_date") else None,
            priority=args.get("priority"), tags=args.get("tags"),
            location=args.get("location"), notes=args.get("notes"),
            subtasks=args.get("subtasks"),
            is_pinned=args.get("is_pinned"), is_dismissed=args.get("is_dismissed"),
            **extra)
        if m is None:
            return {"error": "Mission not found"}
        return {"mission": _mission_dict(m)}
    if name == "create_habit":
        h = habit_service.create_habit(
            db, current_user, name=args["name"],
            description=args.get("description"), frequency=args.get("frequency") or "daily",
            cue=args.get("cue"), minimum_viable=args.get("minimum_viable"),
            weekdays=args.get("weekdays"), day_of_month=args.get("day_of_month"),
            interval_days=args.get("interval_days"),
            times_per_period=args.get("times_per_period"),
            goal=args.get("goal"), step=args.get("step"),
            unit=args.get("unit"), entry_mode=args.get("entry_mode"),
            target_date=_habit_end(args, current_user))
        return {"habit": _habit_dict(h)}
    if name == "log_habit_amount":
        try:
            h = habit_service.log_amount(
                db, current_user, int(args["habit_id"]),
                amount=args.get("amount"), on=args.get("on"),
                mode=args.get("mode") or "add")
        except ValueError as exc:
            return {"error": str(exc)}
        if h is None:
            return {"error": "Habit not found"}
        return {"habit": _habit_dict(h)}
    if name == "check_in_habit":
        h = habit_service.check_in_habit(db, current_user, int(args["habit_id"]))
        if h is None:
            return {"error": "Habit not found"}
        return {"habit": _habit_dict(h)}
    if name == "update_habit":
        h = habit_service.update_habit(
            db, current_user, int(args["habit_id"]),
            name=args.get("name"), description=args.get("description"),
            frequency=args.get("frequency"), cue=args.get("cue"),
            minimum_viable=args.get("minimum_viable"),
            weekdays=args.get("weekdays"), day_of_month=args.get("day_of_month"),
            interval_days=args.get("interval_days"),
            times_per_period=args.get("times_per_period"),
            # Only what he actually sent: _NOT_SET means "leave it", and
            # passing None for every unmentioned field would clear the goal
            # off a habit he was merely renaming.
            **{f: args[f] for f in ("goal", "step", "unit", "entry_mode")
               if f in args},
            # The same rule for the end date: None takes it off, so it is
            # only ever sent when he was asked to.
            **({"target_date": None} if args.get("clear_target_date")
               else {"target_date": _habit_end(args, current_user)}
               if args.get("target_date") or args.get("for_days") is not None else {}))
        if h is None:
            return {"error": "Habit not found"}
        return {"habit": _habit_dict(h)}
    if name in ("rest_habit", "unrest_habit"):
        fn = (habit_service.skip_habit if name == "rest_habit"
              else habit_service.unskip_habit)
        kwargs = {"on": args.get("on")}
        if name == "rest_habit":
            kwargs["note"] = args.get("note")
        out = fn(db, current_user, int(args["habit_id"]), **kwargs)
        if out is None:
            return {"error": "Habit not found"}
        return out
    if name == "create_event" and args.get("repeat_weekly_until"):
        made = calendar_service.create_weekly_events(
            db, current_user, title=args["title"],
            start_time=_parse_dt_local(args["start_time"], "start_time", current_user),
            end_time=_parse_dt_local(args.get("end_time"), "end_time", current_user) if args.get("end_time") else None,
            until=args["repeat_weekly_until"], description=args.get("description"),
            color=args.get("color"))
        tz = user_tz(current_user)
        return {"count": len(made), "first": _event_dict(made[0], tz),
                "last": _event_dict(made[-1], tz)}
    if name == "create_event":
        mission_id = args.get("mission_id")
        e = calendar_service.create_event(
            db, current_user, title=args["title"],
            start_time=_parse_dt_local(args["start_time"], "start_time", current_user),
            description=args.get("description"),
            end_time=_parse_dt_local(args.get("end_time"), "end_time", current_user) if args.get("end_time") else None,
            color=args.get("color"),
            mission_id=int(mission_id) if mission_id is not None else None)
        if e is None:
            return {"error": "Event not created"}
        return {"event": _event_dict(e, user_tz(current_user))}
    if name == "update_event":
        mission_id = args.get("mission_id")
        e = calendar_service.update_event(
            db, current_user, int(args["event_id"]),
            title=args.get("title"), description=args.get("description"),
            start_time=_parse_dt_local(args.get("start_time"), "start_time", current_user) if args.get("start_time") else None,
            end_time=_parse_dt_local(args.get("end_time"), "end_time", current_user) if args.get("end_time") else None,
            color=args.get("color"),
            mission_id=int(mission_id) if mission_id is not None else None)
        if e is None:
            return {"error": "Event not found"}
        return {"event": _event_dict(e, user_tz(current_user))}
    if name == "create_note":
        n = notes_service.create_note(
            db, current_user, title=args.get("title") or "",
            body=args.get("body"), category=args.get("category"),
            tags=args.get("tags"))
        return {"note": _note_dict(n)}
    if name == "update_note":
        n = notes_service.update_note(
            db, current_user, int(args["note_id"]), title=args.get("title"),
            body=args.get("body"), category=args.get("category"),
            tags=args.get("tags"), is_pinned=args.get("is_pinned"))
        if n is None:
            return {"error": "Note not found"}
        return {"note": _note_dict(n)}
    if name == "toggle_pin":
        n = notes_service.toggle_pin(db, current_user, int(args["note_id"]))
        if n is None:
            return {"error": "Note not found"}
        return {"note": _note_dict(n)}
    if name == "alfred_remember":
        title = (args.get("title") or "").strip()
        content = (args.get("content") or "").strip()
        if not title or not content:
            return {"error": "title and content are both required"}
        existing = next(
            (n for n in _memory_notes(db, current_user) if (n.title or "").strip() == title),
            None,
        )
        if existing is not None:
            n = notes_service.update_note(db, current_user, existing.id, body=content)
            return {"note": {"id": n.id, "title": n.title}, "updated": True}
        n = notes_service.create_note(db, current_user, title=title, body=content, tags=MEMORY_TAG)
        return {"note": {"id": n.id, "title": n.title}, "updated": False}
    if name == "create_countdown":
        c = countdown_service.create_countdown(
            db, current_user, title=args["title"],
            target_date=_parse_dt_local(args["target_date"], "target_date", current_user))
        return {"countdown": _countdown_dict(c)}
    if name == "update_countdown":
        c = countdown_service.update_countdown(
            db, current_user, int(args["countdown_id"]),
            title=args.get("title"),
            target_date=_parse_dt_local(args.get("target_date"), "target_date", current_user) if args.get("target_date") else None)
        if c is None:
            return {"error": "Countdown not found"}
        return {"countdown": _countdown_dict(c)}
    if name == "set_briefing":
        try:
            b = briefing_service.upsert_briefing(
                db, current_user, kind=args["kind"],
                enabled=args.get("enabled"), send_time=args.get("send_time"),
                include_missions=args.get("include_missions"),
                include_habits=args.get("include_habits"),
                include_events=args.get("include_events"),
                include_focus=args.get("include_focus"),
                include_news=args.get("include_news"),
                news_topics=args.get("news_topics"))
        except ValueError as exc:
            return {"error": str(exc)}
        result = {"briefing": _briefing_dict(b)}
        if not telegram_service.is_telegram_linked(db, current_user):
            result["note"] = ("Saved, but no Telegram is linked yet — briefings are "
                              "delivered over Telegram, so link it in Profile to receive them.")
        return result
    if name == "create_reminder":
        try:
            r = briefing_service.create_reminder(
                db, current_user, message=args["message"], recurrence=args["recurrence"],
                send_time=args["send_time"], weekdays=args.get("weekdays"),
                offset_days=args.get("offset_days"),
                day_of_month=args.get("day_of_month"), run_date=args.get("run_date"),
                ends_on=args.get("ends_on"),
            mission_id=args.get("mission_id"), habit_id=args.get("habit_id"),
            )
        except ValueError as exc:
            return {"error": str(exc)}
        result = {"reminder": _reminder_dict(r)}
        if not telegram_service.is_telegram_linked(db, current_user):
            result["note"] = ("Saved, but no Telegram is linked yet — reminders are "
                              "delivered over Telegram, so link it in Profile to receive them.")
        return result
    if name == "update_reminder":
        try:
            r = briefing_service.update_reminder(
                db, current_user, int(args["reminder_id"]),
                message=args.get("message"), enabled=args.get("enabled"),
                recurrence=args.get("recurrence"), send_time=args.get("send_time"),
                offset_days=args.get("offset_days"),
                weekdays=args.get("weekdays"), day_of_month=args.get("day_of_month"),
                run_date=args.get("run_date"), ends_on=args.get("ends_on"),
            mission_id=args.get("mission_id"), habit_id=args.get("habit_id"),
            )
        except ValueError as exc:
            return {"error": str(exc)}
        if r is None:
            return {"error": "Reminder not found"}
        return {"reminder": _reminder_dict(r)}
    if name == "get_nudge_settings":
        from services import autopilot, nudges
        return {"nudges": {
            "enabled": bool(getattr(current_user, "nudges_enabled", True)),
            "quiet_start": getattr(current_user, "nudge_quiet_start", None) or nudges.DEFAULT_QUIET_START,
            "quiet_end": getattr(current_user, "nudge_quiet_end", None) or nudges.DEFAULT_QUIET_END,
            "per_day": getattr(current_user, "nudges_per_day", None) or nudges.DEFAULT_PER_DAY,
            "sort_small_late": autopilot.acts_alone(current_user),
            "work_overnight": bool(current_user.alfred_overnight),
        }}
    if name in ("start_work", "list_work", "stop_work"):
        try:
            return _work(db, current_user, name, args)
        except (ValueError, TypeError) as exc:
            return {"error": str(exc)}
    if name == "undo_last_action":
        from services import alfred_actions
        out = alfred_actions.undo_last(db, current_user)
        if not out["found"]:
            return {"error": "Nothing you changed in the past day can be undone."}
        return {"undone": out["undone"], "left_alone_because_changed_since": out["left_alone"]}
    if name == "set_nudge_settings":
        import re as _re
        hhmm = _re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
        if "enabled" in args and args["enabled"] is not None:
            current_user.nudges_enabled = bool(args["enabled"])
        for field, col in (("quiet_start", "nudge_quiet_start"), ("quiet_end", "nudge_quiet_end")):
            val = args.get(field)
            if val is not None:
                val = str(val).strip()
                if not hhmm.match(val):
                    return {"error": f"{field} must be HH:MM (24-hour), got {val!r}."}
                setattr(current_user, col, val)
        if args.get("per_day") is not None:
            try:
                per_day = int(args["per_day"])
            except (TypeError, ValueError):
                return {"error": "per_day must be a number."}
            if not 1 <= per_day <= 10:
                return {"error": "per_day must be between 1 and 10."}
            current_user.nudges_per_day = per_day
        if args.get("sort_small_late") is not None:
            current_user.alfred_acts = bool(args["sort_small_late"])
        if args.get("work_overnight") is not None:
            current_user.alfred_overnight = bool(args["work_overnight"])
        db.commit()
        return execute_tool(db, current_user, "get_nudge_settings", {})
    if name == "review_loose_ends":
        from services import completeness
        return completeness.review(db, current_user)
    if name == "find_on_board":
        from services import board_search
        return board_search.search(db, current_user, str(args.get("query") or ""),
                                   kinds=args.get("kinds"))
    if name == "suggest_focus_length":
        return focus_service.suggested_focus_minutes(db, current_user)
    if name == "get_active_focus_session":
        active = focus_service.active_focus_session(db, current_user)
        if active is None:
            return {"active": None, "note": "No focus session is currently running."}
        return {"active": _active_session_dict(active)}
    if name == "log_past_focus":
        try:
            session = focus_service.log_past_session(
                db, current_user,
                minutes=int(args["minutes"]),
                when=(_parse_dt_local(args.get("when"), "when", current_user) if args.get("when")
                      else None),
                mission_id=args.get("mission_id"),
                habit_id=args.get("habit_id"),
                )
        except ValueError as exc:
            return {"error": str(exc), "logged": False}
        return {"logged": True, "minutes": session.duration_minutes,
                "started_at": _iso(session.start_time),
                "note": "Recorded as manually logged. No Bat Points for backfilled time."}
    if name == "start_focus_session":
        existing = focus_service.active_focus_session(db, current_user)
        if existing is not None:
            return {"error": "A focus session is already running — stop it first.",
                    "active": _active_session_dict(existing)}
        planned = args.get("planned_minutes")
        if planned is not None:
            try:
                planned = int(planned)
            except (TypeError, ValueError):
                return {"error": "planned_minutes must be a number."}
            if not 5 <= planned <= 180:
                return {"error": "planned_minutes must be between 5 and 180."}
        try:
            s = focus_service.start_focus_session(
                db, current_user,
                mission_id=int(args["mission_id"]) if args.get("mission_id") else None,
                habit_id=int(args["habit_id"]) if args.get("habit_id") else None,
                planned_minutes=planned)
        except ValueError as exc:
            return {"error": str(exc)}
        result = _session_dict(s)
        if planned:
            result["planned_minutes"] = planned
            result["note"] = (f"Timer running for {planned} minutes. It ends on its own and I'll "
                              "message you here when it's complete — no screen to watch.")
        else:
            result["note"] = FOCUS_NO_LIVE_SYNC_NOTE + " Tell me 'stop' when you're done and I'll log the time."
        return {"session": result}
    if name == "stop_focus_session":
        active = focus_service.active_focus_session(db, current_user)
        if active is None:
            return {"note": "No focus session is currently running."}
        s = focus_service.end_focus_session(db, current_user, active.id)
        if s is None:
            return {"note": "No focus session is currently running."}
        out = _session_dict(s)
        if getattr(s, "discarded", False):
            out["note"] = "That was under 5 minutes, so it wasn't logged."
        return {"session": out}
    if name == "end_focus_session":
        s = focus_service.end_focus_session(db, current_user, int(args["session_id"]))
        if s is None:
            return {"error": "Focus session not found"}
        return {"session": _session_dict(s)}

    raise ValueError(f"Unknown tool: {name}")
