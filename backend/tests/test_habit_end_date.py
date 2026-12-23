"""An end date that actually ends the habit.

"Every day until the exam" is a real thing to want, and `target_date` was
stored and shown and read by NOTHING: the habit went on demanding its day
forever while the label above it still said "until" a date in the past.

Finished is not failed and not deleted. The end date arriving is the habit
doing exactly what it was told, so nothing is taken back: the points are
earned, `best_streak` is never reset, and the days before the end still
count for and against it exactly as they did.
"""

from datetime import date, timedelta

from services import habit_schedule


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
        yesterday = (date.today() - timedelta(days=1)).isoformat()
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
        yesterday = (date.today() - timedelta(days=1)).isoformat()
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
                   json={"target_date": (date.today() - timedelta(days=60)).isoformat()})
        got = next(x for x in client.get("/api/habits", headers=h).json()
                   if x["id"] == r.json()["id"])
        assert got["adherence_window"] == 1
