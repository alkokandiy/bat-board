"""An end date that actually ends the habit.

"Every day until the exam" is a real thing to want, and `target_date` was
stored and shown and read by NOTHING: the habit went on demanding its day
forever while the label above it still said "until" a date in the past.

Finished is not failed and not deleted. The end date arriving is the habit
doing exactly what it was told, so nothing is taken back: the points are
earned, `best_streak` is untouched, and the days before the end still
count for and against it exactly as they did.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from services import habit_schedule, habit_service
from services.alfred_tools import execute_tool
from services.timezones import local_today


class _Habit:
    """Just the fields the schedule reads."""

    def __init__(self, **kw):
        self.frequency = kw.pop("frequency", "daily")
        self.weekdays = kw.pop("weekdays", None)
        self.day_of_month = kw.pop("day_of_month", None)
        self.interval_days = kw.pop("interval_days", None)
        self.target_date = kw.pop("target_date", None)
        self.created_at = kw.pop("created_at", None)


class TestTheEndDateEnds:
    def test_the_last_day_still_asks(self, ):
        end = date(2027, 1, 20)
        h = _Habit(target_date=end)
        # "Until the 20th" includes the 20th. Off by one here is a day of
        # someone's work reported as a miss.
        assert habit_schedule.is_due_on(h, end) is True
        assert habit_schedule.is_over_on(h, end) is False

    def test_the_day_after_asks_nothing(self):
        end = date(2027, 1, 20)
        h = _Habit(target_date=end)
        assert habit_schedule.is_due_on(h, end + timedelta(days=1)) is False
        assert habit_schedule.is_over_on(h, end + timedelta(days=1)) is True

    def test_days_before_the_end_are_untouched(self):
        h = _Habit(target_date=date(2027, 1, 20))
        for back in (1, 7, 30):
            assert habit_schedule.is_due_on(
                h, date(2027, 1, 20) - timedelta(days=back)) is True

    def test_no_end_date_never_ends(self):
        h = _Habit(target_date=None)
        assert habit_schedule.is_over_on(h, date(2099, 1, 1)) is False
        assert habit_schedule.is_due_on(h, date(2099, 1, 1)) is True

    def test_a_scheduled_habit_ends_too(self):
        # The end has to be checked BEFORE the schedule: a Monday habit past
        # its end date must not come back next Monday.
        end = date(2027, 1, 20)          # a Wednesday
        h = _Habit(frequency="weekly", weekdays="0", target_date=end)
        next_monday = date(2027, 1, 25)
        assert next_monday.weekday() == 0
        assert habit_schedule.is_due_on(h, next_monday) is False

    def test_a_finished_habit_has_no_opportunities(self):
        # The adherence denominator must not keep counting days it will
        # never ask for, or a habit reads worse the longer it is over.
        end = date(2027, 1, 20)
        h = _Habit(target_date=end)
        after = habit_schedule.opportunities_in(
            h, end + timedelta(days=1), end + timedelta(days=14))
        assert after == 0

    def test_a_datetime_end_is_read_as_its_day(self):
        from datetime import datetime
        h = _Habit(target_date=datetime(2027, 1, 20, 23, 30))
        assert habit_schedule.ends_on(h) == date(2027, 1, 20)
        assert habit_schedule.is_due_on(h, date(2027, 1, 20)) is True


class TestNothingIsTakenBack:
    def _ended(self, client, h, name="Until the exam"):
        r = client.post("/api/habits", headers=h,
                        json={"name": name, "frequency": "daily"})
        habit = r.json()
        client.post(f"/api/habits/{habit['id']}/check-in", headers=h)
        # The account's day (UTC), not the machine's: between the two
        # midnights, "yesterday" here was still today there.
        yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
        client.put(f"/api/habits/{habit['id']}", headers=h,
                     json={"target_date": yesterday})
        return habit

    def test_the_points_stay(self, client, auth_headers):
        h = auth_headers("end_points")
        before = client.get("/api/auth/me", headers=h).json()["points"]
        self._ended(client, h)
        after = client.get("/api/auth/me", headers=h).json()["points"]
        # Ending a habit is not a refund.
        assert after > before

    def test_the_best_streak_stays(self, client, auth_headers):
        h = auth_headers("end_streak")
        habit = self._ended(client, h)
        got = next(x for x in client.get("/api/habits", headers=h).json()
                   if x["id"] == habit["id"])
        assert got["best_streak"] >= 1

    def test_it_is_reported_as_over_not_as_due(self, client, auth_headers):
        h = auth_headers("end_over")
        habit = self._ended(client, h)
        got = next(x for x in client.get("/api/habits", headers=h).json()
                   if x["id"] == habit["id"])
        assert got["is_over"] is True
        assert got["due_today"] is False

    def test_it_is_still_there(self, client, auth_headers):
        # Finished, not deleted. The record of having done it is the point.
        h = auth_headers("end_present")
        habit = self._ended(client, h)
        assert habit["id"] in [x["id"] for x in
                               client.get("/api/habits", headers=h).json()]

    def test_a_habit_with_no_end_is_not_over(self, client, auth_headers):
        h = auth_headers("end_none")
        r = client.post("/api/habits", headers=h,
                        json={"name": "Forever", "frequency": "daily"})
        got = next(x for x in client.get("/api/habits", headers=h).json()
                   if x["id"] == r.json()["id"])
        assert got["is_over"] is False


class TestTheDenominatorIsStillSafe:
    """`opportunities_in` may now return 0, so the one caller that divides
    by it has to be the thing holding the floor."""

    def test_a_habit_due_on_no_day_in_the_window_still_reports_a_window(
            self, client, auth_headers):
        h = auth_headers("end_div")
        r = client.post("/api/habits", headers=h,
                        json={"name": "Sundays", "frequency": "weekly",
                              "weekdays": "6"})
        assert r.status_code in (200, 201), r.text
        got = next(x for x in client.get("/api/habits", headers=h).json()
                   if x["id"] == r.json()["id"])
        assert got["adherence_window"] >= 1

    def test_a_finished_habit_still_reports_a_window(self, client, auth_headers):
        h = auth_headers("end_div2")
        r = client.post("/api/habits", headers=h,
                        json={"name": "Over", "frequency": "daily"})
        yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
        client.put(f"/api/habits/{r.json()['id']}", headers=h,
                   json={"target_date": yesterday})
        got = next(x for x in client.get("/api/habits", headers=h).json()
                   if x["id"] == r.json()["id"])
        assert got["adherence_window"] >= 1


class TestAFinishedHabitStopsAccumulatingChances:
    """The denominator has to end when the habit does.

    `_window_for` fell back to counting raw periods for any habit without an
    explicit schedule, and that fallback never heard about the end date — so
    a habit finished a month ago read "0 of your last 14", getting worse for
    every day it stayed finished.
    """

    def test_a_habit_finished_long_ago_has_no_chances_left(self):
        from services import habit_service
        h = _Habit(target_date=date(2027, 1, 1))
        assert habit_service._window_for(h, date(2027, 2, 1), 14) == 0

    def test_only_the_live_part_of_the_window_counts(self):
        from services import habit_service
        h = _Habit(target_date=date(2027, 1, 1))
        # Window is 2026-12-23 to 2027-01-05; it asked on ten of those days.
        assert habit_service._window_for(h, date(2027, 1, 5), 14) == 10

    def test_a_habit_still_running_counts_the_whole_window(self):
        from services import habit_service
        h = _Habit(target_date=date(2027, 3, 1))
        assert habit_service._window_for(h, date(2027, 1, 5), 14) == 14

    def test_no_end_date_counts_the_whole_window(self):
        from services import habit_service
        assert habit_service._window_for(
            _Habit(target_date=None), date(2027, 1, 5), 14) == 14

    def test_the_screen_never_sees_a_zero_denominator(self, client, auth_headers):
        # Zero chances is the truth, and "0 of your last 0" is not a
        # sentence. The floor lives at the division for exactly this.
        h = auth_headers("end_floor")
        r = client.post("/api/habits", headers=h,
                        json={"name": "Long over", "frequency": "daily"})
        client.put(f"/api/habits/{r.json()['id']}", headers=h,
                   json={"target_date": (datetime.now(timezone.utc).date() - timedelta(days=60)).isoformat()})
        got = next(x for x in client.get("/api/habits", headers=h).json()
                   if x["id"] == r.json()["id"])
        assert got["adherence_window"] == 1


# --- choosing the end while making the habit --------------------------------


def _user_and_db(name, tz="UTC"):
    import models
    from database import SessionLocal
    db = SessionLocal()
    user = models.BatAccount(username=name, hashed_password="x", timezone=tz)
    db.add(user)
    db.commit()
    return db, user


class TestChosenWhenItIsMade:
    def test_the_first_day_is_day_one(self):
        start = date(2026, 12, 27)
        assert habit_schedule.last_day_of(start, 1) == start
        end = habit_schedule.last_day_of(start, 15)
        h = _Habit(target_date=end)
        assert len(habit_schedule.due_days_between(
            h, start, start + timedelta(days=60))) == 15

    def test_a_number_of_days_that_is_not_one_is_refused(self):
        for bad in (0, -1, habit_schedule.MAX_END_DAYS + 1):
            with pytest.raises(ValueError):
                habit_schedule.last_day_of(date(2026, 12, 27), bad)

    def test_the_api_takes_it_and_refuses_one_already_gone(self, client, auth_headers):
        h = auth_headers("end_create")
        today = datetime.now(timezone.utc).date()
        body = {"name": "Read", "frequency": "daily"}

        def make(day):
            return client.post("/api/habits", headers=h,
                               json={**body, "target_date": day.isoformat()})

        kept = make(today + timedelta(days=14))
        assert kept.status_code == 201, kept.text
        assert kept.json()["target_date"][:10] == (today + timedelta(days=14)).isoformat()
        assert make(today + timedelta(days=2)).json()["is_over"] is False
        gone = make(today - timedelta(days=3))
        assert gone.status_code == 400
        assert "already passed" in gone.json()["detail"]

    def test_today_is_their_day_and_may_be_the_last(self):
        db, user = _user_and_db("end_kiritimati", "Pacific/Kiritimati")
        try:
            today = local_today(user)
            at = lambda d: datetime(d.year, d.month, d.day)
            made = habit_service.create_habit(db, user, "Read", target_date=at(today))
            assert habit_schedule.is_due_on(made, today)
            with pytest.raises(ValueError):
                habit_service.create_habit(
                    db, user, "Read", target_date=at(today - timedelta(days=1)))
        finally:
            db.close()

    def test_the_library_carries_it(self, client, auth_headers):
        h = auth_headers("end_library")
        end = (datetime.now(timezone.utc).date() + timedelta(days=14)).isoformat()
        book = client.post("/api/library/materials", headers=h, json={
            "title": "Nightfall", "kind": "book", "unit": "pages", "total": 320}).json()
        made = client.post(f"/api/library/materials/{book['id']}/habit", headers=h,
                           json={"name": "Read", "goal": 10, "target_date": end})
        assert made.status_code == 201, made.text
        assert client.get("/api/habits", headers=h).json()[0]["target_date"][:10] == end


class TestTheDayStatsStopToo:
    def test_a_finished_habit_is_not_left_undone(self, client, auth_headers):
        h = auth_headers("end_stats")
        end = datetime.now(timezone.utc).date() + timedelta(days=2)
        client.post("/api/habits", headers=h, json={
            "name": "Read", "target_date": end.isoformat()})
        count = lambda d: client.get(
            f"/api/stats/day?day={d.isoformat()}", headers=h).json()["total_count"]
        assert count(end) == 1
        assert count(end + timedelta(days=1)) == 0


class TestAlfredCanSayForNDays:
    def test_he_makes_moves_and_reads_one(self):
        db, user = _user_and_db("end_alfred", "Asia/Tashkent")
        try:
            today = local_today(user)
            made = execute_tool(db, user, "create_habit", {"name": "Read", "for_days": 15})["habit"]
            assert made["target_date"] == (today + timedelta(days=14)).isoformat()
            moved = execute_tool(db, user, "update_habit",
                                 {"habit_id": made["id"], "for_days": 3})["habit"]
            assert moved["target_date"] == (today + timedelta(days=2)).isoformat()
            named = (today + timedelta(days=9)).isoformat()
            assert execute_tool(db, user, "create_habit", {
                "name": "Walk", "target_date": named})["habit"]["target_date"] == named
            assert execute_tool(db, user, "create_habit",
                                {"name": "Pray"})["habit"]["target_date"] is None
        finally:
            db.close()

    def test_two_answers_to_one_question_are_refused(self):
        db, user = _user_and_db("end_alfred_both")
        try:
            with pytest.raises(ValueError, match="not both"):
                execute_tool(db, user, "create_habit", {
                    "name": "Read", "for_days": 15, "target_date": "2099-01-01"})
        finally:
            db.close()
