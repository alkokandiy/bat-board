"""Focus-stats business logic.

Plain importable functions — no FastAPI request/response objects.
Alfred's tool layer will call these directly later.

_completed_sessions_query / _compute_focus_stats moved verbatim out of
main.py (not duplicated); get_focus_stats is the thin wrapper Alfred
will call.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

import models
from services import habit_schedule
from services.focus_service import FOCUS_MODES
from services.timezones import day_bounds_utc, local_date, local_today, user_tz


def _completed_sessions_query(db: Session, current_user: models.BatAccount):
    return db.query(models.BatFocus).filter(
        models.BatFocus.owner_id == current_user.id,
        models.BatFocus.end_time.isnot(None),
        models.BatFocus.duration_minutes > 0,
    )


def focus_session_log(
    db: Session,
    current_user: models.BatAccount,
    limit: int = 20,
    offset: int = 0,
) -> dict:
    base = _completed_sessions_query(db, current_user)
    total = base.count()
    sessions = (
        base.order_by(models.BatFocus.start_time.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    mission_ids = {s.mission_id for s in sessions if s.mission_id}
    habit_ids = {s.habit_id for s in sessions if s.habit_id}
    mission_names = {}
    if mission_ids:
        mission_names = {
            m.id: m.title
            for m in db.query(models.BatMission).filter(
                models.BatMission.id.in_(mission_ids),
                models.BatMission.owner_id == current_user.id,
            ).all()
        }
    habit_names = {}
    if habit_ids:
        habit_names = {
            h.id: h.name
            for h in db.query(models.BatHabit).filter(
                models.BatHabit.id.in_(habit_ids),
                models.BatHabit.owner_id == current_user.id,
            ).all()
        }

    items = []
    for s in sessions:
        items.append({
            "id": s.id,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "duration_minutes": s.duration_minutes,
            "mission_id": s.mission_id,
            "mission_name": mission_names.get(s.mission_id) if s.mission_id else None,
            "habit_id": s.habit_id,
            "habit_name": habit_names.get(s.habit_id) if s.habit_id else None,
        })

    return {"total": total, "limit": limit, "offset": offset, "items": items}


def _compute_focus_stats(db: Session, current_user: models.BatAccount, period: str) -> dict:
    # Periods, heatmap days and the streak follow the user's local calendar.
    tz = user_tz(current_user)
    today = local_today(current_user)

    if period == "day":
        range_start = today
        range_end = today
    elif period == "week":
        range_start = today - timedelta(days=today.weekday())
        range_end = range_start + timedelta(days=6)
    elif period == "month":
        range_start = today.replace(day=1)
        range_end = (range_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    elif period == "year":
        range_start = today.replace(month=1, day=1)
        range_end = today.replace(month=12, day=31)
    else:  # all
        range_start = None
        range_end = None

    q = _completed_sessions_query(db, current_user)
    if range_start:
        q = q.filter(models.BatFocus.end_time >= day_bounds_utc(range_start, tz)[0])
    if range_end:
        q = q.filter(models.BatFocus.end_time < day_bounds_utc(range_end, tz)[1])
    sessions = q.all()

    total_minutes = 0
    total_sessions = len(sessions)
    mission_agg = defaultdict(lambda: {"minutes": 0, "sessions": 0})
    habit_agg = defaultdict(lambda: {"minutes": 0, "sessions": 0})
    unassigned = {"minutes": 0, "sessions": 0}
    mode_agg = defaultdict(lambda: {"minutes": 0, "sessions": 0})
    heatmap = defaultdict(int)
    days_with_sessions = set()

    for s in sessions:
        total_minutes += s.duration_minutes
        d = local_date(s.end_time, tz)
        heatmap[d] += s.duration_minutes
        # Sessions recorded before modes existed have mode NULL → "unknown".
        mode_key = s.mode if s.mode in FOCUS_MODES else "unknown"
        mode_agg[mode_key]["minutes"] += s.duration_minutes
        mode_agg[mode_key]["sessions"] += 1
        days_with_sessions.add(d)
        if s.mission_id is not None:
            mission_agg[s.mission_id]["minutes"] += s.duration_minutes
            mission_agg[s.mission_id]["sessions"] += 1
        elif s.habit_id is not None:
            habit_agg[s.habit_id]["minutes"] += s.duration_minutes
            habit_agg[s.habit_id]["sessions"] += 1
        else:
            unassigned["minutes"] += s.duration_minutes
            unassigned["sessions"] += 1

    breakdown = []
    if mission_agg:
        mission_rows = db.query(models.BatMission).filter(
            models.BatMission.id.in_(list(mission_agg.keys())),
            models.BatMission.owner_id == current_user.id,
        ).all()
        mission_names = {m.id: m.title for m in mission_rows}
        for mid, agg in mission_agg.items():
            breakdown.append({
                "type": "mission",
                "id": mid,
                "name": mission_names.get(mid, f"Mission #{mid}"),
                "minutes": agg["minutes"],
                "sessions": agg["sessions"],
                "percent": round(agg["minutes"] / total_minutes * 100, 1) if total_minutes else 0.0,
            })
    if habit_agg:
        habit_rows = db.query(models.BatHabit).filter(
            models.BatHabit.id.in_(list(habit_agg.keys())),
            models.BatHabit.owner_id == current_user.id,
        ).all()
        habit_names = {h.id: h.name for h in habit_rows}
        for hid, agg in habit_agg.items():
            breakdown.append({
                "type": "habit",
                "id": hid,
                "name": habit_names.get(hid, f"Habit #{hid}"),
                "minutes": agg["minutes"],
                "sessions": agg["sessions"],
                "percent": round(agg["minutes"] / total_minutes * 100, 1) if total_minutes else 0.0,
            })
    if unassigned["sessions"] > 0:
        breakdown.append({
            "type": "none",
            "id": None,
            "name": "Unassigned",
            "minutes": unassigned["minutes"],
            "sessions": unassigned["sessions"],
            "percent": round(unassigned["minutes"] / total_minutes * 100, 1) if total_minutes else 0.0,
        })
    breakdown.sort(key=lambda b: b["minutes"], reverse=True)

    mode_breakdown = [
        {
            "mode": mode,
            "minutes": agg["minutes"],
            "sessions": agg["sessions"],
            "percent": round(agg["minutes"] / total_minutes * 100, 1) if total_minutes else 0.0,
        }
        for mode, agg in mode_agg.items()
    ]
    mode_breakdown.sort(key=lambda m: (m["mode"] == "unknown", -m["minutes"]))

    streak = 0
    d = today
    while d in days_with_sessions:
        streak += 1
        d -= timedelta(days=1)

    daily_heatmap = [
        {"date": (today - timedelta(days=i)).isoformat(), "minutes": heatmap.get(today - timedelta(days=i), 0)}
        for i in range(34, -1, -1)
    ]

    return {
        "period": period,
        "range_start": range_start.isoformat() if range_start else None,
        "range_end": range_end.isoformat() if range_end else None,
        "total_minutes": total_minutes,
        "total_sessions": total_sessions,
        "current_streak_days": streak,
        "breakdown": breakdown,
        "mode_breakdown": mode_breakdown,
        "daily_heatmap": daily_heatmap,
    }


def get_focus_stats(
    db: Session,
    current_user: models.BatAccount,
    period: str = "week",
) -> dict:
    """Thin wrapper Alfred's tool layer will call directly."""
    return _compute_focus_stats(db, current_user, period)


