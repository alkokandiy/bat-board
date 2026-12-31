"""Phase 42 — a day you did and forgot to tap.

The owner read four pages of the Qur'an yesterday and again today, opened
the app, tapped today, and the calendar said he had missed yesterday. There
was nothing he could do about it: the only witness to yesterday was an app
that was wrong, and no way in to tell it so.

A record you cannot correct quietly teaches that the record is not worth
keeping straight — which is the opposite of what a habit tracker is for.

Two rules hold throughout, and they are what the tests are mostly about:

- The streak is a CACHE of what the completions say. Incrementing it works
  while time only moves forward; the moment a past day can change, the only
  trustworthy number is the one replayed from the record.
- `best_streak` is the longest run the record still holds. A miss never
  costs it and an edit elsewhere never costs it, because those days are
  still in the record — but a run the record no longer contains stops being
  claimed. See AGENTS.md rule 4.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from services import habit_service
from services.timezones import local_date

_n = [4200000]


def _mk_user(tz="UTC"):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"back{_n[0]}", hashed_password="x",
                              timezone=tz, points=0)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _habit(db, uid, **kw):
    kw.setdefault("name", "Four pages")
    h = models.BatHabit(owner_id=uid, frequency="daily", **kw)
    db.add(h)
    db.commit()
    db.refresh(h)
    return h


def _done(db, habit, *days_ago):
    for d in days_ago:
        db.add(models.HabitCompletionLog(
            habit_id=habit.id,
            completed_at=(datetime.now(timezone.utc)
                          - timedelta(days=d)).replace(tzinfo=None)))
    db.commit()


def _today() -> date:
    """THEIR today, never the machine's.

    Every user in this file is in UTC, so their day is the UTC day. This
    machine is not in UTC, so for the hours between local midnight and UTC
    midnight `_today()` is already tomorrow as far as every habit here
    is concerned — the whole file failed, nightly, on precisely the bug it
    was written to prevent. Hard-coding the user's timezone is not a
    shortcut: `_mk_user` fixes it at UTC, and a test that wants another one
    should say so and build its own dates.
    """
    return local_date(datetime.now(timezone.utc), timezone.utc)


def _ago(n):
    return (_today() - timedelta(days=n)).isoformat()


def _kept_days(db, habit, user):
    """Which local days the record says were kept."""
    rows = (db.query(models.HabitCompletionLog.completed_at)
            .filter(models.HabitCompletionLog.habit_id == habit.id).all())
    return sorted({r[0].date().isoformat() for r in rows})


# --- the thing he actually asked for ---------------------------------------


def test_yesterday_can_be_checked_in_today():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        habit_service.check_in_habit(db, user, h.id)          # today
        habit_service.check_in_habit_on(db, user, h.id, _ago(1))

        db.refresh(h)
        assert _ago(1) in _kept_days(db, h, user)
        # Two days running, which is what the record now says.
        assert h.streak == 2
    finally:
        db.close()


def test_a_day_that_has_not_happened_is_refused():
    """A tracker whose record can run ahead of the calendar is not a record."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        with pytest.raises(ValueError):
            habit_service.check_in_habit_on(
                db, user, h.id, (_today() + timedelta(days=1)).isoformat())
        assert not _kept_days(db, h, user)
    finally:
        db.close()


def test_today_still_goes_through_the_live_path():
    """The path that runs thousands of times a day is left alone."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        habit_service.check_in_habit_on(db, user, h.id, _today().isoformat())
        db.refresh(h)
        assert h.streak == 1
        assert h.last_completed is not None
    finally:
        db.close()


# --- the run is replayed, not nudged ---------------------------------------


def test_filling_the_hole_in_a_run_joins_the_two_halves():
    """The reason this cannot be bolted onto the live check-in: a day dropped
    into the middle changes what every later occasion meant."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        _done(db, h, 5, 4, 2, 1, 0)      # a gap three days back
        habit_service._rebuild_run(
            db, user, h, habit_service.user_tz(user))
        db.commit()
        db.refresh(h)
        before = h.streak

        habit_service.check_in_habit_on(db, user, h.id, _ago(3))
        db.refresh(h)
        assert h.streak == 6, "six days running, once the hole is filled"
        assert h.streak > before
    finally:
        db.close()


def test_one_removed_day_is_forgiven_the_way_one_missed_day_is():
    """Grace is not suspended because the gap arrived by an edit. One missed
    occasion inside a run that is otherwise being kept does not end it, and
    that has to mean the same thing however the gap got there."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        _done(db, h, 4, 3, 2, 1, 0)
        habit_service.remove_check_in(db, user, h.id, _ago(2))
        db.refresh(h)
        assert h.streak == 4
        # The allowance is whole again: the day after the gap was clean, and
        # the live path restores it on a clean occasion too.
    finally:
        db.close()


def test_a_removal_that_opens_a_gap_too_wide_to_forgive_breaks_the_run():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        _done(db, h, 5, 4, 3, 2, 1, 0)
        habit_service.remove_check_in(db, user, h.id, _ago(3))
        habit_service.remove_check_in(db, user, h.id, _ago(2))
        db.refresh(h)
        # Two days since the hole; the three before it are a separate run,
        # and the allowance does not stretch to a two-day gap.
        assert h.streak == 2
    finally:
        db.close()


def test_grace_is_not_handed_to_a_habit_with_no_run_behind_it():
    """The live path asks whether it is being kept lately; the replay asks
    whether there is a run worth protecting. A habit done twice ever has
    neither, and forgiving its gap would make the count a participation
    trophy."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        _done(db, h, 9, 0)
        habit_service.check_in_habit_on(db, user, h.id, _ago(2))
        db.refresh(h)
        assert h.streak == 1
    finally:
        db.close()


