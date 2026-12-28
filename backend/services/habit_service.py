"""Habit business logic.

Plain importable functions — no FastAPI request/response objects.
Alfred's tool layer will call these directly later.
"""

from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

import models
from services import habit_quantity, habit_schedule, library_service
from services.common import auto_log_event, calculate_bat_level
from services.timezones import local_date, local_today, user_tz


def list_habits(
    db: Session,
    current_user: models.BatAccount,
) -> List[models.BatHabit]:
    habits = db.query(models.BatHabit).filter(models.BatHabit.owner_id == current_user.id).all()
    return attach_adherence(db, current_user, habits)


def create_habit(
    db: Session,
    current_user: models.BatAccount,
    name: str,
    description: Optional[str] = None,
    frequency: str = "daily",
    cue: Optional[str] = None,
    minimum_viable: Optional[str] = None,
    weekdays=None,
    day_of_month: Optional[int] = None,
    interval_days: Optional[int] = None,
    times_per_period: Optional[int] = None,
    goal=None,
    step=None,
    unit: Optional[str] = None,
    entry_mode: Optional[str] = None,
    target_date: Optional[datetime] = None,
) -> models.BatHabit:
    # Their day, not the server's. Today itself is fine: one day is a run.
    if target_date is not None and target_date.date() < local_today(current_user):
        raise ValueError("That end date has already passed.")
    schedule = habit_schedule.validate(
        frequency, weekdays=weekdays, day_of_month=day_of_month,
        interval_days=interval_days)
    schedule["times_per_period"] = habit_schedule.validate_times(
        frequency, times_per_period, weekdays=schedule.get("weekdays"))
    habit = models.BatHabit(
        name=name,
        description=description,
        frequency=frequency,
        cue=(cue or "").strip() or None,
        minimum_viable=(minimum_viable or "").strip() or None,
        **schedule,
        **habit_quantity.validate(goal=goal, step=step, unit=unit,
                                  entry_mode=entry_mode),
        target_date=target_date,
        streak=0,
        owner_id=current_user.id,
    )
    db.add(habit)
    db.flush()
    db.refresh(habit)

    auto_log_event(db, current_user.id, "habit_created", {
        "habit_id": habit.id,
        "name": habit.name,
        "frequency": habit.frequency,
    })
    db.commit()

    return habit


def _period_index(frequency: str, day: date) -> int:
    """Monotonic period number, so consecutive periods differ by exactly 1.

    Kept for habits with no stated schedule. Anything that needs to know
    which OCCASION a date belongs to should ask habit_schedule.occasion_key,
    which is the same thing for these and the due day itself for a habit
    that says when it happens.
    """
    if frequency == "weekly":
        return (day.toordinal() - 1) // 7  # ordinal 1 is a Monday: buckets are Mon–Sun
    if frequency == "monthly":
        return day.year * 12 + day.month
    return day.toordinal()


def target_of(habit) -> int:
    """How many check-ins make one occasion count as kept."""
    return max(1, int(getattr(habit, "times_per_period", None) or 1))


def _skip_keys(db: Session, current_user: models.BatAccount, habit,
               tz) -> frozenset:
    """The occasions this habit was deliberately rested, as occasion keys.

    A rest the person chose is not a day they failed, so these leave the
    denominator rather than entering it as a miss — and the run steps over
    them instead of breaking on them.
    """
    rows = (
        db.query(models.BatHabitSkip.local_date)
        .filter(models.BatHabitSkip.habit_id == habit.id,
                models.BatHabitSkip.owner_id == current_user.id)
        .all()
    )
    return _keys_from_skip_rows(habit, [r[0] for r in rows])


def _keys_from_skip_rows(habit, iso_days) -> frozenset:
    keys = set()
    for iso in iso_days:
        try:
            keys.add(habit_schedule.occasion_key(habit, date.fromisoformat(iso)))
        except (TypeError, ValueError):
            continue
    return frozenset(keys)


# "Leave this alone", as distinct from "set this to nothing". A goal of
# None genuinely means "this is a tick again", so None cannot also mean
# "not mentioned".
_NOT_SET = object()

ADHERENCE_WINDOW_DAYS = 14

# What one kept occasion is worth. Flat, on purpose.
#
# It used to be 5 + min(recent adherence, 10), which was itself a fix for a
# worse thing — a reward scaled to the consecutive streak, so one missed day
# cost the count AND collapsed the earning rate. Scaling by adherence stopped
# that double punishment, but it kept the premise: that the number of points
# should argue with you about how you are doing.
#
# It should not. The adherence figure already says how it is going, in words,
# on the screen; making the points say it again turned a record into a second
# opinion. Flat is honest and legible — a check-in is a check-in — and it
# removes the last reason for the reward to care about the streak.
#
# 10 is the midpoint of the old 5-15 range and the default mission reward, so
# nobody's level pace moves noticeably in either direction.
HABIT_REWARD = 10

# One missed period inside a run is forgiven. A second is the run genuinely
# ending, and pretending otherwise would make the number mean nothing.
GRACE_PER_RUN = 1
# ...and only for a habit that is actually being kept. A habit done twice
# ever has no run worth protecting, and protecting it would turn the count
# into a participation trophy.
GRACE_MIN_ADHERENCE = 0.5


def recent_adherence(db: Session, current_user: models.BatAccount,
                     habit: models.BatHabit, days: int = ADHERENCE_WINDOW_DAYS) -> dict:
    """How often this habit has actually happened lately.

    Returns {"done", "window", "rate"}. This — not the consecutive streak — is
    the honest headline measure: a run of 20 broken once is not worse than a run
    of 3, and "5 of your last 7" survives a missed Tuesday where a chain does
    not. Counted in the user's own days, so a late-night check-in lands on the
    day they think it did.
    """
    tz = user_tz(current_user)
    today = local_date(datetime.now(timezone.utc), tz)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        db.query(models.HabitCompletionLog.completed_at)
        .filter(models.HabitCompletionLog.habit_id == habit.id,
                models.HabitCompletionLog.completed_at >= since.replace(tzinfo=None))
        .all()
    )
    skipped = _skip_keys(db, current_user, habit, tz)
    counts = _counts_by_occasion(habit, [r[0] for r in rows], tz)
    done, window = _met_and_window(habit, counts, skipped, today, days)
    return {"done": done, "window": window, "rate": round(done / window, 2)}


def _counts_by_occasion(habit, completed_ats, tz) -> dict:
    """How many check-ins landed in each occasion."""
    counts: dict = {}
    for completed_at in completed_ats:
        if not completed_at:
            continue
        key = habit_schedule.occasion_key(habit, local_date(completed_at, tz))
        counts[key] = counts.get(key, 0) + 1
    return counts


def _met_and_window(habit, counts: dict, skipped: frozenset,
                    today: date, days: int) -> tuple:
    """Occasions kept, out of occasions that counted.

    Both sides are in the same unit, which they were not: the denominator
    moved to due days while the numerator stayed on Monday-to-Sunday
    buckets, so a Monday-and-Thursday habit kept perfectly read "2 of your
    last 4". An occasion is kept once its target is reached, so "three times
    a week" is one kept week, not three.
    """
    target = target_of(habit)
    kept = {key for key, n in counts.items() if n >= target}
    met = len(kept)
    window = _window_for(habit, today, days, counts)
    # A rest the person chose was never a chance they had.
    # One they kept anyway was, and it stays kept.
    window = max(1, window - len([k for k in skipped - kept if _within_window(
        habit, k, today, days)]))
    return min(met, window), window


