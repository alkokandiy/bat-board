"""The places where a habit's record could quietly say something untrue.

Each of these was a real answer the app gave: a week wiped by un-ticking one
day, pages moved into the wrong book by correcting an old day, a run still
standing a month after it ended. All of them fail without the fix beside them.
"""
from datetime import date, datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from services import habit_schedule, habit_service, library_service

NOW = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)      # a Wednesday
TODAY = NOW.date()
_n = [0]


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz else NOW.replace(tzinfo=None)


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setattr(habit_service, "datetime", _Clock)
    _n[0] += 1
    db = SessionLocal()
    user = models.BatAccount(username=f"habitedge{_n[0]}", hashed_password="x",
                             timezone="UTC", points=0)
    db.add(user)
    db.commit()
    yield db, user
    db.close()


def _habit(db, user, days_old=60, **kw):
    h = habit_service.create_habit(db, user, name=kw.pop("name", "Read"), **kw)
    h.created_at = NOW - timedelta(days=days_old)
    db.commit()
    return h


def _keep(db, user, h, *ago):
    for n in ago:
        habit_service.check_in_habit_on(db, user, h.id, _day(n))
    return h


def _day(ago):
    return (TODAY - timedelta(days=ago)).isoformat()


def _states(db, user, h, month="2026-12"):
    out = habit_service.history(db, user, h.id, month)
    return out, {d["date"]: d for d in out["days"]}


# --- taking a day back -----------------------------------------------------

def test_unticking_one_day_leaves_the_rest_of_the_week(ctx):
    db, user = ctx
    h = _habit(db, user, frequency="weekly", times_per_period=3)
    _keep(db, user, h, 2, 1, 0)
    assert user.points == 30
    habit_service.remove_check_in(db, user, h.id, _day(1))
    assert user.points == 20
    _, days = _states(db, user, h)
    assert [days[_day(n)]["state"] == "done" for n in (2, 1, 0)] == [True, False, True]


def test_an_unpaid_extra_day_costs_nothing_to_take_back(ctx):
    db, user = ctx
    h = _habit(db, user, frequency="weekly")
    _keep(db, user, h, 2, 1)          # once a week: only the first was paid
    habit_service.remove_check_in(db, user, h.id, _day(1))
    assert user.points == 10


def test_clearing_a_day_unmarks_that_day_not_the_latest(ctx):
    db, user = ctx
    h = _habit(db, user, frequency="weekly", times_per_period=3, goal=5, unit="pages")
    for n in (2, 0):
        habit_service.log_amount(db, user, h.id, amount=5, on=_day(n))
    habit_service.log_amount(db, user, h.id, amount=0, on=_day(2), mode="set")
    _, days = _states(db, user, h)
    assert days[_day(2)]["state"] != "done"
    assert days[_day(0)]["state"] == "done"


# --- changing the habit ----------------------------------------------------

def test_adding_pages_under_a_raised_goal_does_not_lose_the_day(ctx):
    db, user = ctx
    h = _habit(db, user, goal=10, unit="pages")
    habit_service.log_amount(db, user, h.id, amount=10, on=_day(1))
    habit_service.update_habit(db, user, h.id, goal=20)
    habit_service.log_amount(db, user, h.id, amount=12, on=_day(1), mode="set")
    _, days = _states(db, user, h)
    assert days[_day(1)]["state"] == "done"
    assert user.points == 10
    # Going down is still a correction, and still takes it back.
    habit_service.log_amount(db, user, h.id, amount=3, on=_day(1), mode="set")
    assert user.points == 0


def test_a_rename_does_not_mend_a_broken_run(ctx):
    db, user = ctx
    h = _habit(db, user, frequency="weekly", times_per_period=2)
    _keep(db, user, h, 29, 28, 22, 21)      # kept two weeks, then missed two
    _keep(db, user, h, 1)                    # one of two this week
    # The form sends the whole schedule every time, changed or not.
    habit_service.update_habit(db, user, h.id, name="Read more", frequency="weekly",
                               weekdays="", times_per_period=2)
    assert habit_service.check_in_habit(db, user, h.id).streak == 1


# --- which book a page belongs to ------------------------------------------