def test_the_best_run_survives_an_edit_that_shortens_the_current_one():
    """AGENTS.md rule 4: a past achievement is not undone by editing a
    later day. A real best run is backed by the completions that made it,
    so the replay finds it again however the recent end is edited."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        # Ten in a row in the autumn, then a separate recent spell.
        _done(db, h, *range(20, 30))
        _done(db, h, 2, 1, 0)
        habit_service.remove_check_in(db, user, h.id, _ago(1))
        db.refresh(h)
        assert h.best_streak == 10
        assert h.streak == 1
    finally:
        db.close()


def test_a_best_run_with_nothing_behind_it_does_not_stand():
    """Tapping a habit by accident and taking it back must not leave
    "best 1" over an empty record. Nothing was achieved, so there is no
    achievement to protect — this is not the rule above being broken, it
    is the record having nothing in it."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        habit_service.check_in_habit_on(db, user, h.id, _ago(0))
        db.refresh(h)
        assert h.best_streak == 1

        habit_service.remove_check_in(db, user, h.id, _ago(0))
        db.refresh(h)
        assert h.streak == 0
        assert h.best_streak == 0
    finally:
        db.close()


def test_a_long_replayed_run_raises_the_best_one():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid, best_streak=2)
        _done(db, h, 4, 3, 2, 0)
        habit_service.check_in_habit_on(db, user, h.id, _ago(1))
        db.refresh(h)
        assert h.streak == 5
        assert h.best_streak == 5
    finally:
        db.close()


def test_a_rest_day_is_stepped_over_by_the_replay_too():
    """Resting and failing are not the same event, and the replay has to know
    that as surely as the live path does."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        habit_service.skip_habit(db, user, h.id, on=_ago(2))
        _done(db, h, 3, 1, 0)
        habit_service.check_in_habit_on(db, user, h.id, _ago(4))
        db.refresh(h)
        # Four kept occasions; the rest in the middle was never a chance.
        assert h.streak == 4
    finally:
        db.close()


# --- points: paid once, taken back once ------------------------------------


def test_a_backdated_check_in_earns_the_same_flat_reward():
    """A day you did and forgot to tap is a day you did. Paying less for it
    would price the tapping rather than the habit."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        habit_service.check_in_habit_on(db, user, h.id, _ago(1))
        db.refresh(user)
        assert user.points == habit_service.HABIT_REWARD
    finally:
        db.close()


def test_checking_in_and_taking_it_back_is_not_a_points_machine():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        for _ in range(3):
            habit_service.check_in_habit_on(db, user, h.id, _ago(1))
            habit_service.remove_check_in(db, user, h.id, _ago(1))
        db.refresh(user)
        assert user.points == 0
    finally:
        db.close()


def test_a_second_check_in_on_the_same_day_earns_nothing_extra():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)                      # target 1 a day
        habit_service.check_in_habit_on(db, user, h.id, _ago(2))
        habit_service.check_in_habit_on(db, user, h.id, _ago(2))
        db.refresh(user)
        assert user.points == habit_service.HABIT_REWARD
    finally:
        db.close()


