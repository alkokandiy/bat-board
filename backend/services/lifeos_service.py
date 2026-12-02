"""One read of the whole board, for a program outside the browser.

A desktop client wants the state of someone's day in a single call rather than
eight. This assembles it from the services that already own each piece, so
there is no second definition of "done today" or "this week" to drift from the
one the app itself uses.

"Today" is the TOKEN OWNER's today, resolved through `services.timezones` —
never a fixed zone. Rule 1: nothing here may decide that somebody lives in one
place, and a summary that buckets a Tashkent evening into a London yesterday
is wrong for everybody including the person who asked for it.

Deliberately excluded: money. The ledger is the most sensitive thing on the
board and a token kept in a file on a laptop is not the right key for it. If
it is ever wanted here it should be its own scope, asked for on purpose.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

import models
from services import finance_service, habit_service
from services.timezones import day_bounds_utc, local_date, local_today, user_tz

MAX_MISSIONS = 20
MAX_NOTES = 5
EXCERPT_CHARS = 200


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _missions(db: Session, user: models.BatAccount) -> list:
    """Open missions, soonest first, undated last.

    Undated last rather than first: a mission with no date is not urgent, and
    sorting NULLs to the top buries everything that actually has a deadline.
    """
    rows = (db.query(models.BatMission)
            .filter(models.BatMission.owner_id == user.id,
                    models.BatMission.status != "completed",
                    models.BatMission.is_dismissed.is_(False))
            .all())
    rows.sort(key=lambda m: (m.due_date is None, m.due_date or datetime.max, m.id))

    sections = {s.id: s.name for s in
                db.query(models.BatSection)
                .filter(models.BatSection.owner_id == user.id).all()}

    out = []
    for m in rows[:MAX_MISSIONS]:
        out.append({
            "id": m.id,
            "title": m.title,
            "status": m.status,
            "priority": getattr(m, "priority", None),
            "due_date": m.due_date.date().isoformat() if m.due_date else None,
            "section": sections.get(m.section_id),
        })
    return out


def _habits(db: Session, user: models.BatAccount) -> list:
    """Each habit, with "done" meaning exactly what the habits page means.

    `done_this_period >= times_target` — NOT "was it touched today". "Three
    times a week" is not kept on the first of the three, and a client showing
    a tick after one of them would be telling the person something the app
    itself does not say. Both figures are computed by `habit_service`, so
    there is no second definition here to drift from it.
    """
    out = []
    for h in habit_service.list_habits(db, user):
        target = int(getattr(h, "times_target", 1) or 1)
        done = int(getattr(h, "done_this_period", 0) or 0)
        out.append({
            "id": h.id,
            "name": h.name,
            "done_today": done >= target,
            "streak": int(h.streak or 0),
            "resting": bool(getattr(h, "resting_today", False)),
        })
    return out


def _focus(db: Session, user: models.BatAccount) -> dict:
    tz = user_tz(user)
    today = local_today(user)
    day_start, day_end = day_bounds_utc(today, tz)
    week_start, _ = day_bounds_utc(today - timedelta(days=6), tz)

    def minutes_between(start, end):
        total = 0
        rows = (db.query(models.BatFocus)
                .filter(models.BatFocus.owner_id == user.id,
                        models.BatFocus.start_time >= start.replace(tzinfo=None),
                        models.BatFocus.start_time < end.replace(tzinfo=None))
                .all())
        for s in rows:
            total += int(s.duration_minutes or 0)
        return total

    running = (db.query(models.BatFocus)
               .filter(models.BatFocus.owner_id == user.id,
                       models.BatFocus.end_time.is_(None))
               .order_by(models.BatFocus.start_time.desc())
               .first())

    active = None
    if running is not None:
        title = None
        if running.mission_id:
            m = (db.query(models.BatMission)
                 .filter(models.BatMission.id == running.mission_id,
                         models.BatMission.owner_id == user.id).first())
            title = m.title if m else None
        elif running.habit_id:
            h = (db.query(models.BatHabit)
                 .filter(models.BatHabit.id == running.habit_id,
                         models.BatHabit.owner_id == user.id).first())
            title = h.name if h else None
        active = {"title": title, "started_at": _iso(running.start_time)}

    return {
        "today_minutes": minutes_between(day_start, day_end),
        "week_minutes": minutes_between(week_start, day_end),
        "active": active,
    }


def _countdowns(db: Session, user: models.BatAccount) -> list:
    rows = (db.query(models.BatCountdown)
            .filter(models.BatCountdown.owner_id == user.id)
            .order_by(models.BatCountdown.target_date).all())
    return [{"title": c.title, "target_date": c.target_date.date().isoformat()}
            for c in rows]


def _calendar_today(db: Session, user: models.BatAccount) -> list:
    tz = user_tz(user)
    start, end = day_bounds_utc(local_today(user), tz)
    rows = (db.query(models.CalendarEvent)
            .filter(models.CalendarEvent.owner_id == user.id,
                    models.CalendarEvent.start_time >= start.replace(tzinfo=None),
                    models.CalendarEvent.start_time < end.replace(tzinfo=None))
            .order_by(models.CalendarEvent.start_time).all())
    return [{"title": e.title, "start": _iso(e.start_time), "end": _iso(e.end_time)}
            for e in rows]


def _notes(db: Session, user: models.BatAccount) -> list:
    rows = (db.query(models.BatNote)
            .filter(models.BatNote.owner_id == user.id)
            .order_by(models.BatNote.updated_at.desc())
            .limit(MAX_NOTES).all())
    out = []
    for n in rows:
        body = (n.body or "").strip()
        out.append({
            "id": n.id,
            "title": n.title or "",
            "excerpt": body[:EXCERPT_CHARS],
            "updated_at": _iso(n.updated_at),
        })
    return out


def summary(db: Session, user: models.BatAccount,
            include_finance: bool = False) -> dict:
    """The whole shape in one read.

    Every list is empty rather than absent when there is nothing — a client
    should not have to distinguish "no habits" from "the habits key is
    missing".

    `finance` is null unless the caller was granted it AND the user has the
    money track on. Null for both reasons on purpose: a client should render
    "no money here" identically whether the token lacks the scope or the
    feature is off, and telling it which would leak what a token cannot see.
    """
    focus = _focus(db, user)
    focus["by_day_last_7"] = _focus_by_day(db, user)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "missions": _missions(db, user),
        "missions_counts": _mission_counts(db, user),
        "habits": _habits(db, user),
        "habits_summary": _habits_summary(db, user),
        "focus": focus,
        "countdowns": _countdowns(db, user),
        "calendar_today": _calendar_today(db, user),
        "notes": _notes(db, user),
        "points": user.points,
        "finance": _finance(db, user) if include_finance else None,
    }


# --- counts, so a client need not sum the lists itself ---------------------

def _mission_counts(db: Session, user: models.BatAccount) -> dict:
    tz = user_tz(user)
    today = local_today(user)
    day_start, day_end = day_bounds_utc(today, tz)
    week_start, _ = day_bounds_utc(today - timedelta(days=6), tz)
    now = datetime.now(timezone.utc)

    rows = (db.query(models.BatMission)
            .filter(models.BatMission.owner_id == user.id,
                    models.BatMission.is_dismissed.is_(False)).all())

    def completed_between(start, end):
        total = 0
        for m in rows:
            at = m.completed_at
            if m.status != "completed" or at is None:
                continue
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            if start <= at < end:
                total += 1
        return total

    open_rows = [m for m in rows if m.status != "completed"]
    overdue = 0
    for m in open_rows:
        due = m.due_date
        if due is None:
            continue
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        # Overdue means the day it was due has FINISHED in the user's own
        # timezone. A mission due today is not late at nine in the morning.
        if local_date(due, tz) < today:
            overdue += 1

    return {
        "open": len(open_rows),
        "overdue": overdue,
        "done_today": completed_between(day_start, day_end),
        "done_this_week": completed_between(week_start, day_end),
    }


def _habits_summary(db: Session, user: models.BatAccount) -> dict:
    """Rest is not a miss, here as everywhere: a rested habit is counted as
    rested and is NOT also counted as still due."""
    due = done = rested = 0
    for h in habit_service.list_habits(db, user):
        target = int(getattr(h, "times_target", 1) or 1)
        kept = int(getattr(h, "done_this_period", 0) or 0) >= target
        resting = bool(getattr(h, "resting_today", False))
        if kept:
            done += 1
        if resting:
            rested += 1
        if getattr(h, "due_today", False) and not kept and not resting:
            due += 1
    return {"due_today": due, "done_today": done, "rested_today": rested}


def _focus_by_day(db: Session, user: models.BatAccount) -> list:
    """The last seven local days, oldest first, zeros included.

    Zeros included on purpose: a client drawing a bar chart needs the empty
    days to be there, and a gap it has to infer is a gap it will get wrong.
    """
    tz = user_tz(user)
    today = local_today(user)
    out = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        start, end = day_bounds_utc(day, tz)
        minutes = 0
        for s in (db.query(models.BatFocus)
                  .filter(models.BatFocus.owner_id == user.id,
                          models.BatFocus.start_time >= start.replace(tzinfo=None),
                          models.BatFocus.start_time < end.replace(tzinfo=None)).all()):
            minutes += int(s.duration_minutes or 0)
        out.append({"date": day.isoformat(), "minutes": minutes})
    return out


# --- money, only for a token that was granted it ---------------------------

MAX_TOP_CATEGORIES = 6
MAX_RECENT = 8


def _period_window(user: models.BatAccount, today) -> tuple:
    """The user's own budget month, which need not start on the 1st."""
    start_day = finance_service.period_start_day(user)
    if today.day >= start_day:
        start = today.replace(day=start_day)
    else:
        prev = (today.replace(day=1) - timedelta(days=1))
        start = prev.replace(day=min(start_day, prev.day))
    nxt = (start.replace(day=28) + timedelta(days=7)).replace(day=start_day)
    return start, nxt - timedelta(days=1)