def _within_window(habit, key: int, today: date, days: int) -> bool:
    first = habit_schedule.occasion_key(habit, today - timedelta(days=days - 1))
    return first <= key <= habit_schedule.occasion_key(habit, today)


def _live_streak(habit, today: date, skipped: frozenset, tz) -> int:
    """The run as it stands today, not as it stood at the last check-in.

    The stored number only moves when somebody checks in, so a run that ended
    in October was still "12 in a row" in December, and Alfred was still
    asking for it to be protected. One missed occasion leaves it standing
    while the allowance could still save it.
    """
    if not habit.streak or habit_schedule.is_over_on(habit, today):
        return habit.streak or 0
    last = habit.last_met_period
    if last is None:
        if not habit.last_completed:
            return habit.streak
        last = habit_schedule.occasion_key(habit, local_date(habit.last_completed, tz))
    missed = habit_schedule.occasions_missed_between(
        habit, last, habit_schedule.occasion_key(habit, today), skipped)
    spare = max(0, GRACE_PER_RUN - (habit.grace_used_in_run or 0))
    return habit.streak if missed <= spare else 0


def still_to_keep(db: Session, current_user: models.BatAccount,
                  habits: Optional[List[models.BatHabit]] = None) -> List[models.BatHabit]:
    """The habits that want something today, by one rule.

    The briefing, the status picture and Alfred's own summary each asked only
    "was it ticked today?", so a finished habit, a rest day and a Mondays-only
    habit on a Thursday were all reported as left undone.
    """
    if habits is None:
        habits = list_habits(db, current_user)
    else:
        attach_adherence(db, current_user, habits)
    tz = user_tz(current_user)
    today = local_date(datetime.now(timezone.utc), tz)
    return [h for h in habits
            if h.due_today and not h.resting_today
            and h.done_this_period < h.times_target
            and not (h.last_completed and local_date(h.last_completed, tz) == today)]


def attach_adherence(db: Session, current_user: models.BatAccount,
                     habits: List[models.BatHabit],
                     days: int = ADHERENCE_WINDOW_DAYS) -> List[models.BatHabit]:
    """Hang "done of window" on each habit so the API can report it.

    `recent_adherence` is the honest headline measure, but it only ever
    reached the user through a check-in response — so the board could show the
    consecutive streak and nothing else, which is the one number the evidence
    says not to lead with. One query for the whole list, because somebody with
    forty habits should not pay forty round trips for it.

    These are plain attributes, not columns, so they must be set after the last
    commit: an expire-on-commit wipes the instance dict.
    """
    if not habits:
        return habits

    tz = user_tz(current_user)
    now = datetime.now(timezone.utc)
    today = local_date(now, tz)
    # Two reaches back. The adherence window is a fortnight, but the CURRENT
    # occasion can be a month long: read through the fortnight alone, a habit
    # kept on the 1st came undone on the 16th.
    window_start = now - timedelta(days=days)
    since = now - timedelta(days=max(days, 32))
    ids = [h.id for h in habits]

    done_rows = (
        db.query(models.HabitCompletionLog.habit_id,
                 models.HabitCompletionLog.completed_at)
        .filter(models.HabitCompletionLog.habit_id.in_(ids),
                models.HabitCompletionLog.completed_at >= since.replace(tzinfo=None))
        .all()
    )
    # Not date-filtered: a rest day is a handful of rows per habit, and
    # filtering ISO strings by range in SQL is a worse trade than the read.
    skip_rows = (
        db.query(models.BatHabitSkip.habit_id, models.BatHabitSkip.local_date)
        .filter(models.BatHabitSkip.habit_id.in_(ids),
                models.BatHabitSkip.owner_id == current_user.id)
        .all()
    )
    completions: dict = {i: [] for i in ids}
    for habit_id, completed_at in done_rows:
        completions[habit_id].append(completed_at)
    skips: dict = {i: [] for i in ids}
    for habit_id, iso in skip_rows:
        skips[habit_id].append(iso)

    # Minutes focused on each habit IN THE CURRENT OCCASION. The lifetime
    # total answers "how much have I ever put into this", which is not the
    # question in front of someone deciding whether today is done. It also
    # never went down, so the number grew for ever and meant less each day.
    focus_rows = (
        db.query(models.BatFocus.habit_id,
                 models.BatFocus.start_time,
                 models.BatFocus.duration_minutes)
        .filter(models.BatFocus.habit_id.in_(ids),
                models.BatFocus.owner_id == current_user.id,
                models.BatFocus.end_time.isnot(None),
                models.BatFocus.start_time >= since.replace(tzinfo=None))
        .all()
    )
    focus_by_habit: dict = {i: [] for i in ids}
    for habit_id, start_time, minutes in focus_rows:
        if start_time and minutes:
            focus_by_habit[habit_id].append((start_time, minutes))

    # Amounts for the quantified ones only, in one query rather than per
    # habit: this runs on every list_habits.
    quantified = [h.id for h in habits if habit_quantity.is_quantified(h)]
    amount_rows = (
        db.query(models.BatHabitAmount.habit_id,
                 models.BatHabitAmount.local_date,
                 models.BatHabitAmount.amount_milli)
        .filter(models.BatHabitAmount.habit_id.in_(quantified),
                models.BatHabitAmount.owner_id == current_user.id)
        .all() if quantified else [])
    amounts_by_habit: dict = {i: [] for i in quantified}
    for habit_id, iso, milli in amount_rows:
        amounts_by_habit[habit_id].append((iso, int(milli or 0)))

    today_iso = today.isoformat()
    for habit in habits:
        counts = _counts_by_occasion(habit, completions[habit.id], tz)
        skipped = _keys_from_skip_rows(habit, skips[habit.id])
        recent = _counts_by_occasion(
            habit, [c for c in completions[habit.id]
                    if c.replace(tzinfo=timezone.utc) >= window_start], tz)
        done, window = _met_and_window(habit, recent, skipped, today, days)
        # As loaded, not as an edit: a read must never write the run back.
        set_committed_value(habit, "streak", _live_streak(habit, today, skipped, tz))
        habit.adherence_done = done
        habit.adherence_window = window
        # What the habit is working through, if anything. The screen needs
        # it to know the unit is not its to change — the server refuses,
        # and a form that offers the choice anyway is a form that lies.
        habit.working_through = habit.material.title if habit.material else None
        # Computed here so the API and the screen never re-derive the
        # schedule and disagree with the service about it.
        habit.due_today = habit_schedule.is_due_on(habit, today)
        # Finished, as distinct from merely not due today. Without this the
        # screen reads a habit that has run its course as one that will be
        # back tomorrow, and it never is.
        habit.is_over = habit_schedule.is_over_on(habit, today)
        habit.schedule_label = habit_schedule.describe(habit)
        habit.times_target = target_of(habit)
        habit.done_this_period = counts.get(
            habit_schedule.occasion_key(habit, today), 0)
        habit.resting_today = today_iso in skips[habit.id]
        this_occasion = habit_schedule.occasion_key(habit, today)
        habit.focus_minutes_period = sum(
            minutes for start_time, minutes in focus_by_habit[habit.id]
            if habit_schedule.occasion_key(habit, local_date(start_time, tz)) == this_occasion
        )
        # How far into the goal this occasion is. Computed here for the same
        # reason as everything above it: the screen must never re-derive the
        # schedule and then disagree with the service about which days
        # belong to this week.
        habit.goal = habit_quantity.from_milli(habit.goal_milli)
        habit.step = habit_quantity.from_milli(habit.step_milli)
        habit.entry_mode = habit_quantity.entry_mode_of(habit) if habit.goal else None
        if habit.goal:
            total = 0
            for iso, milli in amounts_by_habit.get(habit.id, []):
                try:
                    if habit_schedule.occasion_key(
                            habit, date.fromisoformat(iso)) == this_occasion:
                        total += milli
                except (TypeError, ValueError):
                    continue
            habit.amount_this_period = habit_quantity.from_milli(total)
            # Correcting a number replaces one DAY. On a weekly goal the box
            # opened on the week's total and saved it all onto today.
            habit.amount_today = habit_quantity.from_milli(sum(
                m for iso, m in amounts_by_habit.get(habit.id, []) if iso == today_iso))
        else:
            habit.amount_this_period = habit.amount_today = None
    return habits