def test_removing_a_check_in_nobody_was_paid_for_costs_nothing():
    """Correcting a record written before this code existed, or before a
    points reset, must not put somebody into debt."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        _done(db, h, 1)                          # history with no payment
        habit_service.remove_check_in(db, user, h.id, _ago(1))
        db.refresh(user)
        assert user.points == 0
    finally:
        db.close()


def test_removing_a_day_that_was_never_checked_in_changes_nothing():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid, streak=3, best_streak=3)
        _done(db, h, 2, 1, 0)
        habit_service.remove_check_in(db, user, h.id, _ago(9))
        db.refresh(h)
        assert h.streak == 3
    finally:
        db.close()


# --- it is still somebody's own habit --------------------------------------


def test_another_persons_habit_cannot_be_checked_in():
    mine = _mk_user()
    theirs = _mk_user()
    db = SessionLocal()
    try:
        other = _habit(db, theirs)
        me = db.get(models.BatAccount, mine)
        assert habit_service.check_in_habit_on(db, me, other.id, _ago(1)) is None
        assert habit_service.remove_check_in(db, me, other.id, _ago(1)) is None
    finally:
        db.close()


def test_a_date_that_is_not_a_date_is_refused():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        h = _habit(db, uid)
        with pytest.raises(ValueError):
            habit_service.check_in_habit_on(db, user, h.id, "yesterday")
    finally:
        db.close()


# --- which squares can be tapped -------------------------------------------

class TestWhatTheMonthViewSaysIsEditable:
    """The month view decides this, because the browser cannot: the device's
    local date is not the day the person's habits run on."""

    def _days(self, db, uid, habit, month=None):
        user = db.get(models.BatAccount, uid)
        return {d["date"]: d
                for d in habit_service.history(db, user, habit.id, month)["days"]}

    def _days_with_tomorrow(self, db, uid, habit):
        """Tomorrow's month: this one, except on the last day of it."""
        return self._days(db, uid, habit,
                          f"{_today() + timedelta(days=1):%Y-%m}")

    def test_today_is_its_own_state_and_can_be_tapped(self):
        """The 14th of December. Today was filed with next Thursday under
        `upcoming`, which is true of neither: the day is running, not
        waiting. It is also the likeliest day of the month to be tapped, and
        only `done` and `missed` had been tappable."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            today = self._days(db, uid, h)[_today().isoformat()]
            assert today["state"] == "today"
            assert today["editable"] is True
        finally:
            db.close()

    def test_today_once_kept_reads_as_kept_not_as_in_progress(self):
        """Nothing is in progress about a thing that is done."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            _done(db, h, 0)
            today = self._days(db, uid, h)[_today().isoformat()]
            assert today["state"] == "done"
        finally:
            db.close()

    def test_today_on_a_habit_that_does_not_want_it_is_not_in_progress(self):
        """The edge the whole state turns on. A Mondays-only habit on a
        Thursday is asking nothing of anybody — calling that "in progress"
        invents an obligation the person never set. It stays `not_due`, and
        stays tappable, because keeping it anyway is still real."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            h.frequency = "weekly"
            # Every weekday except today, so this test does not depend on
            # which day of the week it is run.
            h.weekdays = ",".join(str(w) for w in range(7)
                                  if w != _today().weekday())
            h.created_at = datetime.now(timezone.utc) - timedelta(days=40)
            db.commit()
            today = self._days(db, uid, h)[_today().isoformat()]
            assert today["state"] == "not_due"
            assert today["editable"] is True
        finally:
            db.close()

    def test_today_rested_is_a_rest(self):
        """A rest outranks it: the habit was told to stop asking today."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            user = db.get(models.BatAccount, uid)
            habit_service.skip_habit(db, user, h.id, on=_today().isoformat())
            today = self._days(db, uid, h)[_today().isoformat()]
            assert today["state"] == "rested"
        finally:
            db.close()

    def test_tomorrow_is_still_upcoming(self):
        """Splitting today out must not sweep the rest of the month with it."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            days = self._days_with_tomorrow(db, uid, h)
            later = [d for d in days.values()
                     if d["date"] > _today().isoformat()]
            assert later, "the month needs a future day in it"
            assert all(d["state"] == "upcoming" for d in later)
        finally:
            db.close()

    def test_a_day_that_did_not_ask_for_it_can_be_tapped_too(self):
        """Keeping a weekly habit on a spare Tuesday is a real thing that
        happened, and the record already counts it."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            h.frequency = "weekly"
            h.weekdays = "0"          # Mondays only
            h.created_at = datetime.now(timezone.utc) - timedelta(days=40)
            db.commit()
            days = self._days(db, uid, h)
            spare = [d for d in days.values()
                     if d["state"] == "not_due" and d["date"] < _today().isoformat()]
            assert spare, "a weekly habit should leave some days unasked"
            assert all(d["editable"] is True for d in spare)
        finally:
            db.close()

    def test_tomorrow_cannot(self):
        """A record that can run ahead of the calendar is not a record."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            days = self._days_with_tomorrow(db, uid, h)
            later = [d for d in days.values()
                     if d["date"] > _today().isoformat()]
            assert later, "the month needs a future day in it"
            assert all(d["editable"] is False for d in later)
        finally:
            db.close()

    def test_a_day_before_the_habit_existed_cannot(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            h.created_at = datetime.now(timezone.utc) - timedelta(days=2)
            db.commit()
            days = self._days(db, uid, h)
            before = [d for d in days.values() if d["state"] == "before"]
            assert before, "the habit needs to have been made mid-month"
            assert all(d["editable"] is False for d in before)
        finally:
            db.close()

    def test_a_rest_day_cannot(self):
        """A rest is a day the habit was told to stop asking about. Undoing
        one belongs on the rest control, not on a square."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            h = _habit(db, uid)
            h.created_at = datetime.now(timezone.utc) - timedelta(days=40)
            db.commit()
            user = db.get(models.BatAccount, uid)
            habit_service.skip_habit(db, user, h.id, on=_ago(1))
            days = self._days(db, uid, h)
            rested = [d for d in days.values() if d["state"] == "rested"]
            assert rested, "the rest did not take"
            assert all(d["editable"] is False for d in rested)
        finally:
            db.close()
