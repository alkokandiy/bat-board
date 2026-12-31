"""What Alfred does by himself, once a day, before the morning brief.

A late list that only ever gets reported stops being read. Most of what is on
it is small and simply needs another day, and choosing that day is work he can
do. So, for somebody who has said he may, he does it and says so in one line
with an undo beside it.

What he never touches, however small it looks:

- anything marked high or critical. A real deadline that slipped is news, and
  moving its date would hide it.
- anything with a warning counting back from its date, for the same reason:
  somebody who set one cares about that exact day.
- anything he has already moved twice. A third move is not tidying, it is
  helping somebody avoid a decision, so he asks about it instead.
- anything whose move was ever undone. They said no.

He never deletes, completes, or touches money.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from services import alfred_actions

SMALL = ("low", "medium")
MAX_AUTO_MOVES = 2
# How many dated things make a day full, and how far ahead he may look.
DAY_CAPACITY = 3
HORIZON_DAYS = 7
PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def acts_alone(user: models.BatAccount) -> bool:
    return bool(getattr(user, "alfred_acts", None))


def rank(mission: models.BatMission) -> int:
    return PRIORITY_RANK.get(mission.priority or "medium", 2)


def _open(db: Session, user: models.BatAccount) -> List[models.BatMission]:
    return (db.query(models.BatMission)
            .filter(models.BatMission.owner_id == user.id,
                    models.BatMission.status == "pending",
                    models.BatMission.is_dismissed.is_(False)).all())


def auto_moves(db: Session, user: models.BatAccount) -> Dict[int, int]:
    """How many times he has moved each mission on his own."""
    rows = (db.query(models.BatAlfredAction.target_id, func.count())
            .filter(models.BatAlfredAction.owner_id == user.id,
                    models.BatAlfredAction.target_kind == "mission",
                    models.BatAlfredAction.origin == "auto",
                    models.BatAlfredAction.undone_at.is_(None))
            .group_by(models.BatAlfredAction.target_id).all())
    return dict(rows)


def _hands_off(db: Session, user: models.BatAccount) -> set:
    undone = {i for (i,) in db.query(models.BatAlfredAction.target_id)
              .filter(models.BatAlfredAction.owner_id == user.id,
                      models.BatAlfredAction.target_kind == "mission",
                      models.BatAlfredAction.origin == "auto",
                      models.BatAlfredAction.undone_at.isnot(None)).all()}
    warned = {i for (i,) in db.query(models.BatReminder.mission_id)
              .filter(models.BatReminder.owner_id == user.id,
                      models.BatReminder.enabled.is_(True),
                      models.BatReminder.recurrence == "relative",
                      models.BatReminder.mission_id.isnot(None)).all()}
    return undone | warned


def plan_moves(db: Session, user: models.BatAccount,
               today: date) -> List[Tuple[models.BatMission, date]]:
    """Which small late things go where. Reads only."""
    missions = _open(db, user)
    dated = [m for m in missions if m.due_date is not None]
    late = [m for m in dated if m.due_date.date() < today]
    if not late:
        return []
    hands_off, moved = _hands_off(db, user), auto_moves(db, user)

    def movable(m):
        return ((m.priority or "medium") in SMALL and m.id not in hands_off
                and moved.get(m.id, 0) < MAX_AUTO_MOVES)

    days = [today + timedelta(days=i) for i in range(HORIZON_DAYS)]
    load = {d: sum(m.due_date.date() == d for m in dated) for d in days}
    # What stays late still has to be done, and today is when.
    load[today] += sum(not movable(m) for m in late)

    plan = []
    for m in sorted((m for m in late if movable(m)),
                    key=lambda m: (rank(m), m.due_date, m.id)):
        day = next((d for d in days if load[d] < DAY_CAPACITY),
                   min(days, key=lambda d: load[d]))
        load[day] += 1
        plan.append((m, day))
    return plan


def pick_for_today(db: Session, user: models.BatAccount,
                   today: date) -> Optional[models.BatMission]:
    """One undated thing worth doing, when today is otherwise empty."""
    missions = _open(db, user)
    if any(m.due_date is not None and m.due_date.date() <= today for m in missions):
        return None
    hands_off, moved = _hands_off(db, user), auto_moves(db, user)
    waiting = [m for m in missions if m.due_date is None and m.id not in hands_off
               and moved.get(m.id, 0) < MAX_AUTO_MOVES]
    return min(waiting, key=lambda m: (rank(m), m.created_at, m.id), default=None)


def sort_late(db: Session, user: models.BatAccount, today: date, *,
              origin: str) -> List[models.BatAlfredAction]:
    batch = alfred_actions.new_batch()
    rows = [alfred_actions.move_mission(db, user, m, day, origin=origin, batch=batch)
            for m, day in plan_moves(db, user, today)]
    return [r for r in rows if r is not None]


def run(db: Session, user: models.BatAccount, today: date) -> None:
    """The morning's tidying. Safe to run twice: a second pass finds nothing late."""
    if not acts_alone(user):
        return
    sort_late(db, user, today, origin="auto")
    pick = pick_for_today(db, user, today)
    if pick is not None:
        alfred_actions.move_mission(db, user, pick, today, origin="auto")