def _window_for(habit, today, days: int, counts: Optional[dict] = None) -> int:
    """How many chances this habit genuinely had over the last `days`.

    Raw day counting punished a habit for the days it was never meant to
    happen: a Monday-and-Thursday habit kept perfectly read as "2 of your
    last 14" instead of two of two. For a habit with no explicit schedule
    this falls back to the old period arithmetic, so nothing that exists
    today changes meaning.
    """
    start = today - timedelta(days=days - 1)

    # Nor did it have any before it existed: a habit made yesterday read
    # "1 of your last 14". A record that reaches back further than the habit
    # was filled in on purpose, and is taken at its word.
    made = habit_schedule._start_date(habit)
    if (made is not None and start < made <= today
            and all(k >= habit_schedule.occasion_key(habit, made) for k in counts or {})):
        start = made

    # A habit stops having chances when it ends. Without this the fallback
    # below counted raw periods and never heard about the end date, so a
    # habit finished a month ago still read "0 of your last 14" — worse for
    # every day it stayed finished, which is the opposite of what finishing
    # something should look like.
    end = habit_schedule.ends_on(habit)
    if end is not None and end < start:
        return 0
    last = min(today, end) if end is not None else today

    if habit_schedule.is_explicitly_scheduled(habit):
        return habit_schedule.opportunities_in(habit, start, last)
    return max(1, _periods_in(habit.frequency, (last - start).days + 1))


