"""The library: finite things you are working through, and their progress.

A habit answers "did I do it today". This answers "how much of *this* is
left" — a different question, which is why the count does not live on the
habit and why a material is not simply a habit with a target.

Two rules shape everything here.

**Progress is derived, never stored.** It is the opening figure, plus what
an unlinked habit left behind, plus every amount the linked habit has logged
since the link. A stored running total kept beside the rows it is built from
drifts away from them, and a figure that cannot be argued with by its own
history is one nobody believes. The same reasoning as the ledger's balances.

**A material moves only through its habit.** There is no way to type a
number straight into a book. The point of the pairing is that the thing you
do every day and the thing you are getting through are the same act counted
once; a second input would let them disagree, and then neither is true.

This service writes no points and never will. Points are written in exactly
three places — mission, habit, focus — and the habit already pays for the
reading. Paying again for the pages would pay twice for one act, and would
quietly reward picking short books.
"""

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from services import habit_quantity
from services.timezones import local_today

MAX_TITLE = 200
MAX_KIND = 40
MAX_UNIT = 40
MAX_AUTHOR = 200


class LibraryError(ValueError):
    """Something a person could read, raised where they can be told."""


def _clean(text, field: str, limit: int, required: bool = True) -> Optional[str]:
    value = (text or "").strip()
    if not value:
        if required:
            raise LibraryError(f"A {field} is needed")
        return None
    if len(value) > limit:
        raise LibraryError(f"That {field} is too long")
    return value


def _unit_key(unit: Optional[str]) -> str:
    """Units compared the way a person means them: "Pages" is "pages"."""
    return " ".join((unit or "").lower().split())


# --- reading -------------------------------------------------------------

def get_material(db: Session, user: models.BatAccount,
                 material_id) -> Optional[models.BatMaterial]:
    """Scoped by owner, always. The id alone is never enough."""
    if material_id in (None, ""):
        return None
    return (db.query(models.BatMaterial)
            .filter(models.BatMaterial.id == int(material_id),
                    models.BatMaterial.owner_id == user.id).first())


def list_materials(db: Session, user: models.BatAccount,
                   include_archived: bool = False):
    q = (db.query(models.BatMaterial)
         .filter(models.BatMaterial.owner_id == user.id))
    if not include_archived:
        q = q.filter(models.BatMaterial.archived.is_(False))
    return q.order_by(models.BatMaterial.created_at.desc(),
                      models.BatMaterial.id.desc()).all()


def logged_milli(db: Session, user: models.BatAccount,
                 material: models.BatMaterial) -> int:
    """Every amount that says it went toward this material.

    The attribution is on the amount row, written when it was logged. That is
    what makes unlinking lose nothing — the rows keep pointing here — and what
    stops a relink counting the same day twice, which a date cursor cannot:
    it has no way to tell "before the link" from "after it" inside one day.

    Pointing a year-old reading habit at a new book therefore opens it at
    zero, with no cursor needed. Those older rows went somewhere else, or
    nowhere.
    """
    return int(db.query(func.sum(models.BatHabitAmount.amount_milli))
               .filter(models.BatHabitAmount.material_id == material.id,
                       models.BatHabitAmount.owner_id == user.id)
               .scalar() or 0)


def progress(db: Session, user: models.BatAccount,
             material: models.BatMaterial) -> dict:
    """Where this material stands, derived from the days that got it there."""
    done = (int(material.opening_milli or 0)
            + int(material.carried_milli or 0)
            + logged_milli(db, user, material))

    total = material.total_milli
    percent = None
    if total:
        # Capped at a hundred for display while `done` keeps the real figure.
        # Reading five pages against a two-page goal is a good day, but a book
        # that is 110% read is a sentence with no meaning.
        percent = min(100, int(done * 100 / total))

    return {
        "done_milli": done,
        "total_milli": total,
        "remaining_milli": (max(0, total - done) if total else None),
        "percent": percent,
        "finished": bool(total) and done >= total,
    }


def is_finished(db: Session, user: models.BatAccount,
                material: models.BatMaterial) -> bool:
    return progress(db, user, material)["finished"]


# --- writing -------------------------------------------------------------