def _finance(db: Session, user: models.BatAccount) -> Optional[dict]:
    if not finance_service.is_enabled(db, user):
        return None

    today = local_today(user)
    start, end = _period_window(user, today)
    rows = finance_service.list_transactions(db, user, start, end, limit=100000)

    accounts = {a.id: a for a in finance_service.list_accounts(db, user, True)}
    categories = {c.id: c for c in finance_service.list_categories(db, user)}

    # PER CURRENCY, never converted. `rate_to_main` exists on the row but
    # nothing populates it, so it is always 1.0 — converting by it would
    # silently equate a dollar with a som. A figure that cannot be computed
    # honestly is not reported as if it could.
    by_currency: dict = {}
    today_income = {}
    today_expense = {}
    cat_totals: dict = {}

    for t in rows:
        code = t.currency
        bucket = by_currency.setdefault(code, {"currency": code, "income": 0,
                                               "expense": 0, "net": 0})
        if t.kind == "income":
            bucket["income"] += t.amount_minor
            if t.occurred_on == today:
                today_income[code] = today_income.get(code, 0) + t.amount_minor
        elif t.kind == "expense":
            bucket["expense"] += t.amount_minor
            if t.occurred_on == today:
                today_expense[code] = today_expense.get(code, 0) + t.amount_minor
            cat = categories.get(t.category_id)
            parent = categories.get(cat.parent_id) if cat and cat.parent_id else None
            name = (parent or cat).name if cat else "Uncategorised"
            key = (name, code)
            cat_totals[key] = cat_totals.get(key, 0) + t.amount_minor
        # A transfer is neither, here as in every other total.
        bucket["net"] = bucket["income"] - bucket["expense"]

    top = sorted(cat_totals.items(), key=lambda kv: kv[1], reverse=True)[:MAX_TOP_CATEGORIES]

    recent = []
    for t in rows[:MAX_RECENT]:
        cat = categories.get(t.category_id)
        parent = categories.get(cat.parent_id) if cat and cat.parent_id else None
        account = accounts.get(t.from_account_id or t.to_account_id)
        recent.append({
            "date": t.occurred_on.isoformat(),
            "kind": t.kind,
            "amount": t.amount_minor,
            "currency": t.currency,
            "category": (cat.name if cat else None),
            "parent_category": (parent.name if parent else None),
            "account": account.name if account else None,
            # No note and no description. A free-text note is the most
            # revealing field on a transaction and a summary does not need it.
        })

    return {
        "main_currency": finance_service.main_currency(user),
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        # Named `period_totals_by_currency`, not `period_totals`: the shape is
        # a LIST per currency, and a client reading a single object where a
        # list is sent would show one currency as if it were the total.
        "period_totals_by_currency": sorted(by_currency.values(),
                                            key=lambda b: b["currency"]),
        "today_totals_by_currency": sorted(
            ({"currency": c,
              "income": today_income.get(c, 0),
              "expense": today_expense.get(c, 0)}
             for c in set(today_income) | set(today_expense)),
            key=lambda b: b["currency"]),
        "top_expense_categories": [
            {"name": name, "currency": code, "amount": amount}
            for (name, code), amount in top],
        "recent": recent,
        "accounts": [
            {"name": a.name, "group": a.group, "currency": a.currency,
             "balance": finance_service.account_balance_minor(db, user, a.id)}
            for a in accounts.values()],
    }
