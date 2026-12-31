"""The board as it stands this minute, put in front of Alfred every turn.

The question a board gets asked most is some form of "what have I got?".
Answering it used to take a tool call he could skip, and then he answered from
an earlier message instead. Now the figures and the titles are simply there,
read fresh, counted by code.

No money in here, ever. A balance would go to an AI provider on every "hello",
and `finance_service` has its own rules about when a figure may leave.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy.orm import Session

import models
from services import (alfred_actions, calendar_service, focus_service, habit_service,
                      mission_service)
from services.timezones import local_today, user_tz

log = structlog.get_logger()

MAX_MISSIONS = 50
MAX_EVENTS = 12
EVENT_DAYS = 7
TITLE_CHARS = 90
MEMORY_CHARS = 2500


def _line(text: str, limit: int = TITLE_CHARS) -> str:
    """One stored string, on one line, so a title cannot pose as a section."""
    flat = " ".join((text or "").split())
    return flat if len(flat) <= limit else flat[:limit - 1] + "…"


def _missions(db: Session, user: models.BatAccount, today) -> list:
    rows = [m for m in mission_service.list_missions(db, user) if m.status == "pending"]
    if not rows:
        return ["Missions: none open."]
    late, due, ahead, undated = [], [], [], []
    for m in rows:
        day = m.due_date.date() if m.due_date else None
        (undated if day is None else late if day < today
         else due if day == today else ahead).append((day, m))
    for group in (late, ahead):
        group.sort(key=lambda pair: pair[0])
    out = [f"Missions: {len(rows)} open, {len(late)} late, {len(due)} due today, "
           f"{len(undated)} without a date."]
    shown = 0
    for name, group in (("late", late), ("today", due), ("later", ahead),
                        ("no date", undated)):
        for day, m in group:
            if shown == MAX_MISSIONS:
                out.append(f"({len(rows) - shown} more: use list_missions.)")
                return out
            when = name if day is None or day == today else \
                f"{name}, {alfred_actions.day_label(day, today)}"
            weight = f", {m.priority}" if m.priority in ("high", "critical") else ""
            out.append(f"- #{m.id} {_line(m.title)} ({when}{weight})")
            shown += 1
    return out


def _habits(db: Session, user: models.BatAccount) -> list:
    left = habit_service.still_to_keep(db, user, habit_service.list_habits(db, user))
    if not left:
        return ["Habits: nothing left for today."]
    return ["Habits left today: " + "; ".join(f"#{h.id} {_line(h.name)}" for h in left) + "."]


def _events(db: Session, user: models.BatAccount) -> list:
    tz, now = user_tz(user), datetime.now(timezone.utc)

    def aware(dt):
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

    coming = sorted((e for e in calendar_service.list_all_events(db, user)
                     if aware(e.end_time or e.start_time) >= now
                     and aware(e.start_time) <= now + timedelta(days=EVENT_DAYS)),
                    key=lambda e: aware(e.start_time))
    if not coming:
        return ["Calendar: nothing in the next 7 days."]
    out = ["Calendar, next 7 days:"]
    for e in coming[:MAX_EVENTS]:
        at = aware(e.start_time).astimezone(tz)
        out.append(f"- #{e.id} {_line(e.title)}, {at:%a %-d %b %H:%M}")
    if len(coming) > MAX_EVENTS:
        out.append(f"({len(coming) - MAX_EVENTS} more: use list_upcoming_events.)")
    return out


def _focus(db: Session, user: models.BatAccount) -> list:
    running = focus_service.active_focus_session(db, user)
    if running is None:
        return []
    return ["A focus session is running now (get_active_focus_session has the time left)."]


def _work(db: Session, user: models.BatAccount) -> list:
    from services import alfred_jobs

    out = [f"- {_line(j.title, 80)}: being done now (job {j.id})"
           for j in alfred_jobs.active(db, user)]
    # Said here because "make it shorter" an hour later has to land somewhere.
    out += [f"- {_line(j.title, 80)}: {j.status} (job {j.id})"
            for j in alfred_jobs.finished(db, user)[:5]]
    return ["Work you were given:"] + out if out else []


def _memory(db: Session, user: models.BatAccount) -> list:
    from services.alfred_tools import _memory_notes

    out, used, notes = [], 0, _memory_notes(db, user)
    for n in notes:
        line = f"- {_line(n.title, 60)}: {_line(n.body or '', 400)}"
        if used + len(line) > MEMORY_CHARS:
            out.append(f"({len(notes) - len(out)} more topics: use alfred_recall.)")
            break
        out.append(line)
        used += len(line)
    return ["", "WHAT YOU REMEMBER ABOUT THEM:"] + out if out else []


def build(db: Session, user: models.BatAccount) -> str:
    """Never raises: a part that will not load is left out and said to be."""
    today = local_today(user)
    lines = ["THE BOARD, read just now. Your changes in this reply are not in it. "
             "Ids are for your tools: never say them."]
    parts = (("missions", lambda: _missions(db, user, today)),
             ("habits", lambda: _habits(db, user)),
             ("calendar", lambda: _events(db, user)),
             ("focus", lambda: _focus(db, user)),
             ("work", lambda: _work(db, user)),
             ("memory", lambda: _memory(db, user)))
    for name, part in parts:
        try:
            lines += part()
        except Exception as exc:  # noqa: BLE001 - a hint must never cost the reply
            db.rollback()
            log.warning("alfred_snapshot_part_failed", part=name,
                        error_type=type(exc).__name__, error=str(exc)[:200])
            lines.append(f"({name} could not be read: use the tools.)")
    return "\n".join(lines)
