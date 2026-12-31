"""Work Alfred has been given: asking for it, changing it, stopping it.

He used to look after a list and do nothing on it. This is the other half:
hand him something made of words or research and he does it in the background,
then brings the result. What he makes is a note. He sends nothing, buys
nothing and changes nothing else, so the worst a bad result costs is a note
somebody deletes.

The doing itself is `alfred_worker`. Nothing here talks to a model.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models

ACTIVE = ("queued", "running")
FINISHED = ("done", "question", "declined", "failed")
# Each job is several model calls on somebody's key, so there is a ceiling. The
# free tier is paid for by the operator and gets a taste.
MAX_PER_DAY = 12
FREE_TIER_PER_DAY = 2
MAX_STANDING = 10
TITLE_MAX = 120
BRIEF_MAX = 6000
SHOWN_FOR = timedelta(days=3)

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean(text: Optional[str], limit: int) -> str:
    return (text or "").strip()[:limit].rstrip()


def _mine(db: Session, user: models.BatAccount):
    return db.query(models.BatAlfredJob).filter(models.BatAlfredJob.owner_id == user.id)


def get(db: Session, user: models.BatAccount, job_id: int) -> Optional[models.BatAlfredJob]:
    return _mine(db, user).filter(models.BatAlfredJob.id == job_id).first()


def daily_limit(db: Session, user: models.BatAccount) -> int:
    from services import alfred_agent
    return FREE_TIER_PER_DAY if alfred_agent.user_on_free_tier(db, user) else MAX_PER_DAY


def has_room(db: Session, user: models.BatAccount) -> bool:
    used = _mine(db, user).filter(
        models.BatAlfredJob.created_at > _now() - timedelta(days=1),
        models.BatAlfredJob.status != "skipped").count()
    return used < daily_limit(db, user)


def enqueue(db: Session, user: models.BatAccount, *, title: str, brief: str,
            origin: str, mission_id: Optional[int] = None,
            note_id: Optional[int] = None,
            once_key: Optional[str] = None) -> Optional[models.BatAlfredJob]:
    """Put it in the queue. None when `once_key` says it already was."""
    job = models.BatAlfredJob(
        owner_id=user.id, title=_clean(title, TITLE_MAX), brief=_clean(brief, BRIEF_MAX),
        origin=origin, status="queued", mission_id=mission_id, note_id=note_id,
        once_key=once_key)
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if once_key is None:
            raise
        return None
    return job


def start(db: Session, user: models.BatAccount, *, title: str = "",
          instructions: str = "", mission_id: Optional[int] = None) -> models.BatAlfredJob:
    """Give him something to do. Asking twice for the same thing starts it once."""
    if mission_id is not None:
        mission = (db.query(models.BatMission)
                   .filter(models.BatMission.id == mission_id,
                           models.BatMission.owner_id == user.id).first())
        if mission is None:
            raise ValueError("That mission is not on the board.")
        title = title or mission.title
    title = _clean(title, TITLE_MAX)
    if not title:
        raise ValueError("Say what the work is.")
    same = _mine(db, user).filter(models.BatAlfredJob.status.in_(ACTIVE))
    same = (same.filter(models.BatAlfredJob.mission_id == mission_id) if mission_id is not None
            else same.filter(models.BatAlfredJob.title == title,
                             models.BatAlfredJob.mission_id.is_(None)))
    already = same.first()
    if already is not None:
        return already
    if not has_room(db, user):
        raise ValueError(f"That is {daily_limit(db, user)} pieces of work in a day, "
                         "which is the limit. Try again tomorrow.")
    return enqueue(db, user, title=title, brief=instructions or title, origin="asked",
                   mission_id=mission_id)


def revise(db: Session, user: models.BatAccount, job_id: int,
           changes: str) -> models.BatAlfredJob:
    """Do it again with what they said since. The version they have is kept."""
    old = get(db, user, job_id)
    if old is None:
        raise ValueError("That piece of work was not found.")
    if old.status in ACTIVE:
        raise ValueError("That one is still being done.")
    if not has_room(db, user):
        raise ValueError(f"That is {daily_limit(db, user)} pieces of work in a day, "
                         "which is the limit. Try again tomorrow.")
    said = _clean(changes, 2000)
    # What they just said must survive the size limit, so the older text gives way.
    kept = _clean(old.brief, BRIEF_MAX - len(said) - 40)
    brief = f"{kept}\n\nWhat they said since: {said}" if said else kept
    if old.seen_at is None:
        old.seen_at = _now()
    return enqueue(db, user, title=old.title, brief=brief, origin="asked",
                   mission_id=old.mission_id, note_id=old.note_id)


def stop(db: Session, user: models.BatAccount, job_id: int) -> bool:
    """True if it was still going. The worker checks before it hands anything in."""
    n = (_mine(db, user).filter(models.BatAlfredJob.id == job_id,
                                models.BatAlfredJob.status.in_(ACTIVE))
         .update({"status": "stopped", "finished_at": _now()}, synchronize_session=False))
    db.commit()
    db.expire_all()
    return bool(n)


def seen(db: Session, user: models.BatAccount, job_id: int) -> bool:
    job = get(db, user, job_id)
    if job is None:
        return False
    if job.seen_at is None:
        job.seen_at = _now()
        db.commit()
    return True


def active(db: Session, user: models.BatAccount) -> List[models.BatAlfredJob]:
    return (_mine(db, user).filter(models.BatAlfredJob.status.in_(ACTIVE))
            .order_by(models.BatAlfredJob.id).all())


def finished(db: Session, user: models.BatAccount, *,
             unseen: bool = False) -> List[models.BatAlfredJob]:
    q = _mine(db, user).filter(models.BatAlfredJob.status.in_(FINISHED),
                               models.BatAlfredJob.finished_at > _now() - SHOWN_FOR)
    if unseen:
        q = q.filter(models.BatAlfredJob.seen_at.is_(None))
    return q.order_by(models.BatAlfredJob.finished_at.desc()).all()


def result(db: Session, job: models.BatAlfredJob) -> str:
    """The work itself, or nothing if they have since deleted the note."""
    if job.status != "done" or job.note_id is None:
        return ""
    note = (db.query(models.BatNote)
            .filter(models.BatNote.id == job.note_id,
                    models.BatNote.owner_id == job.owner_id).first())
    return (note.body or "") if note else ""


# --- work that comes round again --------------------------------------------

def parse_weekdays(value: Optional[str]) -> Optional[str]:
    """"Mon,Thu" or "0,3" to "0,3". None means every day."""
    days = set()
    for part in re.split(r"[,\s]+", (value or "").strip().lower()):
        if not part or part in ("daily", "every", "day", "everyday"):
            continue
        if part[:3] in _DAYS:
            days.add(_DAYS.index(part[:3]))
        elif part.isdigit() and int(part) < 7:
            days.add(int(part))
        else:
            raise ValueError(f"'{part}' is not a day of the week.")
    return ",".join(map(str, sorted(days))) if 0 < len(days) < 7 else None


def day_words(standing: models.BatAlfredStanding) -> str:
    if not standing.weekdays:
        return "every day"
    return ", ".join(_DAYS[int(d)].capitalize() for d in standing.weekdays.split(","))


def add_standing(db: Session, user: models.BatAccount, *, title: str, instructions: str,
                 at: str, weekdays: Optional[str] = None) -> models.BatAlfredStanding:
    title, at = _clean(title, TITLE_MAX), (at or "").strip()
    if not title:
        raise ValueError("Say what the work is.")
    if not _HHMM.match(at):
        raise ValueError("The time has to look like 19:00.")
    if len(standing(db, user)) >= MAX_STANDING:
        raise ValueError(f"{MAX_STANDING} regular jobs is the limit. Stop one first.")
    row = models.BatAlfredStanding(
        owner_id=user.id, title=title, brief=_clean(instructions, BRIEF_MAX) or title,
        weekdays=parse_weekdays(weekdays), send_time=at)
    db.add(row)
    db.commit()
    return row


def standing(db: Session, user: models.BatAccount) -> List[models.BatAlfredStanding]:
    return (db.query(models.BatAlfredStanding)
            .filter(models.BatAlfredStanding.owner_id == user.id)
            .order_by(models.BatAlfredStanding.id).all())


def stop_standing(db: Session, user: models.BatAccount, standing_id: int) -> Optional[str]:
    """Its title if it was theirs. What it already produced is kept."""
    row = (db.query(models.BatAlfredStanding)
           .filter(models.BatAlfredStanding.id == standing_id,
                   models.BatAlfredStanding.owner_id == user.id).first())
    if row is None:
        return None
    title = row.title
    db.delete(row)
    db.commit()
    return title
