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
from services import habit_service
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


def summary(db: Session, user: models.BatAccount) -> dict:
    """The whole shape in one read. Every list is empty rather than absent when
    there is nothing — a client should not have to distinguish "no habits"
    from "the habits key is missing"."""
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "missions": _missions(db, user),
        "habits": _habits(db, user),
        "focus": _focus(db, user),
        "countdowns": _countdowns(db, user),
        "calendar_today": _calendar_today(db, user),
        "notes": _notes(db, user),
        "points": user.points,
    }