def create_material(db: Session, user: models.BatAccount, *, title: str,
                    unit: str, kind: str = "book", author=None,
                    total=None, opening=None) -> models.BatMaterial:
    """Add something to work through. Creating it links no habit."""
    title = _clean(title, "title", MAX_TITLE)
    unit = _clean(unit, "unit", MAX_UNIT)
    kind = _clean(kind, "kind", MAX_KIND, required=False) or "book"
    author = _clean(author, "name", MAX_AUTHOR, required=False)

    total_milli = _length(total, "length")
    opening_milli = _length(opening, "starting point") or 0

    if total_milli is not None and opening_milli > total_milli:
        raise LibraryError("You cannot start further in than the thing is long")

    material = models.BatMaterial(
        title=title, kind=kind, author=author, unit=unit,
        total_milli=total_milli, opening_milli=opening_milli,
        owner_id=user.id, created_at=datetime.now(timezone.utc))
    db.add(material)
    db.flush()
    return material


def _length(value, field: str) -> Optional[int]:
    """A count in thousandths, or None. Shared by the total and the opening."""
    if value in (None, ""):
        return None
    milli = habit_quantity.to_milli(value)
    if milli is None:
        raise LibraryError(f"That {field} is not a number")
    if milli < 0:
        raise LibraryError(f"A {field} cannot be negative")
    if milli > habit_quantity.MAX_MILLI:
        raise LibraryError(f"That {field} is too large to chart")
    return milli


_KEEP = object()


def update_material(db: Session, user: models.BatAccount, material_id, *,
                    title=_KEEP, kind=_KEEP, author=_KEEP, unit=_KEEP,
                    total=_KEEP, opening=_KEEP,
                    archived=_KEEP) -> models.BatMaterial:
    """Correct what was recorded. A record you cannot fix is one you stop trusting."""
    material = get_material(db, user, material_id)
    if material is None:
        raise LibraryError("No such thing in the library")

    if title is not _KEEP:
        material.title = _clean(title, "title", MAX_TITLE)
    if kind is not _KEEP:
        material.kind = _clean(kind, "kind", MAX_KIND, required=False) or "book"
    if author is not _KEEP:
        material.author = _clean(author, "name", MAX_AUTHOR, required=False)

    if unit is not _KEEP:
        new_unit = _clean(unit, "unit", MAX_UNIT)
        habit = material.habit
        if habit is not None and _unit_key(habit.unit) != _unit_key(new_unit):
            # Otherwise the pair silently starts counting different things and
            # the progress is pages added to videos.
            raise LibraryError(
                f"'{habit.name}' counts {habit.unit}. Unlink it before "
                f"changing this to {new_unit}.")
        material.unit = new_unit

    if total is not _KEEP:
        material.total_milli = _length(total, "length")
    if opening is not _KEEP:
        material.opening_milli = _length(opening, "starting point") or 0

    total_milli = material.total_milli
    if total_milli is not None and int(material.opening_milli or 0) > total_milli:
        raise LibraryError("You cannot start further in than the thing is long")

    if archived is not _KEEP:
        material.archived = bool(archived)

    db.flush()
    return material


def delete_material(db: Session, user: models.BatAccount, material_id) -> str:
    """Remove it entirely. Refused while a habit is pointed at it.

    Deleting underneath a live habit would leave the habit counting toward
    something that no longer exists — and would throw away the record of
    what it had counted. Unlink first; that settles the progress and is a
    decision the person makes deliberately.
    """
    material = get_material(db, user, material_id)
    if material is None:
        raise LibraryError("No such thing in the library")
    if material.habit is not None:
        raise LibraryError(
            f"'{material.habit.name}' is still pointed at this. "
            "Unlink it first, then delete.")
    title = material.title
    db.delete(material)
    db.flush()
    return title


# --- the link ------------------------------------------------------------

def create_habit_for(db: Session, user: models.BatAccount, material_id,
                     name: str, goal, *, frequency: str = "daily",
                     step=None, entry_mode: str = "auto",
                     cue: str = None, minimum_viable: str = None,
                     weekdays=None, day_of_month=None, interval_days=None,
                     times_per_period=None, target_date=None) -> models.BatMaterial:
    """Make a habit for this material and point it at it, in one go.

    Doing this in two calls from the screen would leave a stray habit behind
    whenever the link failed — and the link is the fiddly half, because the
    unit has to match. Here the unit is not asked for at all: it is the
    material's, so the one refusal a person cannot act on cannot happen.

    The habit is an ordinary habit. It shows up under Habits with everything
    else, is kept and rested and edited there, and pays the same flat
    HABIT_REWARD. Being born in the library is not a kind of habit.
    """
    material = get_material(db, user, material_id)
    if material is None:
        raise LibraryError("No such thing in the library")

    # Checked before the habit exists, so a refusal leaves nothing behind.
    if progress(db, user, material)["finished"]:
        raise LibraryError(
            f"'{material.title}' is finished. Nothing left to work through.")
    if material.habit is not None:
        raise LibraryError(
            f"'{material.title}' already has '{material.habit.name}'. "
            "Unlink that one first.")

    # Imported here, not at the top: habit_service imports this module to
    # settle a dying habit's progress, so the two can only meet inside a
    # function. The cycle is real and deliberate — the habit owns what it
    # logged, the library owns what that adds up to.
    from services import habit_service

    try:
        habit = habit_service.create_habit(
            db, user, name=name, frequency=frequency, cue=cue,
            minimum_viable=minimum_viable, weekdays=weekdays,
            day_of_month=day_of_month, interval_days=interval_days,
            times_per_period=times_per_period, target_date=target_date,
            # The unit is the material's, never the caller's. Asking for it
            # twice is asking the two to disagree.
            goal=goal, step=step, unit=material.unit, entry_mode=entry_mode)
    except ValueError as exc:
        raise LibraryError(str(exc))

    db.flush()
    return link_habit(db, user, material.id, habit.id)