def year_activity(db: Session, current_user: models.BatAccount, year: int) -> dict:
    """What each day of a year had in it, for the year view's heatmap.

    Sparse on purpose: only days with something in them are returned, so a
    year costs a few hundred rows rather than 365 mostly-empty ones.

    Two numbers, because they answer different questions. `minutes` is
    effort — time actually spent — and `done` is output: missions completed
    plus habits kept. A day of three hours' focus and nothing finished is a
    real day, and so is the reverse; one number would hide both.
    """
    tz = user_tz(current_user)
    start = date(year, 1, 1)
    end = date(year, 12, 31)
    # Widened a day each way: a local day near the year's edge reaches into
    # the neighbouring year in UTC.
    lo, _ = day_bounds_utc(start - timedelta(days=1), tz)
    _, hi = day_bounds_utc(end + timedelta(days=1), tz)

    days: dict = defaultdict(lambda: {"minutes": 0, "done": 0})

    focus_rows = (
        db.query(models.BatFocus.start_time, models.BatFocus.duration_minutes)
        .filter(models.BatFocus.owner_id == current_user.id,
                models.BatFocus.end_time.isnot(None),
                models.BatFocus.start_time >= lo.replace(tzinfo=None),
                models.BatFocus.start_time <= hi.replace(tzinfo=None))
        .all()
    )
    for started, minutes in focus_rows:
        if started and minutes:
            days[local_date(started, tz)]["minutes"] += minutes

    mission_rows = (
        db.query(models.BatMission.completed_at)
        .filter(models.BatMission.owner_id == current_user.id,
                models.BatMission.completed_at.isnot(None),
                models.BatMission.completed_at >= lo.replace(tzinfo=None),
                models.BatMission.completed_at <= hi.replace(tzinfo=None))
        .all()
    )
    for (completed,) in mission_rows:
        if completed:
            days[local_date(completed, tz)]["done"] += 1

    habit_rows = (
        db.query(models.HabitCompletionLog.completed_at)
        .join(models.BatHabit, models.BatHabit.id == models.HabitCompletionLog.habit_id)
        .filter(models.BatHabit.owner_id == current_user.id,
                models.HabitCompletionLog.completed_at >= lo.replace(tzinfo=None),
                models.HabitCompletionLog.completed_at <= hi.replace(tzinfo=None))
        .all()
    )
    for (kept,) in habit_rows:
        if kept:
            days[local_date(kept, tz)]["done"] += 1

    cells = [
        {"date": day.isoformat(), "minutes": v["minutes"], "done": v["done"]}
        for day, v in sorted(days.items())
        if day.year == year and (v["minutes"] or v["done"])
    ]
    return {"year": year, "days": cells}


