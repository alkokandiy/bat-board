"""Phase 24 — a habit that counts rather than ticks.

Five pages, 2.5 km, eight glasses. The report this came from is explicit
about the one thing that matters: partial progress is first-class in the
RECORD and worth nothing in the SCORE. Two of five pages is a true fact
about the day and is not a kept day, and the moment those two ideas are
allowed to blur, every streak and every adherence figure in the app starts
reporting work that was never done.

Three rules the tests are mostly about:

- A kept occasion pays HABIT_REWARD. FLAT. Never scaled by the amount —
  pricing points by the size of the number would pay a person for rounding
  up, which is the one thing a record must never reward. Same argument as
  AGENTS.md rule 5, and the same argument that took the streak and the
  adherence multipliers off this reward already.
- `best_streak` is the longest run the record still holds: a correction
  outside it cannot touch it, and one inside it shortens it, because a day
  set to zero is a day that did not happen.
- The number of kept occasions is DERIVED from the total amount, so
  correcting a number downward takes the day back exactly as cleanly as
  logging it gave it.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from services import habit_quantity, habit_service
from services.timezones import local_date

_n = [5300000]


def _mk_user(tz="UTC"):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"qty{_n[0]}", hashed_password="x",
                              timezone=tz, points=0)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _today() -> date:
    """THEIR today. Every user here is in UTC; this machine is not."""
    return local_date(datetime.now(timezone.utc), timezone.utc)


def _ago(n):
    return (_today() - timedelta(days=n)).isoformat()


@pytest.fixture
def ctx():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.query(models.BatAccount).get(uid)
        yield db, user
    finally:
        db.close()


def _habit(db, user, goal=5, step=1, unit="pages", **kw):
    h = habit_service.create_habit(
        db, user, name=kw.pop("name", "Four pages"),
        frequency=kw.pop("frequency", "daily"),
        goal=goal, step=step, unit=unit, **kw)
    return h


def _log(db, user, habit, amount=None, on=None, mode="add"):
    return habit_service.log_amount(db, user, habit.id, amount=amount,
                                    on=on, mode=mode)


class TestPartialProgressIsRealAndWorthNothing:

    def test_two_of_five_pages_is_not_a_kept_day(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        _log(db, user, h, 2)
        assert db.query(models.HabitCompletionLog).filter_by(
            habit_id=h.id).count() == 0
        assert h.streak == 0

    def test_and_pays_nothing(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        before = user.points
        _log(db, user, h, 4)
        assert user.points == before

    def test_but_the_record_keeps_it(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        _log(db, user, h, 2)
        hist = habit_service.history(db, user, h.id)
        day = next(d for d in hist["days"] if d["date"] == _today().isoformat())
        assert day["amount"] == 2
        # And still says, plainly, that the day was not kept.
        assert day["state"] != "done"

    def test_reaching_the_goal_keeps_it(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        _log(db, user, h, 2)
        _log(db, user, h, 3)
        assert db.query(models.HabitCompletionLog).filter_by(
            habit_id=h.id).count() == 1
        assert h.streak == 1


class TestTheRewardIsFlat:

    def test_reaching_the_goal_pays_the_ordinary_habit_reward(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        before = user.points
        _log(db, user, h, 5)
        assert user.points - before == habit_service.HABIT_REWARD

    def test_ten_times_the_goal_pays_exactly_the_same(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        before = user.points
        _log(db, user, h, 50)
        assert user.points - before == habit_service.HABIT_REWARD

    def test_paid_once_however_many_entries_it_took(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        before = user.points
        for _ in range(5):
            _log(db, user, h, 1)
        assert user.points - before == habit_service.HABIT_REWARD

    def test_and_logging_more_after_the_goal_pays_nothing_further(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        _log(db, user, h, 5)
        after_goal = user.points
        _log(db, user, h, 20)
        assert user.points == after_goal


class TestCorrectingANumber:

    def test_setting_a_day_lower_takes_the_day_back(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        before = user.points
        _log(db, user, h, 50)          # fat finger
        assert h.streak == 1
        _log(db, user, h, 5, mode="set")
        assert h.streak == 1           # 5 still reaches the goal
        _log(db, user, h, 2, mode="set")
        assert h.streak == 0
        assert user.points == before   # and the points came back

    def test_a_negative_amount_is_refused(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        with pytest.raises(ValueError):
            _log(db, user, h, -3)

    def test_best_streak_survives_a_correction_outside_it(self, ctx):
        """An older run is not undone by correcting a later day: its own
        days are still in the record, so the replay finds it again."""
        db, user = ctx
        h = _habit(db, user)
        for n in (12, 11, 10, 9):
            _log(db, user, h, 5, on=_ago(n))
        assert h.best_streak == 4
        for n in (2, 1, 0):
            _log(db, user, h, 5, on=_ago(n))
        _log(db, user, h, 0, mode="set", on=_ago(1))
        assert h.streak < 3
        assert h.best_streak == 4

    def test_a_correction_inside_the_best_run_shortens_it(self, ctx):
        """The other half of the same rule. Setting a day to zero says it
        did not happen, so a run that depended on it did not happen either
        — and a best run the record cannot show is a figure arguing with
        the calendar beside it."""
        db, user = ctx
        h = _habit(db, user)
        for n in (2, 1, 0):
            _log(db, user, h, 5, on=_ago(n))
        assert h.best_streak == 3
        _log(db, user, h, 0, mode="set", on=_ago(1))
        assert h.best_streak < 3

    def test_removing_a_check_in_clears_that_days_amounts(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        _log(db, user, h, 5)
        habit_service.remove_check_in(db, user, h.id)
        assert h.streak == 0
        # Without this the next page logged would hand the day straight
        # back, because the total still standing already reached the goal.
        _log(db, user, h, 1)
        assert h.streak == 0


class TestBackdating:

    def test_an_amount_can_be_logged_for_yesterday(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        _log(db, user, h, 5, on=_ago(1))
        assert h.streak == 1
        hist = habit_service.history(db, user, h.id)
        day = next(d for d in hist["days"] if d["date"] == _ago(1))
        assert day["state"] == "done"

    def test_but_never_for_tomorrow(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        tomorrow = (_today() + timedelta(days=1)).isoformat()
        with pytest.raises(ValueError):
            _log(db, user, h, 5, on=tomorrow)


class TestATapOnAQuantifiedHabit:

    def test_adds_one_step(self, ctx):
        db, user = ctx
        h = _habit(db, user, goal=5, step=1)
        habit_service.check_in_habit(db, user, h.id)
        assert h.amount_this_period == 1
        assert h.streak == 0

    def test_complete_all_logs_the_whole_goal(self, ctx):
        db, user = ctx
        h = _habit(db, user, goal=5, step=1, entry_mode="all")
        habit_service.check_in_habit(db, user, h.id)
        assert h.amount_this_period == 5
        assert h.streak == 1

    def test_with_no_step_a_tap_is_the_whole_goal(self, ctx):
        db, user = ctx
        h = _habit(db, user, goal=5, step=None)
        habit_service.check_in_habit(db, user, h.id)
        assert h.streak == 1

    def test_a_plain_habit_is_untouched(self, ctx):
        db, user = ctx
        h = habit_service.create_habit(db, user, name="Plain")
        habit_service.check_in_habit(db, user, h.id)
        assert h.streak == 1
        assert h.amount_this_period is None
        with pytest.raises(ValueError):
            _log(db, user, h, 3)


class TestTheGoalItself:

    def test_a_step_larger_than_the_goal_is_refused(self, ctx):
        db, user = ctx
        with pytest.raises(ValueError):
            habit_service.create_habit(db, user, name="x", goal=5, step=9)

    def test_clearing_the_goal_clears_the_unit_and_step_too(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        habit_service.update_habit(db, user, h.id, goal=0)
        assert h.goal_milli is None and h.step_milli is None
        assert h.unit is None and h.entry_mode is None

    def test_renaming_does_not_disturb_the_goal(self, ctx):
        db, user = ctx
        h = _habit(db, user, goal=5, step=1, unit="pages")
        habit_service.update_habit(db, user, h.id, name="Five pages")
        assert h.goal_milli == 5000 and h.unit == "pages"

    def test_a_fractional_goal_is_exact(self, ctx):
        db, user = ctx
        h = _habit(db, user, goal=2.5, step=0.5, unit="km")
        for _ in range(5):
            _log(db, user, h, 0.5)
        # Five halves is two and a half, not 2.4999999999999996.
        assert h.amount_this_period == 2.5
        assert h.streak == 1

    def test_a_month_of_thirds_sums_exactly(self, ctx):
        db, user = ctx
        h = _habit(db, user, goal=1, step=None, unit="runs")
        for n in range(10):
            _log(db, user, h, 0.1, on=_ago(n))
        hist = habit_service.history(db, user, h.id)
        # Only the days inside this month are counted, so assert on the
        # exactness rather than the span: a float sum would end ...0004.
        assert hist["amount_this_month"] == round(hist["amount_this_month"], 3)


class TestItNeverTouchesWhatItMustNot:

    def test_an_amount_is_not_a_second_finance_style_points_writer(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        before = user.points
        _log(db, user, h, 1)
        _log(db, user, h, 1)
        _log(db, user, h, 1)
        # Three partial logs, no goal reached, no points anywhere.
        assert user.points == before

    def test_a_rest_day_is_still_not_a_miss(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        habit_service.skip_habit(db, user, h.id, on=_ago(1))
        _log(db, user, h, 5, on=_ago(2))
        _log(db, user, h, 5)
        # The run steps over the rest rather than breaking on it.
        assert h.streak == 2

    def test_another_users_habit_is_invisible(self, ctx):
        db, user = ctx
        h = _habit(db, user)
        other = db.query(models.BatAccount).get(_mk_user())
        assert habit_service.log_amount(db, other, h.id, amount=5) is None


class TestTheArithmeticOnItsOwn:

    @pytest.mark.parametrize("total,goal,target,expected", [
        (0, 5000, 1, 0),
        (4999, 5000, 1, 0),
        (5000, 5000, 1, 1),
        (50000, 5000, 1, 1),      # capped at the target
        (7500, 2500, 3, 3),       # 2.5 km, three times a week
        (5000, 2500, 3, 2),
        (100, 0, 1, 0),           # a habit with no goal earns nothing here
    ])
    def test_completions_for(self, total, goal, target, expected):
        assert habit_quantity.completions_for(total, goal, target) == expected

    def test_a_decimal_is_not_quietly_shaved(self):
        # 1.001 * 1000 is 1000.9999999999999 in binary floating point, so
        # truncating instead of rounding loses a thousandth on the way in
        # — invisibly, and in the direction that makes a goal fractionally
        # harder to reach than the person was told.
        assert habit_quantity.to_milli(1.001) == 1001

    def test_a_shaved_decimal_cannot_cost_a_kept_day(self, ctx):
        db, user = ctx
        h = _habit(db, user, goal=1.001, step=None, unit="km")
        _log(db, user, h, 1.001)
        assert h.streak == 1

    def test_milli_round_trips(self):
        for v in (0.5, 2.5, 5, 0.001, 1234.567):
            assert habit_quantity.from_milli(habit_quantity.to_milli(v)) == v