def link_habit(db: Session, user: models.BatAccount, material_id,
               habit_id) -> models.BatMaterial:
    """Point a habit at a material, so its amounts move it.

    Every refusal here is the same shape: a link that would make the progress
    figure mean something other than what it says.
    """
    material = get_material(db, user, material_id)
    if material is None:
        raise LibraryError("No such thing in the library")

    habit = (db.query(models.BatHabit)
             .filter(models.BatHabit.id == int(habit_id),
                     models.BatHabit.owner_id == user.id).first())
    if habit is None:
        raise LibraryError("No such habit")

    if not habit_quantity.is_quantified(habit):
        # A tick says you read today. It does not say how much, so there is
        # nothing for it to move.
        raise LibraryError(
            f"'{habit.name}' is a tick, not an amount. Give it a goal in "
            f"{material.unit} first.")

    if _unit_key(habit.unit) != _unit_key(material.unit):
        raise LibraryError(
            f"'{habit.name}' counts {habit.unit}; this is measured in "
            f"{material.unit}. They have to count the same thing.")

    if progress(db, user, material)["finished"]:
        # Finishing is the end of the work, not the start of more of it.
        raise LibraryError(f"'{material.title}' is finished. Nothing left to work through.")

    if habit.material_id is not None and int(habit.material_id) != int(material.id):
        other = get_material(db, user, habit.material_id)
        raise LibraryError(
            f"'{habit.name}' is already working through "
            f"'{other.title if other else 'something else'}'. Unlink it first.")

    if material.habit is not None and material.habit.id != habit.id:
        raise LibraryError(
            f"'{material.habit.name}' is already pointed at this. One habit to one thing.")

    habit.material_id = material.id
    # Counted from today, not from the habit's whole history.
    habit.material_linked_on = local_today(user).isoformat()
    db.flush()
    return material


def unlink_habit(db: Session, user: models.BatAccount, material_id) -> models.BatMaterial:
    """Stop a habit moving this. Nothing already counted is lost.

    There is no settlement to make: every amount already logged says on its
    own row that it went here, and keeps saying so. Only what the habit logs
    AFTER this stops arriving.
    """
    material = get_material(db, user, material_id)
    if material is None:
        raise LibraryError("No such thing in the library")
    habit = material.habit
    if habit is None:
        return material

    habit.material_id = None
    habit.material_linked_on = None
    db.flush()
    return material


def settle_habit(db: Session, user: models.BatAccount, habit) -> None:
    """Bank what a habit contributed, because it is about to be deleted.

    Deleting a habit takes its amount rows with it, and the attribution lives
    on those rows. Without this, deleting the habit after unlinking would
    quietly erase every page it had counted — which is the one thing the
    unlink-then-delete order exists to prevent.

    Grouped by material: a habit that worked through three books in turn owes
    something to each of them.
    """
    rows = (db.query(models.BatHabitAmount.material_id,
                     func.sum(models.BatHabitAmount.amount_milli))
            .filter(models.BatHabitAmount.habit_id == habit.id,
                    models.BatHabitAmount.owner_id == user.id,
                    models.BatHabitAmount.material_id.isnot(None))
            .group_by(models.BatHabitAmount.material_id).all())
    for material_id, total in rows:
        material = get_material(db, user, material_id)
        if material is not None:
            material.carried_milli = int(material.carried_milli or 0) + int(total or 0)
    if rows:
        db.flush()


def material_of_habit(db: Session, user: models.BatAccount,
                      habit) -> Optional[models.BatMaterial]:
    """What this habit is working through, if anything."""
    if habit is None or habit.material_id is None:
        return None
    return get_material(db, user, habit.material_id)
