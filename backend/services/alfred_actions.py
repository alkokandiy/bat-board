"""What Alfred can do in one tap, and how each of them is taken back.

A message that ends in "shall I…?" makes the person do the work: read it,
decide, and type an answer. A button does the thing. That only stays safe if
the thing can be undone, so every change here is written to a journal first,
and the button that did it turns into the button that undoes it.

Three callers share this: a tap in Telegram, Alfred tidying up by himself
(`autopilot`), and Alfred acting in conversation. One path, so an undo works
the same way whichever of them made the change.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

import models
from services import habit_quantity, habit_service, mission_service
from services.timezones import local_today

MISSION_VERBS = ("done", "today", "tomorrow", "week", "drop")
HABIT_VERBS = ("tick", "rest")

# The mission fields an undo knows how to put back.
MISSION_FIELDS = ("due_date", "is_dismissed", "priority", "title", "status")

# "Undo that" is about something just done. Reaching back further would
# reverse a change nobody in the conversation is thinking of.
UNDO_WINDOW = timedelta(hours=24)


def new_batch() -> str:
    return uuid.uuid4().hex


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def moved_to(due: Optional[datetime], day: date) -> datetime:
    """`day`, keeping whatever time of day the due date already carried."""
    at = _aware(due) if due else datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    return at.replace(year=day.year, month=day.month, day=day.day)


def _encode(field: str, value):
    return _aware(value).isoformat() if field == "due_date" and value is not None else value


def _decode(field: str, value):
    return datetime.fromisoformat(value) if field == "due_date" and value else value


def mission_state(mission: models.BatMission) -> Dict:
    return {f: _encode(f, getattr(mission, f)) for f in MISSION_FIELDS}


def _owned_mission(db: Session, user: models.BatAccount, ident: int):
    return (db.query(models.BatMission)
            .filter(models.BatMission.id == ident,
                    models.BatMission.owner_id == user.id).first())


def _owned_habit(db: Session, user: models.BatAccount, ident: int):
    return (db.query(models.BatHabit)
            .filter(models.BatHabit.id == ident,
                    models.BatHabit.owner_id == user.id).first())


def record(db: Session, user: models.BatAccount, *, verb: str, kind: str,
           target_id: int, label: str, before: Dict, after: Dict, origin: str,
           batch: Optional[str] = None,
           keyboard_row: Optional[list] = None) -> models.BatAlfredAction:
    row = models.BatAlfredAction(
        owner_id=user.id, batch=batch or new_batch(), origin=origin, verb=verb,
        target_kind=kind, target_id=target_id, label=label,
        before=json.dumps(before), after=json.dumps(after),
        keyboard_row=json.dumps(keyboard_row) if keyboard_row else None,
        local_date=local_today(user).isoformat())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def record_mission_change(db: Session, user: models.BatAccount,
                          mission: models.BatMission, before: Dict, *,
                          verb: str, origin: str, batch: Optional[str] = None,
                          keyboard_row: Optional[list] = None):
    """Journal whichever fields differ from `before`. None if none do."""
    now = mission_state(mission)
    changed = [f for f in MISSION_FIELDS if now[f] != before[f]]
    if not changed:
        return None
    return record(db, user, verb=verb, kind="mission", target_id=mission.id,
                  label=before["title"],
                  before={f: before[f] for f in changed},
                  after={f: now[f] for f in changed},
                  origin=origin, batch=batch, keyboard_row=keyboard_row)


def move_mission(db: Session, user: models.BatAccount, mission: models.BatMission,
                 day: date, *, origin: str, batch: Optional[str] = None,
                 keyboard_row: Optional[list] = None):
    before = mission_state(mission)
    mission_service.update_mission(db, user, mission.id,
                                   due_date=moved_to(mission.due_date, day))
    return record_mission_change(db, user, mission, before, verb="move",
                                 origin=origin, batch=batch, keyboard_row=keyboard_row)


def can_tick(habit: models.BatHabit) -> bool:
    """Is one tap an honest answer for this habit?

    Not when it counts something and nobody has said what a tap adds: the
    only number available then is the whole goal, and logging ten pages for
    somebody who read five is worse than having no button.
    """
    if not habit_quantity.is_quantified(habit):
        return True
    mode = habit_quantity.entry_mode_of(habit)
    return mode == "all" or (mode == "auto" and bool(habit.step_milli))


def tap_label(habit: models.BatHabit) -> str:
    if habit_quantity.is_quantified(habit):
        amount = habit_quantity.from_milli(habit_quantity.default_tap_milli(habit))
        return f"+{amount:g} {habit.unit or ''}".strip()
    return "✓"


def _amount_on(db: Session, user: models.BatAccount, habit_id: int, iso: str) -> int:
    rows = (db.query(models.BatHabitAmount.amount_milli)
            .filter(models.BatHabitAmount.habit_id == habit_id,
                    models.BatHabitAmount.owner_id == user.id,
                    models.BatHabitAmount.local_date == iso).all())
    return sum(int(r[0] or 0) for r in rows)


def _ticked_on(db: Session, user: models.BatAccount, habit_id: int, iso: str) -> bool:
    record_ = habit_service.history(db, user, habit_id, iso[:7])
    return any(d["date"] == iso and d["state"] == "done" for d in record_["days"])


def perform(db: Session, user: models.BatAccount, verb: str, ident: int, *,
            origin: str = "button", keyboard_row: Optional[list] = None,
            on: Optional[date] = None) -> tuple:
    """Do one thing. Returns (journal row or None, what to say about it).

    No row means nothing changed, and the words say why. `on` is the day a
    habit is logged for: a tap at ten past midnight on last night's message
    means last night.
    """
    today = local_today(user)
    if verb in MISSION_VERBS:
        mission = _owned_mission(db, user, ident)
        if mission is None:
            return None, "That one is gone from your board."
        if mission.status == "completed":
            return None, "Already done."
        if mission.is_dismissed:
            return None, "You already dropped that one."
        if verb in ("today", "tomorrow", "week"):
            day = today + timedelta(days={"today": 0, "tomorrow": 1, "week": 7}[verb])
            row = move_mission(db, user, mission, day, origin=origin,
                               keyboard_row=keyboard_row)
            said = {"today": "On today's list.", "tomorrow": "Moved to tomorrow.",
                    "week": "Moved to next week."}[verb]
            return (row, said) if row else (None, "It is already on that day.")
        before = mission_state(mission)
        if verb == "done":
            mission_service.complete_mission(db, user, mission.id)
        else:
            mission_service.update_mission(db, user, mission.id, is_dismissed=True)
        db.refresh(mission)
        row = record_mission_change(db, user, mission, before, verb=verb,
                                    origin=origin, keyboard_row=keyboard_row)
        return row, "Done." if verb == "done" else "Dropped."

    if verb in HABIT_VERBS:
        habit = _owned_habit(db, user, ident)
        if habit is None:
            return None, "That habit is gone from your board."
        iso = (on or today).isoformat()
        if verb == "rest":
            habit_service.skip_habit(db, user, ident, on=iso)
            after, said = {"rested": iso}, "Resting it today."
        elif habit_quantity.is_quantified(habit):
            if not can_tick(habit):
                return None, "That one needs a number. Tell me how much."
            added = habit_quantity.default_tap_milli(habit)
            habit_service.log_amount(db, user, ident, on=iso)
            after, said = {"added_milli": added, "on": iso}, f"Logged {tap_label(habit)}."
        else:
            if _ticked_on(db, user, ident, iso):
                return None, "Already ticked."
            habit_service.check_in_habit_on(db, user, ident, on=iso)
            after, said = {"ticked": iso}, "Ticked."
        row = record(db, user, verb=verb, kind="habit", target_id=habit.id,
                     label=habit.name, before={}, after=after, origin=origin,
                     keyboard_row=keyboard_row)
        return row, said

    return None, "I do not know that button."


# --- taking it back ---------------------------------------------------------

def _undo_one(db: Session, user: models.BatAccount, row: models.BatAlfredAction) -> bool:
    """Put one change back. False when it has moved on since and is left alone."""
    before, after = json.loads(row.before), json.loads(row.after)

    if row.target_kind == "mission":
        mission = _owned_mission(db, user, row.target_id)
        if mission is None:
            return False
        now = mission_state(mission)
        # Somebody changed it after he did. Their change wins: "undo" must
        # never quietly overwrite something newer than the thing it undoes.
        if any(now[f] != after[f] for f in after):
            return False
        if after.get("status") == "completed":
            # Through the service, because it takes the points back too.
            mission_service.reopen_mission(db, user, mission, before["status"])
        for field, value in before.items():
            if field != "status" or after.get("status") != "completed":
                setattr(mission, field, _decode(field, value))
        db.commit()
        return True

    habit = _owned_habit(db, user, row.target_id)
    if habit is None:
        return False
    if "rested" in after:
        habit_service.unskip_habit(db, user, habit.id, on=after["rested"])
    elif "added_milli" in after:
        left = _amount_on(db, user, habit.id, after["on"]) - after["added_milli"]
        if left < 0:
            return False
        habit_service.log_amount(db, user, habit.id, on=after["on"], mode="set",
                                 amount=habit_quantity.from_milli(left))
    else:
        habit_service.remove_check_in(db, user, habit.id, on=after["ticked"])
    return True


def undo(db: Session, user: models.BatAccount, action_id: int) -> dict:
    """Take back an action and everything done in the same go."""
    first = (db.query(models.BatAlfredAction)
             .filter(models.BatAlfredAction.id == action_id,
                     models.BatAlfredAction.owner_id == user.id).first())
    if first is None:
        return {"undone": [], "left_alone": [], "found": False}
    rows = (db.query(models.BatAlfredAction)
            .filter(models.BatAlfredAction.owner_id == user.id,
                    models.BatAlfredAction.batch == first.batch,
                    models.BatAlfredAction.undone_at.is_(None))
            # Newest first: one mission changed twice has to unwind in order.
            .order_by(models.BatAlfredAction.id.desc()).all())
    undone: List[str] = []
    left: List[str] = []
    for row in rows:
        if _undo_one(db, user, row):
            row.undone_at = datetime.now(timezone.utc)
            db.commit()
            undone.append(row.label)
        else:
            left.append(row.label)
    return {"undone": undone[::-1], "left_alone": left[::-1], "found": True}


def keyboard_row(db: Session, user: models.BatAccount, action_id: int) -> Optional[list]:
    """The buttons that were there before this was tapped, if a tap did it."""
    row = (db.query(models.BatAlfredAction)
           .filter(models.BatAlfredAction.id == action_id,
                   models.BatAlfredAction.owner_id == user.id).first())
    return json.loads(row.keyboard_row) if row and row.keyboard_row else None


def undo_last(db: Session, user: models.BatAccount) -> dict:
    since = (datetime.now(timezone.utc) - UNDO_WINDOW).replace(tzinfo=None)
    row = (db.query(models.BatAlfredAction)
           .filter(models.BatAlfredAction.owner_id == user.id,
                   models.BatAlfredAction.undone_at.is_(None),
                   models.BatAlfredAction.created_at >= since)
           .order_by(models.BatAlfredAction.id.desc()).first())
    if row is None:
        return {"undone": [], "left_alone": [], "found": False}
    return undo(db, user, row.id)


def recent(db: Session, user: models.BatAccount, limit: int = 20,
           origin: Optional[str] = None, on: Optional[date] = None):
    q = db.query(models.BatAlfredAction).filter(models.BatAlfredAction.owner_id == user.id)
    if origin:
        q = q.filter(models.BatAlfredAction.origin == origin)
    if on:
        q = q.filter(models.BatAlfredAction.local_date == on.isoformat())
    return q.order_by(models.BatAlfredAction.id.desc()).limit(limit).all()


# --- words for a change, used by the brief, the settings page and the chat ---

def day_label(day: date, today: date) -> str:
    gap = (day - today).days
    if gap == 0:
        return "today"
    if gap == 1:
        return "tomorrow"
    if 1 < gap < 7:
        return day.strftime("%A")
    return day.strftime("%-d %B")


def describe(row: models.BatAlfredAction, today: date) -> str:
    after = json.loads(row.after)
    if after.get("status") == "completed":
        return f"Marked {row.label} done"
    if after.get("is_dismissed"):
        return f"Dropped {row.label}"
    if after.get("due_date"):
        return f"Moved {row.label} to {day_label(_decode('due_date', after['due_date']).date(), today)}"
    if "rested" in after:
        return f"Rested {row.label}"
    if row.target_kind == "habit":
        return f"Logged {row.label}"
    return f"Changed {row.label}"