def _habit_scheduled_day(habit: models.BatHabit, day: date, tz) -> bool:
    """Decide whether a habit is 'due' on a given local day, from its frequency field."""
    if local_date(habit.created_at, tz) > day:
        return False
    # Finished is not unfinished: past its last day it asks for nothing.
    if habit_schedule.is_over_on(habit, day):
        return False
    # Days somebody chose are the days it asks for, wherever it was last kept.
    if habit_schedule.is_explicitly_scheduled(habit):
        return habit_schedule.is_due_on(habit, day)
    anchor = habit.last_completed or habit.created_at
    anchor_date = local_date(anchor, tz)
    if habit.frequency == "daily":
        return True
    if habit.frequency == "weekly":
        return anchor_date.weekday() == day.weekday()
    if habit.frequency == "monthly":
        return anchor_date.day == day.day
    return True


def day_stats(
    db: Session,
    current_user: models.BatAccount,
    day: Optional[date] = None,
) -> dict:
    tz = user_tz(current_user)
    today = local_today(current_user)
    selected = day or today
    # Completions (completed_at, HabitCompletionLog) are instants: bucket them
    # by the user's local day. Due dates are calendar dates stored as UTC
    # midnight, so they are matched on their UTC date.
    day_start, day_end = day_bounds_utc(selected, tz)
    due_start = datetime(selected.year, selected.month, selected.day, tzinfo=timezone.utc)
    due_end = due_start + timedelta(days=1)

    due_missions = db.query(models.BatMission).filter(
        models.BatMission.owner_id == current_user.id,
        models.BatMission.due_date >= due_start,
        models.BatMission.due_date < due_end,
    ).all()

    completed_missions = db.query(models.BatMission).filter(
        models.BatMission.owner_id == current_user.id,
        models.BatMission.status == "completed",
        models.BatMission.completed_at >= day_start,
        models.BatMission.completed_at < day_end,
    ).all()

    on_time = 0
    overdue = 0
    uncompleted = 0
    for m in due_missions:
        due = local_date(m.due_date, timezone.utc)
        completed = m.status == "completed" and m.completed_at is not None
        completed_on_time = completed and local_date(m.completed_at, tz) <= due
        if completed_on_time:
            on_time += 1
        elif completed:
            # Completed but after its due date — not on time.
            if due < today:
                overdue += 1
            else:
                uncompleted += 1
        elif due < today:
            overdue += 1
        else:
            uncompleted += 1

    user_habit_ids = {
        h.id for h in db.query(models.BatHabit.id).filter(
            models.BatHabit.owner_id == current_user.id
        ).all()
    }

    completed_habit_ids = set()
    if user_habit_ids:
        logs = db.query(models.HabitCompletionLog.habit_id).filter(
            models.HabitCompletionLog.habit_id.in_(user_habit_ids),
            models.HabitCompletionLog.completed_at >= day_start,
            models.HabitCompletionLog.completed_at < day_end,
        ).all()
        completed_habit_ids = {lid for (lid,) in logs}

    scheduled_habit_ids = set()
    if user_habit_ids:
        habits = db.query(models.BatHabit).filter(
            models.BatHabit.id.in_(user_habit_ids)
        ).all()
        scheduled_habit_ids = {h.id for h in habits if _habit_scheduled_day(h, selected, tz)}
    total_count = len(due_missions) + len(scheduled_habit_ids)

    # completed_count is a strict subset of total_count: only items that are
    # BOTH due that day AND completed that day. Missions completed on a day
    # they weren't due on are surfaced separately and never inflate the rate.
    due_ids = {m.id for m in due_missions}
    completed_due_missions = [m for m in completed_missions if m.id in due_ids]
    completed_due_habits = len(completed_habit_ids & scheduled_habit_ids)

    completed_count = len(completed_due_missions) + completed_due_habits
    completed_not_due_today = (
        len(completed_missions) - len(completed_due_missions)
    ) + (len(completed_habit_ids) - completed_due_habits)
    completion_rate = round(completed_count / total_count * 100, 2) if total_count else 0.0

    type_distribution = []
    if completed_due_missions:
        type_distribution.append({"type": "mission", "count": len(completed_due_missions)})
    if completed_due_habits:
        type_distribution.append({"type": "habit", "count": completed_due_habits})

    tag_counts = defaultdict(int)
    for m in completed_due_missions:
        tags = [t.strip() for t in (m.tags or "").split(",") if t.strip()]
        if tags:
            for t in tags:
                tag_counts[t] += 1
        else:
            tag_counts["untagged"] += 1
    tag_distribution = [{"tag": t, "count": c} for t, c in tag_counts.items()]
    tag_distribution.sort(key=lambda item: (-item["count"], item["tag"] == "untagged"))
    if tag_distribution and tag_distribution[-1]["tag"] == "untagged":
        untagged = tag_distribution.pop(-1)
        tag_distribution.append(untagged)

    return {
        "date": selected.isoformat(),
        "completed_count": completed_count,
        "total_count": total_count,
        "completion_rate": completion_rate,
        "completed_not_due_today": completed_not_due_today,
        "status_distribution": {"on_time": on_time, "overdue": overdue, "uncompleted": uncompleted},
        "type_distribution": type_distribution,
        "tag_distribution": tag_distribution,
    }
