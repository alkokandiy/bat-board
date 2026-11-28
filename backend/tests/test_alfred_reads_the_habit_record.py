"""Phase 38b — Alfred reasons from the record, not from the streak.

`habit_service.history` has existed since phase 25 and no tool reached it, so
asked how a habit was going he had one number: the current streak. A streak
says only what is unbroken right now. It cannot tell you that someone kept a
habit eleven times in three weeks, and it reads a deliberate rest and a
collapse identically — which is the exact thing rule 4 is about.

The state machine is the substance, and the danger in handing it to a model is
flattening. Four of the six states are NOT failures:

- `rested` — a rest the person chose. Calling it a miss re-tells them the
  thing a rest day exists to stop saying.
- `not_due` — a weekly habit is not failing on the other six days.
- `before` — it cannot have been missed before it existed.
- `upcoming` — includes today, which is still running. A verdict at nine in
  the morning is a verdict on something that has not happened.

So these tests do not check that the tool returns data. They check that the
tool cannot quietly turn any of those four into a miss, and that it hands back
exactly what the service computed — because the web API reads the same
function, and the two must never tell the person different things.
"""

from datetime import date, datetime, timedelta, timezone

import models
from database import SessionLocal
from services import alfred_tools, habit_service

_n = [4100000]

MONTH = "2026-02"          # settled: entirely in the past, so no `upcoming`


def _mk_user(tz="UTC"):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"ahr{_n[0]}", hashed_password="x",
                              timezone=tz)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _mondays(year, month):
    d, out = date(year, month, 1), []
    while d.month == month:
        if d.weekday() == 0:
            out.append(d)
        d += timedelta(days=1)
    return out


def _fixture(db, uid):
    """A February with every settled state in it, by construction.

    Weekly on Mondays, born on the second Monday, one Monday kept, one
    rested, the rest missed. That yields `before`, `not_due`, `done`,
    `rested` and `missed` in one month without depending on today.
    """
    mondays = _mondays(2026, 2)
    born = mondays[1]
    h = models.BatHabit(
        owner_id=uid, name="Press-ups", frequency="weekly", weekdays="0",
        created_at=datetime(born.year, born.month, born.day, tzinfo=timezone.utc))
    db.add(h)
    db.commit()
    db.refresh(h)

    kept, rested = mondays[2], mondays[3]
    db.add(models.HabitCompletionLog(
        habit_id=h.id,
        completed_at=datetime(kept.year, kept.month, kept.day, 9, tzinfo=timezone.utc)))
    db.add(models.BatHabitSkip(habit_id=h.id, owner_id=uid,
                               local_date=rested.isoformat(), note="rest day"))
    db.commit()
    return h, {"born": born, "kept": kept, "rested": rested}


def _tool(db, uid, name, **args):
    user = db.get(models.BatAccount, uid)
    return alfred_tools.execute_tool(db, user, name, args)


# --- the one that matters --------------------------------------------------

NOT_FAILURES = {"rested", "not_due", "before", "upcoming"}


def test_no_non_miss_state_is_ever_counted_as_a_miss():
    uid = _mk_user()
    db = SessionLocal()
    try:
        h, days = _fixture(db, uid)
        out = _tool(db, uid, "get_habit_history", habit_id=h.id, month=MONTH)

        by_state = {}
        for d in out["days"]:
            by_state.setdefault(d["state"], []).append(d["date"])

        # The test is only worth anything if the month really contains them.
        for state in ("before", "not_due", "rested", "done", "missed"):
            assert state in by_state, f"fixture produced no {state} day"

        assert out["missed_this_month"] == len(by_state["missed"]), (
            "missed_this_month must count only days whose state is 'missed'")
        # Worked out independently from the fixture's own facts, rather than
        # from the states the code under test produced: the Mondays that had
        # arrived, after the habit existed, neither kept nor rested.
        today = date.today()
        expected_misses = {
            m.isoformat() for m in _mondays(2026, 2)
            if m >= days["born"] and m < today
            and m != days["kept"] and m != days["rested"]
        }
        assert set(by_state["missed"]) == expected_misses

        # A rest leaves the denominator rather than entering it as a miss —
        # so it is in neither the misses nor the count of occasions that
        # asked. Getting this wrong would dock the person twice for resting.
        assert days["rested"].isoformat() not in by_state["missed"]
        assert out["due_so_far"] == len(expected_misses) + 1   # + the kept one

        # And the specific days, named, so a future reshaping cannot pass
        # this by relabelling the states themselves.
        assert days["rested"].isoformat() in by_state["rested"]
        assert days["kept"].isoformat() in by_state["done"]
        assert all(d < days["born"].isoformat() for d in by_state["before"])
    finally:
        db.close()