def _periods_in(frequency: str, days: int) -> int:
    """How many opportunities a habit of this frequency had in `days` days."""
    if frequency == "weekly":
        return max(1, days // 7)
    if frequency == "monthly":
        return max(1, days // 30)
    return days


def check_in_habit(
    db: Session,
    current_user: models.BatAccount,
    habit_id: int,
) -> Optional[models.BatHabit]:
    """Check in to a habit: streak rollover, points, and log fan-out.

    Idempotent per period (day / ISO week / month by frequency, in the
    user's timezone) — a repeat within the same period logs history
    without re-applying streak/reward.
    The streak continues when the previous check-in was in the immediately
    preceding period. Returns None for unknown/foreign habits.
    """
    habit = db.query(models.BatHabit).filter(
        models.BatHabit.id == habit_id,
        models.BatHabit.owner_id == current_user.id
    ).first()

    if not habit:
        return None

    if habit_quantity.is_quantified(habit):
        # One path writes completions for a quantified habit, and it is not
        # this one. A tap means "add what a tap adds" and the amount decides
        # whether that kept the day.
        return log_amount(db, current_user, habit_id)

    # Occasions are the user's local days/weeks/months, not UTC ones: in
    # Tashkent a 01:00 check-in used to count toward the previous day.
    now = datetime.now(timezone.utc)
    tz = user_tz(current_user)
    today = local_date(now, tz)
    current_period = habit_schedule.occasion_key(habit, today)
    target = target_of(habit)

    # How far along this occasion already is. With a target above one the
    # first two of three check-ins in a week each count and each earn; only
    # the third makes the week kept.
    done_before = (
        db.query(models.HabitCompletionLog.completed_at)
        .filter(models.HabitCompletionLog.habit_id == habit.id,
                models.HabitCompletionLog.completed_at
                >= (now - timedelta(days=40)).replace(tzinfo=None))
        .all()
    )
    already = _counts_by_occasion(
        habit, [r[0] for r in done_before], tz).get(current_period, 0)

    completion = models.HabitCompletionLog(habit_id=habit.id, completed_at=now)
    db.add(completion)

    done_now = already + 1
    is_new_completion = done_now <= target

    if is_new_completion:
        used_grace = False
        if done_now == target:
            # The occasion is kept. Only now does the run move.
            last_met = habit.last_met_period
            if last_met is None and habit.last_completed:
                # Nothing recorded it before this existed, and after a
                # schedule change the key means something new — so the last
                # thing they did stands as their last kept occasion.
                last_met = habit_schedule.occasion_key(
                    habit, local_date(habit.last_completed, tz))

            if last_met is None or last_met >= current_period:
                missed = 0 if last_met is not None else None
            else:
                missed = habit_schedule.occasions_missed_between(
                    habit, last_met, current_period,
                    _skip_keys(db, current_user, habit, tz))

            if missed is None:
                habit.streak = 1           # the first one ever
                habit.grace_used_in_run = 0
            elif missed == 0:
                habit.streak += 1
                # A clean run: the allowance is whole again for the next gap.
                habit.grace_used_in_run = 0
            elif (missed == 1
                  and (habit.grace_used_in_run or 0) < GRACE_PER_RUN
                  and recent_adherence(db, current_user, habit)["rate"] >= GRACE_MIN_ADHERENCE):
                # Exactly one occasion missed, by somebody who is otherwise
                # keeping this. The run survives and the allowance is spent.
                habit.streak += 1
                habit.grace_used_in_run = (habit.grace_used_in_run or 0) + 1
                used_grace = True
            else:
                habit.streak = 1
                habit.grace_used_in_run = 0

            habit.last_met_period = current_period
            # The run can break; the best run never does. A miss should cost
            # the current count, not the achievement behind it.
            if habit.streak > (habit.best_streak or 0):
                habit.best_streak = habit.streak

        habit.last_completed = now

        # The session is autoflush=False, so until now the check-in just
        # made was invisible to every query below it, and the adherence
        # written into the log read one short — as though today had not
        # happened. Flushed HERE and not earlier on purpose: the grace
        # decision above asks whether the habit was being kept BEFORE
        # today, and counting the check-in being made right now as evidence
        # for forgiving the gap it follows would be circular.
        db.flush()

        # A kept occasion is worth the same whatever kind of week it has
        # been. See HABIT_REWARD. The adherence figure is still read, but
        # only to SAY how it is going in the log — never to price it.
        adherence = recent_adherence(db, current_user, habit)
        reward = HABIT_REWARD

        current_user.points += reward
        old_level = current_user.bat_level
        current_user.bat_level = calculate_bat_level(current_user.points)

        auto_log_event(db, current_user.id, "points_modified", {
            "reason": f"Completed habit '{habit.name}' (Streak: {habit.streak})",
            "points_delta": reward,
            "old_points": current_user.points - reward,
            "new_points": current_user.points,
            "old_level": old_level,
            "new_level": current_user.bat_level
        })

        auto_log_event(db, current_user.id, "habit_checkin", {
            "habit_id": habit.id,
            "name": habit.name,
            "streak": habit.streak,
            "grace_used": used_grace,
            "best_streak": habit.best_streak,
            "adherence": f"{adherence['done']} of the last {adherence['window']}",
            "points_awarded": reward
        })
    else:
        auto_log_event(db, current_user.id, "habit_completion_history_logged", {
            "habit_id": habit.id,
            "name": habit.name,
            "note": "Logged completion but streak/reward not re-applied for this period"
        })

    db.commit()
    db.refresh(habit)
    db.refresh(current_user)
    # After the commit: the refresh above would have cleared it.
    return attach_adherence(db, current_user, [habit])[0]


def update_habit(
    db: Session,
    current_user: models.BatAccount,
    habit_id: int,
    name: Optional[str] = None,
    description: Optional[str] = None,
    frequency: Optional[str] = None,
    target_date=_NOT_SET,
    cue: Optional[str] = None,
    minimum_viable: Optional[str] = None,
    weekdays=None,
    day_of_month: Optional[int] = None,
    interval_days: Optional[int] = None,
    times_per_period: Optional[int] = None,
    goal=_NOT_SET,
    step=_NOT_SET,
    unit=_NOT_SET,
    entry_mode=_NOT_SET,
) -> Optional[models.BatHabit]:
    """Update an existing habit. Returns None if not found."""
    habit = db.query(models.BatHabit).filter(
        models.BatHabit.id == habit_id,
        models.BatHabit.owner_id == current_user.id,
    ).first()
    if habit is None:
        return None

    if name is not None:
        habit.name = name
    if description is not None:
        habit.description = description
    if cue is not None:
        # "" clears the cue rather than storing an empty string.
        habit.cue = cue.strip() or None
    if minimum_viable is not None:
        habit.minimum_viable = minimum_viable.strip() or None
    was = (habit.frequency, habit.weekdays, habit.day_of_month,
           habit.interval_days, habit.times_per_period)
    if frequency is not None:
        habit.frequency = frequency
    if any(v is not None for v in (frequency, weekdays, day_of_month,
                                   interval_days, times_per_period)):
        # Validated against the frequency the habit will HAVE, and applied as
        # a set: switching weekly -> daily must not leave weekdays behind.
        fields = habit_schedule.validate(
            frequency or habit.frequency,
            weekdays=weekdays if weekdays is not None else habit.weekdays,
            day_of_month=day_of_month if day_of_month is not None else habit.day_of_month,
            interval_days=interval_days if interval_days is not None else habit.interval_days,
        )
        fields["times_per_period"] = habit_schedule.validate_times(
            frequency or habit.frequency,
            times_per_period if times_per_period is not None else habit.times_per_period,
            weekdays=fields.get("weekdays"),
        )
        for field, value in fields.items():
            setattr(habit, field, value)
        # The occasion key means something different under a new schedule, so
        # a stored one would be comparing days against week numbers. Cleared
        # rather than converted: the next check-in derives it from
        # last_completed, which is the same calendar fact read the new way.
        # Only when it really changed: the form sends the schedule on every
        # save, and clearing it for a rename let the next check-in continue a
        # run that had already broken.
        if was != (habit.frequency, habit.weekdays, habit.day_of_month,
                   habit.interval_days, habit.times_per_period):
            habit.last_met_period = None
    if any(v is not _NOT_SET for v in (goal, step, unit, entry_mode)):
        # A linked habit counts the material's unit, and only a counting
        # habit can move one at all. Both are checked on the way IN to a
        # link; without the same check here, an edit could walk a linked
        # habit out of the shape the link requires — a tick pointed at a
        # book it cannot move, or pages renamed to chapters while the book
        # is still counted in pages. The link is the thing to undo first,
        # because unlinking banks the progress; this cannot.
        if habit.material_id is not None:
            material = db.get(models.BatMaterial, habit.material_id)
            where = f"'{material.title}'" if material else "something in your library"
            if unit is not _NOT_SET and (unit or "") != (habit.unit or ""):
                raise ValueError(
                    f"'{habit.name}' is working through {where}, which is "
                    f"counted in {habit.unit}. Unlink it first to count "
                    f"something else.")
            if goal is not _NOT_SET and not goal:
                raise ValueError(
                    f"'{habit.name}' is working through {where}, and a tick "
                    f"has no amount to move it by. Unlink it first to make "
                    f"it a tick.")
        # Validated and applied as a SET, like the schedule above: a goal
        # cleared must take its step and unit with it, or they would
        # reappear attached to a different number later.
        for field, value in habit_quantity.validate(
                goal=habit_quantity.from_milli(habit.goal_milli) if goal is _NOT_SET else goal,
                step=habit_quantity.from_milli(habit.step_milli) if step is _NOT_SET else step,
                unit=habit.unit if unit is _NOT_SET else unit,
                entry_mode=habit.entry_mode if entry_mode is _NOT_SET else entry_mode,
        ).items():
            setattr(habit, field, value)

    # None CLEARS it. It used to mean "leave alone", so an end date could be
    # set and moved and never taken off again, with nothing said.
    if target_date is not _NOT_SET:
        habit.target_date = target_date

    db.flush()
    db.refresh(habit)
    db.commit()
    return habit


def delete_habit(
    db: Session,
    current_user: models.BatAccount,
    habit_id: int,
) -> Optional[models.BatHabit]:
    """Delete a habit. Returns the deleted habit, or None if not found."""
    habit = db.query(models.BatHabit).filter(
        models.BatHabit.id == habit_id,
        models.BatHabit.owner_id == current_user.id,
    ).first()
    if habit is None:
        return None
    if habit.material_id is not None:
        # Deleting here would take the material's progress with it: the
        # amounts are the habit's rows, and nothing else records which of
        # them belonged to the book. Unlinking settles that figure first,
        # which is why it has to be a separate, deliberate act.
        material = db.get(models.BatMaterial, habit.material_id)
        raise ValueError(
            f"'{habit.name}' is working through "
            f"'{material.title if material else 'something in the library'}'. "
            "Unlink it there first, or the progress goes with it.")
    # Bank what it contributed to anything it has worked through. Its amount
    # rows carry that attribution and are about to go with it.
    library_service.settle_habit(db, current_user, habit)
    name = habit.name
    db.delete(habit)
    db.flush()
    auto_log_event(db, current_user.id, "habit_deleted", {
        "habit_id": habit_id,
        "name": name,
    })
    db.commit()
    return habit


# --- Planned rest ----------------------------------------------------------

def _owned_habit(db: Session, current_user: models.BatAccount, habit_id: int):
    return (
        db.query(models.BatHabit)
        .filter(models.BatHabit.id == habit_id,
                models.BatHabit.owner_id == current_user.id)
        .first()
    )


def _resolve_day(current_user: models.BatAccount, on: Optional[str]) -> date:
    """The local day a rest applies to. Their day, never UTC's."""
    if not on:
        return local_date(datetime.now(timezone.utc), user_tz(current_user))
    try:
        return date.fromisoformat(str(on))
    except ValueError:
        raise ValueError("A date must look like 2026-11-04.")


# --- correcting the record (Phase 42) --------------------------------------
#
# You do the thing and forget to tap it. By the next morning the app is the
# only witness and it says you missed. Until now the only honest answer was
# to leave the record wrong, which quietly teaches that the record is not
# worth keeping straight.
#
# Back-dating cannot be bolted onto `check_in_habit`: that one walks the run
# FORWARD one occasion at a time, and a check-in dropped into the middle of
# a run changes what every later occasion meant. So the two paths differ —
# the live one still steps forward, and anything that edits the past replays
# the run from the record instead.


def _rebuild_run(db: Session, current_user: models.BatAccount, habit, tz) -> None:
    """Recompute the run from the completions themselves.

    The streak is a cache of what the log already says. Incrementing it works
    while time only moves forward; the moment a past day can change, the only
    number worth trusting is the one derived from the record.

    One deliberate difference from the live path: grace is granted here on a
    run of at least two rather than on a recent-adherence reading. Adherence
    means "lately", and there is no honest way to ask it about a Tuesday in
    October — but a run of two before the gap carries the same signal the
    adherence gate was put there for, which is that there is a run worth
    protecting rather than a habit done twice ever.

    `best_streak` is the longest run the record still holds, so it is read
    off this same replay rather than carried forward. Editing a later day
    does not touch an earlier run — those completions are still here and the
    walk below still finds them — but a run the record no longer contains is
    no longer claimed. Tapping a habit by accident and taking it back left
    "best 1" standing over an empty record, which is a boast about a day
    that, by the person's own correction, never happened.

    A MISS still costs nothing: nothing here reads whether a day was missed,
    only which days were kept. Every caller is an edit to the record itself.
    """
    stamps = [r[0] for r in (
        db.query(models.HabitCompletionLog.completed_at)
        .filter(models.HabitCompletionLog.habit_id == habit.id).all()) if r[0]]
    counts = _counts_by_occasion(habit, stamps, tz)
    skipped = _skip_keys(db, current_user, habit, tz)
    target = target_of(habit)
    # Kept is kept, rested or not, exactly as `_met_and_window` has it. One
    # rest belongs to a whole week on a "three times a week" habit, and used
    # to throw away a week that had already been kept.
    met = sorted(k for k, n in counts.items() if n >= target)

    streak = 0
    grace = 0
    best = 0
    last = None
    for key in met:
        if last is None:
            streak, grace = 1, 0
        else:
            missed = habit_schedule.occasions_missed_between(
                habit, last, key, skipped)
            if missed == 0:
                streak, grace = streak + 1, 0
            elif missed == 1 and grace < GRACE_PER_RUN and streak >= 2:
                streak, grace = streak + 1, grace + 1
            else:
                streak, grace = 1, 0
        last = key
        # The high-water mark of the whole walk, not of its end. A run of
        # twenty in October survives an edit made in December because the
        # October completions are still in `met`.
        best = max(best, streak)

    habit.streak = streak
    habit.grace_used_in_run = grace
    habit.last_met_period = last
    habit.last_completed = max(stamps) if stamps else None
    habit.best_streak = best


def _pay(db: Session, current_user: models.BatAccount, habit, delta: int,
         reason: str) -> None:
    """Move points, and leave the same trail a live check-in leaves.

    Points never go below zero. Taking back a check-in that was paid for
    before a reset, or before this code existed, must not put somebody into
    debt for correcting their own record.
    """
    if not delta:
        return
    before = current_user.points
    current_user.points = max(0, before + delta)
    old_level = current_user.bat_level
    current_user.bat_level = calculate_bat_level(current_user.points)
    auto_log_event(db, current_user.id, "points_modified", {
        "reason": reason,
        "points_delta": current_user.points - before,
        "old_points": before,
        "new_points": current_user.points,
        "old_level": old_level,
        "new_level": current_user.bat_level,
    })


def check_in_habit_on(db: Session, current_user: models.BatAccount,
                      habit_id: int, on: Optional[str] = None):
    """Record a check-in on a past day, and replay the run.

    Refuses tomorrow. A habit tracker whose record can run ahead of the
    calendar is not a record of anything — and the one thing a person cannot
    do is a thing they have not done yet.
    """
    habit = _owned_habit(db, current_user, habit_id)
    if habit is None:
        return None

    tz = user_tz(current_user)
    today = local_date(datetime.now(timezone.utc), tz)
    day = _resolve_day(current_user, on)
    if day > today:
        raise ValueError("You cannot check in for a day that has not happened.")
    if habit_quantity.is_quantified(habit):
        return log_amount(db, current_user, habit_id, on=on)
    if day == today:
        # Today still goes through the live path, untouched: it is the one
        # that runs thousands of times a day and it already works.
        return check_in_habit(db, current_user, habit_id)

    key = habit_schedule.occasion_key(habit, day)
    target = target_of(habit)
    stamps = [r[0] for r in (
        db.query(models.HabitCompletionLog.completed_at)
        .filter(models.HabitCompletionLog.habit_id == habit.id).all()) if r[0]]
    already = _counts_by_occasion(habit, stamps, tz).get(key, 0)

    # Midday in their own timezone, so the row lands on the day they meant
    # whichever side of midnight the server is on.
    at = datetime.combine(day, time(12, 0)).replace(tzinfo=tz).astimezone(timezone.utc)
    db.add(models.HabitCompletionLog(
        habit_id=habit.id, completed_at=at.replace(tzinfo=None)))
    db.flush()

    if already < target:
        # Same flat reward as any other check-in. A day you did and forgot to
        # tap is a day you did; paying less for it would price the tapping
        # rather than the habit.
        _pay(db, current_user, habit, HABIT_REWARD,
             f"Checked in to '{habit.name}' for {day.isoformat()}")

    _rebuild_run(db, current_user, habit, tz)
    auto_log_event(db, current_user.id, "habit_checkin", {
        "habit_id": habit.id, "name": habit.name, "date": day.isoformat(),
        "backdated": True, "streak": habit.streak,
        "points_awarded": HABIT_REWARD if already < target else 0,
    })
    db.commit()
    db.refresh(habit)
    db.refresh(current_user)
    return attach_adherence(db, current_user, [habit])[0]


def remove_check_in(db: Session, current_user: models.BatAccount,
                    habit_id: int, on: Optional[str] = None):
    """Take back every check-in on a DAY, and replay the run.

    The day, not the occasion it belongs to: on a "three times a week" habit
    those are different things, and un-ticking Tuesday used to delete Monday
    and Wednesday with it.

    Its partner. A calendar you can tap is a calendar you can mistap, and an
    edit that only goes one way is a trap rather than a correction. Each
    check-in that was paid for is paid back, or the pair of them would be a
    points machine.
    """
    habit = _owned_habit(db, current_user, habit_id)
    if habit is None:
        return None

    tz = user_tz(current_user)
    day = _resolve_day(current_user, on)
    key = habit_schedule.occasion_key(habit, day)

    if habit_quantity.is_quantified(habit):
        # The amounts go too, and then the occasion is settled against
        # what is left rather than emptied. Leaving the amounts would make
        # "I did not do that day" survive only until the next page was
        # logged, when the total still standing would hand the day back;
        # emptying the occasion would throw away the OTHER days of a week
        # that this one day's removal does not touch.
        removed = (db.query(models.BatHabitAmount)
                   .filter(models.BatHabitAmount.habit_id == habit.id,
                           models.BatHabitAmount.owner_id == current_user.id,
                           models.BatHabitAmount.local_date == day.isoformat())
                   .delete(synchronize_session=False))
        db.flush()
        points = _reconcile_occasion(db, current_user, habit, key, day, tz)
        if points:
            _pay(db, current_user, habit, points,
                 f"Removed the amount on '{habit.name}' for {day.isoformat()}")
        _rebuild_run(db, current_user, habit, tz)
        auto_log_event(db, current_user.id, "habit_checkin_removed", {
            "habit_id": habit.id, "name": habit.name, "date": day.isoformat(),
            "removed": removed, "streak": habit.streak,
        })
        db.commit()
        db.refresh(habit)
        db.refresh(current_user)
        return attach_adherence(db, current_user, [habit])[0]

    rows = (db.query(models.HabitCompletionLog)
            .filter(models.HabitCompletionLog.habit_id == habit.id).all())
    doomed = [r for r in rows if r.completed_at
              and local_date(r.completed_at, tz) == day]
    if not doomed:
        return attach_adherence(db, current_user, [habit])[0]

    # Only the first `target` of an occasion were ever paid for.
    held = _counts_by_occasion(habit, [r.completed_at for r in rows], tz).get(key, 0)
    target = target_of(habit)
    paid_for = min(held, target) - min(held - len(doomed), target)
    for row in doomed:
        db.delete(row)
    db.flush()

    _pay(db, current_user, habit, -HABIT_REWARD * paid_for,
         f"Removed a check-in to '{habit.name}' for {day.isoformat()}")
    _rebuild_run(db, current_user, habit, tz)
    auto_log_event(db, current_user.id, "habit_checkin_removed", {
        "habit_id": habit.id, "name": habit.name, "date": day.isoformat(),
        "removed": len(doomed), "streak": habit.streak,
    })
    db.commit()
    db.refresh(habit)
    db.refresh(current_user)
    return attach_adherence(db, current_user, [habit])[0]


# --- quantified habits -------------------------------------------------
#
# The whole of phase 24 rests on one decision: an amount NEVER writes a
# streak, a reward or a level. It writes a row in bat_habit_amounts, and
# then the completions for that occasion are reconciled to whatever the
# total now justifies, through exactly the same completion rows every other
# habit uses. Nothing downstream — adherence, the run, the calendar, Alfred
# — learns that quantities exist.
#
# That is also what makes a correction work. The number of kept occasions
# is derived from the total and nothing else, so typing 50 when you meant 5
# and then fixing it takes the day back as cleanly as it gave it.


def occasion_amounts(db: Session, current_user: models.BatAccount, habit,
                     tz) -> dict:
    """Total logged per occasion key, in milli."""
    rows = (
        db.query(models.BatHabitAmount.local_date,
                 models.BatHabitAmount.amount_milli)
        .filter(models.BatHabitAmount.habit_id == habit.id,
                models.BatHabitAmount.owner_id == current_user.id)
        .all()
    )
    totals: dict = {}
    for iso, milli in rows:
        try:
            key = habit_schedule.occasion_key(habit, date.fromisoformat(iso))
        except (TypeError, ValueError):
            continue
        totals[key] = totals.get(key, 0) + int(milli or 0)
    return totals


def daily_amounts(db: Session, current_user: models.BatAccount, habit) -> dict:
    """Total logged per local day, in milli. The shape a chart wants."""
    rows = (
        db.query(models.BatHabitAmount.local_date,
                 models.BatHabitAmount.amount_milli)
        .filter(models.BatHabitAmount.habit_id == habit.id,
                models.BatHabitAmount.owner_id == current_user.id)
        .all()
    )
    totals: dict = {}
    for iso, milli in rows:
        totals[iso] = totals.get(iso, 0) + int(milli or 0)
    return totals


def _reconcile_occasion(db: Session, current_user: models.BatAccount, habit,
                        key: int, day: date, tz, grew: bool = False) -> int:
    """Make this occasion's completion rows match what its total earns.

    Returns the points moved, which may be negative. Adds rows at midday on
    the user's own clock, the same place a backdated check-in puts them, so
    a row always lands on the day it is about whichever side of midnight
    the server is on.
    """
    goal = habit_quantity.goal_of(habit)
    total = occasion_amounts(db, current_user, habit, tz).get(key, 0)
    deserved = habit_quantity.completions_for(total, goal, target_of(habit))

    rows = (db.query(models.HabitCompletionLog)
            .filter(models.HabitCompletionLog.habit_id == habit.id).all())
    here = sorted(
        (r for r in rows if r.completed_at
         and habit_schedule.occasion_key(
             habit, local_date(r.completed_at, tz)) == key),
        key=lambda r: r.completed_at)

    delta = deserved - len(here)
    if grew:
        # Doing more never takes a day back. The goal is only known as it is
        # NOW, so without this, adding two pages to a day kept under a smaller
        # goal un-kept it.
        delta = max(0, delta)
    if delta == 0:
        return 0

    if delta > 0:
        at = datetime.combine(day, time(12, 0)).replace(tzinfo=tz).astimezone(timezone.utc)
        for _ in range(delta):
            db.add(models.HabitCompletionLog(
                habit_id=habit.id, completed_at=at.replace(tzinfo=None)))
    else:
        # The day being corrected first, then the newest. Newest alone cleared
        # Monday's pages and un-ticked Wednesday.
        here.sort(key=lambda r: (local_date(r.completed_at, tz) != day,
                                 -r.completed_at.timestamp()))
        for row in here[:-delta]:
            db.delete(row)
    db.flush()

    # Flat, and per occasion kept — never per unit. Paying by the size of
    # the number would price the logging rather than the habit, and would
    # pay a person for rounding up. See HABIT_REWARD.
    return delta * HABIT_REWARD


def log_amount(db: Session, current_user: models.BatAccount, habit_id: int,
               amount=None, on: Optional[str] = None, mode: str = "add"):
    """Record an amount against a quantified habit, and settle the occasion.

    `add` is the tap: it appends. `set` replaces everything logged on that
    DAY with one row, which is how a mistyped number is corrected — a
    negative "add" would leave the record claiming someone un-read four
    pages.
    """
    habit = _owned_habit(db, current_user, habit_id)
    if habit is None:
        return None
    if not habit_quantity.is_quantified(habit):
        raise ValueError("That habit is a tick, not an amount. Give it a goal first.")

    tz = user_tz(current_user)
    today = local_date(datetime.now(timezone.utc), tz)
    day = _resolve_day(current_user, on)
    if day > today:
        # Same rule as a check-in: the one thing a person cannot do is a
        # thing they have not done yet.
        raise ValueError("You cannot log an amount for a day that has not happened.")

    milli = (habit_quantity.default_tap_milli(habit) if amount is None
             else habit_quantity.to_milli(amount))
    if milli is None:
        raise ValueError("That amount is not a number.")
    if milli < 0:
        raise ValueError("An amount cannot be negative. To correct a day, set its total.")
    if milli > habit_quantity.MAX_MILLI:
        raise ValueError("That amount is too large to chart.")

    if mode not in ("add", "set"):
        raise ValueError("An amount is either added or set.")

    # Where this one went, decided now and never again. A material's progress
    # is the sum of the rows that say they are its.
    material_id = habit.material_id
    grew = mode == "add"
    if mode == "set":
        # The difference is applied, rather than the day rewritten: rewriting
        # it handed every page to whatever book is linked NOW, so fixing last
        # week's number moved it out of last week's book.
        rows = (db.query(models.BatHabitAmount)
                .filter(models.BatHabitAmount.habit_id == habit.id,
                        models.BatHabitAmount.owner_id == current_user.id,
                        models.BatHabitAmount.local_date == day.isoformat())
                .order_by(models.BatHabitAmount.id.desc()).all())
        change = milli - sum(int(r.amount_milli or 0) for r in rows)
        grew = change >= 0 and milli > 0
        if rows and day != today:
            material_id = rows[0].material_id
        excess = max(0, -change)
        for row in rows:
            cut = min(excess, int(row.amount_milli or 0))
            excess -= cut
            row.amount_milli = int(row.amount_milli or 0) - cut
            if row.amount_milli == 0:
                db.delete(row)
        milli_to_add = max(0, change)
    else:
        milli_to_add = milli

    # Nothing to add is no row, rather than one saying nothing happened,
    # which would read as "logged 0" on every chart.
    if milli_to_add > 0:
        db.add(models.BatHabitAmount(
            habit_id=habit.id, owner_id=current_user.id,
            local_date=day.isoformat(), amount_milli=milli_to_add,
            material_id=material_id))
    db.flush()

    key = habit_schedule.occasion_key(habit, day)
    points = _reconcile_occasion(db, current_user, habit, key, day, tz, grew=grew)
    if points:
        _pay(db, current_user, habit, points,
             (f"Reached the goal on '{habit.name}' for {day.isoformat()}"
              if points > 0 else
              f"Corrected the amount on '{habit.name}' for {day.isoformat()}"))
    _rebuild_run(db, current_user, habit, tz)

    total = occasion_amounts(db, current_user, habit, tz).get(key, 0)
    auto_log_event(db, current_user.id, "habit_amount_logged", {
        "habit_id": habit.id, "name": habit.name, "date": day.isoformat(),
        "amount": habit_quantity.from_milli(milli),
        "occasion_total": habit_quantity.from_milli(total),
        "goal": habit_quantity.from_milli(habit_quantity.goal_of(habit)),
        "unit": habit.unit,
        "streak": habit.streak,
        "points_awarded": points,
    })
    db.commit()
    db.refresh(habit)
    db.refresh(current_user)
    return attach_adherence(db, current_user, [habit])[0]


def _replay_past(db: Session, current_user: models.BatAccount, habit, day: date) -> None:
    """Resting a day that has gone by changes what the run is made of.

    Only when the run has already walked past it. Otherwise the next check-in
    reads the rest itself.
    """
    tz = user_tz(current_user)
    last = habit.last_met_period
    if last is not None and habit_schedule.occasion_key(habit, day) < last:
        db.flush()
        _rebuild_run(db, current_user, habit, tz)


def skip_habit(db: Session, current_user: models.BatAccount, habit_id: int,
               on: Optional[str] = None, note: Optional[str] = None) -> Optional[dict]:
    """Rest this habit for a day, on purpose.

    Resting and failing used to be the same event — the occasion counted
    against adherence and broke the run either way, so the only way to
    protect a run was to not need the rest. Saying so takes the occasion out
    of the denominator and lets the run step over it.

    Idempotent: resting twice is resting once, which matters because the tap
    and the Alfred tool reach the same row.
    """
    habit = _owned_habit(db, current_user, habit_id)
    if habit is None:
        return None
    day = _resolve_day(current_user, on)
    iso = day.isoformat()

    existing = (
        db.query(models.BatHabitSkip)
        .filter(models.BatHabitSkip.habit_id == habit.id,
                models.BatHabitSkip.local_date == iso)
        .first()
    )
    if existing is None:
        db.add(models.BatHabitSkip(
            habit_id=habit.id, owner_id=current_user.id, local_date=iso,
            note=(note or "").strip() or None))
        auto_log_event(db, current_user.id, "habit_rest_day", {
            "habit_id": habit.id, "name": habit.name, "date": iso,
            "note": (note or "").strip() or None,
        })
        _replay_past(db, current_user, habit, day)
        db.commit()
    elif note:
        existing.note = note.strip() or None
        db.commit()

    return {"habit_id": habit.id, "name": habit.name, "date": iso,
            "resting": True}


def unskip_habit(db: Session, current_user: models.BatAccount, habit_id: int,
                 on: Optional[str] = None) -> Optional[dict]:
    """Take back a rest day. The occasion counts again."""
    habit = _owned_habit(db, current_user, habit_id)
    if habit is None:
        return None
    iso = _resolve_day(current_user, on).isoformat()
    removed = (
        db.query(models.BatHabitSkip)
        .filter(models.BatHabitSkip.habit_id == habit.id,
                models.BatHabitSkip.owner_id == current_user.id,
                models.BatHabitSkip.local_date == iso)
        .delete()
    )
    if removed:
        auto_log_event(db, current_user.id, "habit_rest_day_cleared", {
            "habit_id": habit.id, "name": habit.name, "date": iso,
        })
        _replay_past(db, current_user, habit, date.fromisoformat(iso))
    db.commit()
    return {"habit_id": habit.id, "name": habit.name, "date": iso,
            "resting": False, "was_resting": bool(removed)}


def rest_days(db: Session, current_user: models.BatAccount, habit_id: int,
              limit: int = 60) -> Optional[List[dict]]:
    habit = _owned_habit(db, current_user, habit_id)
    if habit is None:
        return None
    rows = (
        db.query(models.BatHabitSkip)
        .filter(models.BatHabitSkip.habit_id == habit.id,
                models.BatHabitSkip.owner_id == current_user.id)
        .order_by(models.BatHabitSkip.local_date.desc())
        .limit(limit)
        .all()
    )
    return [{"date": r.local_date, "note": r.note} for r in rows]


# --- the habit's own record (Phase 25) -------------------------------------

def _month_bounds(month: Optional[str], today: date) -> tuple:
    """First and last day of the requested month, defaulting to today's."""
    if not month:
        first = today.replace(day=1)
    else:
        try:
            year, mon = str(month).split("-")
            first = date(int(year), int(mon), 1)
        except (ValueError, TypeError):
            raise ValueError("A month must look like 2026-11.")
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return first, last


def history(db: Session, current_user: models.BatAccount, habit_id: int,
            month: Optional[str] = None) -> Optional[dict]:
    """One month of this habit's record, day by day. None if not theirs.

    Every figure here already existed and none of it was shown: a habit row
    gave a number and a bar over a record going back to the day it started.

    States are the point. `before` is the day-one honesty fix: a habit added
    on the 21st had nothing to miss on the 1st, and colouring those days as
    failures was both false and the worst possible first impression. They are
    also kept out of the denominator, so a new habit does not open at 0%.

    `rested` is NOT `missed` — a planned rest
    leaves the denominator rather than entering it as a miss, and a calendar
    that drew them the same colour would re-tell the person the exact thing
    the rest day exists to stop saying. `not_due` is likewise not a miss: a
    weekly habit is not failing on the other six days.

    `completed_at` is an instant and is bucketed into the user's local day,
    the same way the check-in itself was recorded. The log has no owner of
    its own — it hangs off the habit — so the habit is resolved against the
    owner FIRST and every row read through that.
    """
    habit = _owned_habit(db, current_user, habit_id)
    if habit is None:
        return None

    tz = user_tz(current_user)
    today = local_date(datetime.now(timezone.utc), tz)
    first, last = _month_bounds(month, today)

    # Ownership is established by the habit above; these rows are reached
    # only through its id, which is why this query needs no owner filter and
    # must never be given the habit_id from anywhere else.
    done_counts: dict = {}
    for (completed_at,) in (db.query(models.HabitCompletionLog.completed_at)
                            .filter(models.HabitCompletionLog.habit_id == habit.id)
                            .all()):
        day = local_date(completed_at if completed_at.tzinfo
                         else completed_at.replace(tzinfo=timezone.utc), tz)
        done_counts[day] = done_counts.get(day, 0) + 1

    rested = {
        date.fromisoformat(r.local_date)
        for r in db.query(models.BatHabitSkip)
        .filter(models.BatHabitSkip.habit_id == habit.id,
                models.BatHabitSkip.owner_id == current_user.id).all()
    }

    # The day the habit came into existence, in the user's own timezone.
    # `created_at.date()` would be the UTC day, which for anyone east of UTC
    # is the day before — and that one day would then be reported as a miss
    # on the habit's own first day.
    started_on = (local_date(habit.created_at if habit.created_at.tzinfo
                             else habit.created_at.replace(tzinfo=timezone.utc), tz)
                  if habit.created_at else None)

    # What was logged per day, for a quantified habit. Empty for every
    # other kind, so the shape of the response never depends on the habit.
    amounts = (daily_amounts(db, current_user, habit)
               if habit_quantity.is_quantified(habit) else {})

    # A promise of so many times a week is kept or missed by the WEEK. Judged
    # day by day, "three times a week" kept perfectly was four misses.
    flexible = habit_schedule.is_flexible(habit)
    target = target_of(habit)
    by_occasion: dict = {}
    for d, n in done_counts.items():
        k = habit_schedule.occasion_key(habit, d)
        by_occasion[k] = by_occasion.get(k, 0) + n
    rested_keys = {habit_schedule.occasion_key(habit, d) for d in rested}
    end = habit_schedule.ends_on(habit)

    days = []
    due_count = done_in_month = rested_in_month = missed = 0
    amount_in_month = 0
    # Kept on a day that ASKED for it. Separate from `done_in_month`, which
    # counts every day it was kept: a weekly habit done on a spare Tuesday is
    # real and worth showing, but counting it against a denominator it was
    # never in produces a check-in rate above 100%.
    done_on_due = 0
    day = first
    while day <= last:
        count = done_counts.get(day, 0)
        is_due = habit_schedule.is_due_on(habit, day)
        # Before the habit existed there was nothing to keep. Without this a
        # habit added on the 21st reports the first twenty days of the month
        # as failures — telling someone they missed something that had not
        # been invented yet, which is both false and discouraging on day one.
        existed = started_on is None or day >= started_on
        key = habit_schedule.occasion_key(habit, day)
        occasion_met = by_occasion.get(key, 0) >= target
        if count:
            state = "done"
            done_in_month += 1
            if is_due and not flexible:
                done_on_due += 1
        elif not existed:
            state = "before"
        elif day in rested:
            state = "rested"
            rested_in_month += 1
        elif not is_due or (flexible and (occasion_met or day < today)):
            state = "not_due"
        elif day == today:
            # Today is its OWN state, not a miss and not the future. The day
            # is still running: calling it a miss at nine in the morning is a
            # verdict on something that has not happened, and a habit made
            # today would open by telling its owner they had already failed
            # it. But filing it with next Thursday was no better — it is the
            # day the person is standing in and by far the likeliest one for
            # them to be tapping, and a calendar that cannot point at today
            # is not much of a calendar.
            #
            # Only reached when the day ASKED for it. A weekly habit on a day
            # it does not want keeps `not_due` above: nothing is in progress,
            # and saying otherwise would invent an obligation the person
            # never set. They can still tap it — see `editable`.
            state = "today"
        elif day > today:
            # A month view of November on the 20th must not colour the rest
            # of the month as failure.
            state = "upcoming"
        else:
            state = "missed"
            missed += 1
        if flexible:
            closes = day == end or habit_schedule.occasion_key(
                habit, day + timedelta(days=1)) != key
            if closes and is_due:
                began = day
                while habit_schedule.occasion_key(habit, began - timedelta(days=1)) == key:
                    began -= timedelta(days=1)
                if occasion_met:
                    due_count += 1
                    done_on_due += 1
                elif (day < today and key not in rested_keys
                      # A week it was made halfway through was never a whole
                      # chance.
                      and (started_on is None or began >= started_on)):
                    due_count += 1
                    missed += 1
                    if state == "not_due":
                        # One red square, on the day the week ran out.
                        state = "missed"
        elif is_due and existed and state != "rested" and (day < today or count):
            # Today counts once it is kept. Leaving it out here and in the
            # numerator below made two days kept out of two read as 200%.
            due_count += 1
        # Whether this square can be tapped, decided HERE rather than read off
        # the state in the browser. Three of the four things it depends on —
        # the user's own today, whether the habit existed yet, and a rest —
        # are only knowable on this side: the browser's local date is the
        # device's, which for a traveller is not the day their habits run on.
        #
        # It is deliberately wider than "done or missed". TODAY is `upcoming`,
        # because a day still running is not yet a failure — and that is
        # exactly the day somebody is most likely to be tapping. A day the
        # habit did not ask for is editable too: keeping it on a spare
        # Tuesday is a real thing that happened. A rest is not, by the same
        # rule as everywhere else — it is a day the habit was told to stop
        # asking about, and undoing one belongs on the rest control.
        entry = {"date": day.isoformat(), "state": state, "count": count,
                 "editable": bool(existed and day <= today
                                  and state != "rested")}
        if amounts:
            milli = amounts.get(day.isoformat(), 0)
            amount_in_month += milli
            # Reported even when it is short of the goal, and the `state`
            # above still says `missed`. That is the point: partial
            # progress is first-class in the RECORD and worth nothing in
            # the score, so the chart can show two pages on a five-page
            # day without the calendar calling it kept.
            entry["amount"] = habit_quantity.from_milli(milli)
        days.append(entry)
        day += timedelta(days=1)

    return {
        "habit_id": habit.id,
        "name": habit.name,
        "month": first.strftime("%Y-%m"),
        "days": days,
        "due_so_far": due_count,
        "done_this_month": done_in_month,
        "rested_this_month": rested_in_month,
        "missed_this_month": missed,
        # Out of the occasions that actually asked for it, rest days excluded.
        # None rather than 0 when nothing was due: a habit with no occasions
        # yet is not a habit at 0%, and showing one would be a lie told by
        # a division.
        "check_in_rate": round(done_on_due / due_count * 100) if due_count else None,
        "total_check_ins": sum(done_counts.values()),
        "streak": _live_streak(habit, today, frozenset(rested_keys), tz),
        "best_streak": habit.best_streak,
        # Null on a plain habit rather than 0: "no pages this month" and
        # "this habit has nothing to count" are different sentences.
        "unit": habit.unit,
        "goal": habit_quantity.from_milli(habit.goal_milli),
        "amount_this_month": (habit_quantity.from_milli(amount_in_month)
                              if amounts else None),
    }
