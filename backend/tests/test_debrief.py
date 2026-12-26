"""Looking back over a day and a week, from the same record as every screen."""
from datetime import datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from services import debrief_service, habit_service
from services.timezones import local_today, user_tz

# A Friday, so there is a Monday to Friday behind it. Fixed, because "this
# week" run on a Monday is one day long and proves nothing.
FRIDAY = datetime(2026, 11, 20).date()
MONDAY = FRIDAY - timedelta(days=4)


@pytest.fixture
def ctx(auth_headers):
    db = SessionLocal()
    user = models.BatAccount(username=f"debrief{datetime.now().timestamp()}",
                             hashed_password="x", timezone="Asia/Tokyo")
    db.add(user)
    db.commit()
    yield db, user
    db.close()


def at(user, day, hour=12):
    """An instant on their clock, as the database holds it."""
    return (datetime(day.year, day.month, day.day, hour, tzinfo=user_tz(user))
            .astimezone(timezone.utc).replace(tzinfo=None))


def mission(db, user, title, due=None, done=None, **kw):
    row = models.BatMission(
        owner_id=user.id, title=title, priority="medium",
        due_date=datetime(due.year, due.month, due.day) if due else None,
        status="completed" if done else "pending", completed_at=done, **kw)
    db.add(row)
    db.commit()
    return row


def habit(db, user, name, kept=(), **kw):
    row = habit_service.create_habit(db, user, name=name,
                                     frequency=kw.pop("frequency", "daily"), **kw)
    row.created_at = at(user, MONDAY - timedelta(days=30))
    for day in kept:
        db.add(models.HabitCompletionLog(habit_id=row.id, completed_at=at(user, day)))
    db.commit()
    return row


def names(rows):
    return [r.get("title") or r.get("name") for r in rows]


def test_a_day_is_their_day_and_not_utc(ctx):
    """08:00 on Friday in Tokyo is still Thursday in UTC."""
    db, user = ctx
    mission(db, user, "early", done=at(user, FRIDAY, 8))
    mission(db, user, "night before", done=at(user, FRIDAY - timedelta(days=1), 23))
    assert names(debrief_service.debrief(db, user, FRIDAY)["done"]) == ["early"]


def test_left_is_what_was_due_by_then_and_still_open(ctx):
    db, user = ctx
    mission(db, user, "late", due=FRIDAY - timedelta(days=3))
    mission(db, user, "today", due=FRIDAY)
    mission(db, user, "tomorrow", due=FRIDAY + timedelta(days=1))
    mission(db, user, "no date")
    mission(db, user, "waved off", due=FRIDAY, is_dismissed=True)
    assert names(debrief_service.debrief(db, user, FRIDAY)["left"]) == ["late", "today"]


def test_the_week_starts_on_monday(ctx):
    db, user = ctx
    mission(db, user, "sunday", done=at(user, MONDAY - timedelta(days=1)))
    mission(db, user, "monday", done=at(user, MONDAY))
    out = debrief_service.debrief(db, user, FRIDAY, "week")
    assert (out["start"], out["end"]) == (MONDAY.isoformat(), FRIDAY.isoformat())
    assert names(out["done"]) == ["monday"]
    assert len(out["focus"]) == 5


def test_a_daily_habit_over_a_week(ctx):
    db, user = ctx
    habit(db, user, "Read", kept=[MONDAY, FRIDAY])
    row = debrief_service.debrief(db, user, FRIDAY, "week")["habits"][0]
    assert (row["kept"], row["asked"]) == (2, 5)


def test_three_times_a_week_is_measured_against_three(ctx):
    db, user = ctx
    habit(db, user, "Run", kept=[MONDAY], frequency="weekly", times_per_period=3)
    row = debrief_service.debrief(db, user, FRIDAY, "week")["habits"][0]
    assert (row["kept"], row["asked"]) == (1, 3)


def test_and_no_single_day_is_said_to_have_missed_it(ctx):
    db, user = ctx
    habit(db, user, "Run", kept=[MONDAY], frequency="weekly", times_per_period=3)
    assert debrief_service.debrief(db, user, FRIDAY)["habits"] == []


def test_a_habit_that_did_not_ask_is_not_mentioned(ctx):
    db, user = ctx
    habit(db, user, "Mondays", frequency="weekly", weekdays="0")
    assert debrief_service.debrief(db, user, FRIDAY)["habits"] == []


def test_a_rest_is_a_rest(ctx):
    db, user = ctx
    row = habit(db, user, "Read")
    db.add(models.BatHabitSkip(habit_id=row.id, owner_id=user.id,
                               local_date=FRIDAY.isoformat()))
    db.commit()
    out = debrief_service.debrief(db, user, FRIDAY)["habits"][0]
    assert (out["kept"], out["asked"], out["rested"]) == (0, 0, 1)


def test_somebody_else_is_not_in_it(ctx):
    db, user = ctx
    other = models.BatAccount(username=f"other{datetime.now().timestamp()}", hashed_password="x")
    db.add(other)
    db.commit()
    mission(db, other, "theirs", due=FRIDAY)
    mission(db, other, "theirs too", done=at(user, FRIDAY))
    habit(db, other, "Theirs", kept=[FRIDAY])
    out = debrief_service.debrief(db, user, FRIDAY)
    assert (out["done"], out["left"], out["habits"]) == ([], [], [])


def test_a_day_that_has_not_happened(ctx):
    db, user = ctx
    with pytest.raises(ValueError):
        debrief_service.debrief(db, user, local_today(user) + timedelta(days=1))


def test_over_the_wire(client, headers):
    assert client.get("/api/debrief").status_code == 401
    assert client.get("/api/debrief?span=year", headers=headers).status_code == 422
    assert client.get("/api/debrief?day=2999-01-01", headers=headers).status_code == 400
    assert client.get("/api/debrief?span=week", headers=headers).json()["is_today"] is True


def test_an_end_date_can_be_taken_off_again(client, auth_headers):
    # Its own account: the habit it leaves behind has no end, so on the shared
    # one it turned up in every later test's day.
    headers = auth_headers("debrief_end")
    made = client.post("/api/habits", headers=headers, json={
        "name": "Until the exam", "frequency": "daily"}).json()
    url = f"/api/habits/{made['id']}"
    client.put(url, headers=headers, json={"target_date": "2027-03-01T00:00:00Z"})
    # Not mentioning it leaves it alone; null takes it off.
    assert client.put(url, headers=headers, json={"name": "Renamed"}).json()["target_date"]
    assert client.put(url, headers=headers, json={"target_date": None}).json()["target_date"] is None


def test_alfred_renaming_a_habit_does_not_take_its_end_date(ctx):
    from services.alfred_tools import execute_tool
    db, user = ctx
    row = habit(db, user, "Read")
    row.target_date = datetime(2027, 3, 1)
    db.commit()
    execute_tool(db, user, "update_habit", {"habit_id": row.id, "name": "Read more"})
    db.refresh(row)
    assert (row.name, row.target_date.date().isoformat()) == ("Read more", "2027-03-01")
    execute_tool(db, user, "update_habit", {"habit_id": row.id, "clear_target_date": True})
    db.refresh(row)
    assert row.target_date is None