def test_the_tool_hands_back_what_the_service_computed():
    """No reshaping: the web API reads the same function.

    If Alfred's copy diverged, he and the screen would describe one month
    two different ways, which is worse than either being wrong alone.
    """
    uid = _mk_user()
    db = SessionLocal()
    try:
        h, _ = _fixture(db, uid)
        user = db.get(models.BatAccount, uid)
        direct = habit_service.history(db, user, h.id, MONTH)
        viatool = alfred_tools.execute_tool(
            db, user, "get_habit_history", {"habit_id": h.id, "month": MONTH})
        assert viatool == direct
    finally:
        db.close()


def test_a_rest_day_is_not_subtracted_twice():
    """It leaves the denominator; it must not also arrive as a miss."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        h, days = _fixture(db, uid)
        out = _tool(db, uid, "get_habit_history", habit_id=h.id, month=MONTH)
        rested_day = next(d for d in out["days"]
                          if d["date"] == days["rested"].isoformat())
        assert rested_day["state"] == "rested"
        assert out["rested_this_month"] >= 1
    finally:
        db.close()


def test_today_is_never_reported_as_missed():
    """The current month, where the line between past and future moves."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        h = models.BatHabit(owner_id=uid, name="Water", frequency="daily",
                            created_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
        db.add(h)
        db.commit()
        db.refresh(h)
        out = _tool(db, uid, "get_habit_history", habit_id=h.id)
        today = date.today().isoformat()
        state = next((d["state"] for d in out["days"] if d["date"] == today), None)
        assert state != "missed", "today is still running"
    finally:
        db.close()


# --- the rest-day tool ----------------------------------------------------


def test_rest_days_come_back_with_the_reason_the_user_gave():
    uid = _mk_user()
    db = SessionLocal()
    try:
        h, days = _fixture(db, uid)
        out = _tool(db, uid, "get_habit_rest_days", habit_id=h.id)
        assert out["count"] == 1
        assert out["rest_days"][0]["date"] == days["rested"].isoformat()
        assert out["rest_days"][0]["note"] == "rest day"
    finally:
        db.close()


# --- scoping and bad input ------------------------------------------------


def test_neither_tool_reaches_another_owners_habit():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        h, _ = _fixture(db, theirs)
        for name in ("get_habit_history", "get_habit_rest_days"):
            out = _tool(db, mine, name, habit_id=h.id)
            assert out == {"error": "Habit not found"}, name
    finally:
        db.close()


def test_a_bad_month_is_an_error_not_a_crash():
    uid = _mk_user()
    db = SessionLocal()
    try:
        h, _ = _fixture(db, uid)
        out = _tool(db, uid, "get_habit_history", habit_id=h.id, month="February")
        assert "error" in out
    finally:
        db.close()


def test_the_tools_are_reads_and_need_no_target_check():
    """Neither mutates, so neither belongs in the interlocks for writes."""
    names = {"get_habit_history", "get_habit_rest_days"}
    assert not names & alfred_tools.TARGETED_TOOL_NAMES
    assert not names & {t["name"] for t in alfred_tools.DESTRUCTIVE_TOOLS}
    assert names <= {t["name"] for t in alfred_tools.READ_TOOLS}
