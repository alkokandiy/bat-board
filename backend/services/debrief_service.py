"""Looking back over a day, or the week it belongs to.

Reports the record and never grades it: no percentage, no score, nothing that
turns a day into a mark out of ten. What was done comes first, and what was
left arrives as something to decide about rather than something to answer for.

Nothing is worked out twice here. Whether a habit was kept, missed or resting
on a day is `habit_service.history`, and the minutes are
`focus_service.day_timeline` — the same answers the calendar and the timer
give — so the debrief cannot disagree with the screens it summarises.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

import models
from services import focus_service, habit_service
from services.timezones import day_bounds_utc, local_today, user_tz


def _mission(m: models.BatMission) -> dict:
    return {"id": m.id, "title": m.title, "priority": m.priority,
            "due_date": m.due_date.date().isoformat() if m.due_date else None}


def _is_flexible(habit: models.BatHabit) -> bool:
    """Promised so many times a week or month, on no particular day.

    No single day can be said to have missed one of these. "Run three times a
    week" has not failed on Tuesday, and the day-by-day record, which has only
    days to work with, would call four of the seven a miss.
    """
    if habit.frequency == "weekly":
        return not habit.weekdays
    if habit.frequency == "monthly":
        return not habit.day_of_month
    return False


def debrief(db: Session, user: models.BatAccount, day: Optional[date] = None,
            span: str = "day") -> dict:
    """What the day held. `span="week"` is Monday up to and including `day`."""
    if span not in ("day", "week"):
        raise ValueError("span must be day or week.")
    today = local_today(user)
    day = day or today
    if day > today:
        raise ValueError("That day has not happened yet.")
    first = day - timedelta(days=day.weekday()) if span == "week" else day
    dates = [first + timedelta(days=i) for i in range((day - first).days + 1)]
    wanted = {d.isoformat() for d in dates}

    tz = user_tz(user)
    start = day_bounds_utc(first, tz)[0]
    end = day_bounds_utc(day, tz)[1]

    mine = db.query(models.BatMission).filter(models.BatMission.owner_id == user.id)
    done = (mine.filter(models.BatMission.status == "completed",
                        models.BatMission.completed_at >= start,
                        models.BatMission.completed_at < end)
            .order_by(models.BatMission.completed_at).all())
    # A due date is a calendar date held at UTC midnight, so it is compared
    # with one, never with the local day's own bounds.
    after = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(days=1)
    left = (mine.filter(models.BatMission.status == "pending",
                        models.BatMission.is_dismissed.is_(False),
                        models.BatMission.due_date.isnot(None),
                        models.BatMission.due_date < after)
            .order_by(models.BatMission.due_date, models.BatMission.id).all())

    habits = []
    for habit in (db.query(models.BatHabit)
                  .filter(models.BatHabit.owner_id == user.id)
                  .order_by(models.BatHabit.id).all()):
        states = [d["state"]
                  for month in sorted({d.strftime("%Y-%m") for d in dates})
                  for d in habit_service.history(db, user, habit.id, month)["days"]
                  if d["date"] in wanted]
        kept = states.count("done")
        if _is_flexible(habit):
            # Only the week has a number to be measured against.
            times = habit.times_per_period or 1
            asked = (times if span == "week" and habit.frequency == "weekly"
                     and any(s in ("done", "missed", "today") for s in states) else None)
        else:
            asked = sum(s in ("done", "missed", "today") for s in states)
        rested = states.count("rested")
        if kept or asked or rested:
            habits.append({"id": habit.id, "name": habit.name, "kept": kept,
                           "asked": asked, "rested": rested,
                           "last_day_state": states[-1]})

    return {
        "span": span,
        "start": first.isoformat(),
        "end": day.isoformat(),
        "is_today": day == today,
        "done": [_mission(m) for m in done],
        "left": [_mission(m) for m in left],
        "habits": habits,
        "focus": [{"date": d.isoformat(),
                   "minutes": focus_service.day_timeline(db, user, d)["total_minutes"]}
                  for d in dates],
    }