def _two_books(db, user):
    h = _habit(db, user, goal=5, unit="pages")
    a, b = (library_service.create_material(db, user, title=t, unit="pages", total=300)
            for t in ("First", "Second"))
    library_service.link_habit(db, user, a.id, h.id)
    habit_service.log_amount(db, user, h.id, amount=10, on=_day(1))
    library_service.unlink_habit(db, user, a.id)
    library_service.link_habit(db, user, b.id, h.id)
    done = lambda m: library_service.progress(db, user, m)["done_milli"] / 1000
    return h, a, b, done


def test_correcting_an_old_day_stays_with_the_old_book(ctx):
    db, user = ctx
    h, a, b, done = _two_books(db, user)
    for amount in (15, 4):
        habit_service.log_amount(db, user, h.id, amount=amount, on=_day(1), mode="set")
        assert (done(a), done(b)) == (amount, 0)


def test_the_day_two_books_met_keeps_both(ctx):
    db, user = ctx
    h, a, b, done = _two_books(db, user)
    db.commit()
    library_service.unlink_habit(db, user, b.id)
    library_service.link_habit(db, user, a.id, h.id)
    habit_service.log_amount(db, user, h.id, amount=3)
    db.expire_all()
    library_service.unlink_habit(db, user, a.id)
    library_service.link_habit(db, user, b.id, h.id)
    habit_service.log_amount(db, user, h.id, amount=4)
    habit_service.log_amount(db, user, h.id, amount=9, mode="set")
    assert (done(a), done(b)) == (13, 6)
    habit_service.log_amount(db, user, h.id, amount=2, mode="set")
    assert (done(a), done(b)) == (12, 0)


# --- the calendar and its rate ---------------------------------------------

def test_the_rate_never_passes_a_hundred(ctx):
    db, user = ctx
    h = _habit(db, user, days_old=1)
    _keep(db, user, h, 1, 0)
    assert _states(db, user, h)[0]["check_in_rate"] == 100


def test_three_times_a_week_does_not_miss_the_other_four_days(ctx):
    db, user = ctx
    h = _habit(db, user, frequency="weekly", times_per_period=3)
    _keep(db, user, h, 9, 8, 7)              # Mon-Wed last week: kept
    out, days = _states(db, user, h)
    last_week = [days[_day(n)]["state"] for n in range(9, 2, -1)]
    assert last_week == ["done"] * 3 + ["not_due"] * 4
    # The week before, ending Sunday the 6th, was not kept: one miss, not seven.
    assert out["missed_this_month"] == 1
    assert days["2026-12-06"]["state"] == "missed"
    assert out["check_in_rate"] == 50
    # This week is still running.
    assert days[_day(1)]["state"] == "not_due"
    assert days[_day(0)]["state"] == "today"


def test_the_week_a_habit_began_in_is_not_held_against_it(ctx):
    db, user = ctx
    h = _habit(db, user, days_old=5, frequency="weekly", times_per_period=3)
    assert _states(db, user, h)[0]["missed_this_month"] == 0


def test_an_every_n_days_habit_starts_on_their_day(ctx):
    db, user = ctx
    user.timezone = "Asia/Tashkent"
    h = _habit(db, user, frequency="interval", interval_days=2)
    # Two in the morning in Tashkent is still yesterday in UTC.
    h.created_at = datetime(2026, 12, 9, 21, 0, tzinfo=timezone.utc)
    db.commit()
    assert habit_schedule.is_due_on(h, date(2026, 12, 10))
    assert not habit_schedule.is_due_on(h, date(2026, 12, 11))


# --- rests -----------------------------------------------------------------

def test_resting_a_day_already_missed_joins_the_run(ctx):
    db, user = ctx
    h = _habit(db, user)
    _keep(db, user, h, 5, 4, 1, 0)           # two missed in between
    assert h.streak == 2
    for n in (3, 2):
        habit_service.skip_habit(db, user, h.id, on=_day(n))
    assert h.streak == 4
    habit_service.unskip_habit(db, user, h.id, on=_day(3))
    habit_service.unskip_habit(db, user, h.id, on=_day(2))
    assert h.streak == 2


def test_a_rest_does_not_undo_a_week_already_kept(ctx):
    db, user = ctx
    h = _habit(db, user, frequency="weekly", times_per_period=2)
    _keep(db, user, h, 9, 8, 2, 1)
    habit_service.skip_habit(db, user, h.id, on=_day(0))
    habit_service.check_in_habit_on(db, user, h.id, _day(7))   # any replay
    assert h.streak == 2


# --- the run on the screen -------------------------------------------------

def test_a_run_that_ended_is_not_still_in_a_row(ctx):
    db, user = ctx
    h = _habit(db, user)
    _keep(db, user, h, *range(20, 9, -1))
    listed = habit_service.list_habits(db, user)[0]
    assert (listed.streak, listed.best_streak) == (0, 11)
    assert _states(db, user, h)[0]["streak"] == 0


def test_a_run_that_can_still_be_saved_stands(ctx):
    db, user = ctx
    h = _habit(db, user)
    _keep(db, user, h, 4, 3, 2)              # yesterday missed, grace unspent
    assert habit_service.list_habits(db, user)[0].streak == 3


def test_a_finished_habit_keeps_the_run_it_ended_on(ctx):
    db, user = ctx
    h = _habit(db, user)
    _keep(db, user, h, 12, 11, 10)
    end = TODAY - timedelta(days=10)
    habit_service.update_habit(db, user, h.id,
                               target_date=datetime(end.year, end.month, end.day))
    assert habit_service.list_habits(db, user)[0].streak == 3


# --- a new habit, and what is left today -----------------------------------

def test_a_new_habit_is_not_measured_on_days_before_it(ctx):
    db, user = ctx
    h = _habit(db, user, days_old=2)
    _keep(db, user, h, 2, 1)
    listed = habit_service.list_habits(db, user)[0]
    assert (listed.adherence_done, listed.adherence_window) == (2, 3)


def test_only_what_still_asks_is_left_to_keep(ctx):
    db, user = ctx
    _habit(db, user, name="open")
    done = _habit(db, user, name="done")
    _keep(db, user, done, 0)
    week = _habit(db, user, name="week kept", frequency="weekly")
    _keep(db, user, week, 1)
    _habit(db, user, name="mondays", frequency="weekly", weekdays="0")
    rest = _habit(db, user, name="resting")
    habit_service.skip_habit(db, user, rest.id)
    over = _habit(db, user, name="over")
    over.target_date = NOW - timedelta(days=3)
    db.commit()
    assert [h.name for h in habit_service.still_to_keep(db, user)] == ["open"]


def test_a_weekly_count_says_what_today_holds(ctx):
    db, user = ctx
    h = _habit(db, user, frequency="weekly", goal=20, unit="pages")
    habit_service.log_amount(db, user, h.id, amount=5, on=_day(1))
    habit_service.log_amount(db, user, h.id, amount=2)
    listed = habit_service.list_habits(db, user)[0]
    assert (listed.amount_this_period, listed.amount_today) == (7, 2)


def test_the_day_stats_follow_the_days_that_were_chosen(ctx):
    from services import stats_service
    db, user = ctx
    h = _habit(db, user, frequency="weekly", weekdays="0,3")
    asks = lambda d: stats_service._habit_scheduled_day(h, d, timezone.utc)
    monday = date(2026, 12, 14)
    assert [asks(monday + timedelta(days=i)) for i in range(7)] == [
        True, False, False, True, False, False, False]


def test_a_monthly_habit_stays_kept_all_month(ctx):
    db, user = ctx
    h = _habit(db, user, days_old=90, frequency="monthly")
    _keep(db, user, h, 15)                   # the 1st; today is the 16th
    listed = habit_service.list_habits(db, user)[0]
    assert listed.done_this_period == 1
    assert habit_service.still_to_keep(db, user) == []


def test_a_monthly_count_remembers_the_start_of_the_month(ctx):
    db, user = ctx
    h = _habit(db, user, days_old=90, frequency="monthly", goal=100, unit="pages")
    habit_service.log_amount(db, user, h.id, amount=30, on=_day(15))
    assert habit_service.list_habits(db, user)[0].amount_this_period == 30


def test_a_week_across_two_months_is_one_week(ctx):
    db, user = ctx
    h = _habit(db, user, frequency="weekly", times_per_period=2)
    for iso in ("2026-11-30", "2026-12-01"):     # a Monday and its Tuesday
        habit_service.check_in_habit_on(db, user, h.id, iso)
    _, days = _states(db, user, h)
    assert days["2026-12-06"]["state"] == "not_due"
    # And a rest on the November side excuses the whole week.
    other = _habit(db, user, name="Run", frequency="weekly", times_per_period=2)
    habit_service.skip_habit(db, user, other.id, on="2026-11-30")
    _, days = _states(db, user, other)
    assert days["2026-12-06"]["state"] != "missed"
