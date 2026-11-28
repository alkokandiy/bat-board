"""Phase 38c — the day and the year, and the extraction that had to precede it.

The plan called this "four reads over services that already exist". Two of
them did not: `/api/stats/day` and `/api/stats/focus/sessions` held their
logic inline in `main.py`. A tool cannot reuse an endpoint body, and
reimplementing it in `alfred_tools.py` is precisely the disagreement
`backend/services/` exists to prevent — Alfred and the screen would answer
"what did I do yesterday?" from two different implementations and drift apart
on the first bug fix.

So the logic moved into `stats_service` and both callers read it.

The tests below come in two halves. The first half pins what those two
endpoints returned BEFORE the move, so the refactor has to prove it changed
nothing — they were thinly covered, and a silent change to a live endpoint is
how the screen starts lying. The second half asserts each tool returns exactly
what the service returns, so the two can never diverge again.
"""

from datetime import date, datetime, timedelta, timezone

import models
from database import SessionLocal

DAY = date(2026, 3, 12)


def _seed(uid):
    """One day with something of every kind in it."""
    db = SessionLocal()
    try:
        due = datetime(DAY.year, DAY.month, DAY.day, tzinfo=timezone.utc)
        done = models.BatMission(owner_id=uid, title="Kept it", status="completed",
                                 priority="high", tags="admin",
                                 due_date=due, completed_at=due + timedelta(hours=9))
        missed = models.BatMission(owner_id=uid, title="Did not", status="pending",
                                   priority="low", tags="admin", due_date=due)
        db.add_all([done, missed])
        db.commit()
        db.refresh(done)

        start = due + timedelta(hours=10)
        db.add(models.BatFocus(owner_id=uid, start_time=start,
                               end_time=start + timedelta(minutes=50),
                               duration_minutes=50, mission_id=done.id))
        db.commit()
        return done.id
    finally:
        db.close()


# --- half one: what the endpoints returned before the move -----------------

DAY_STATS_KEYS = {
    "date", "completed_count", "total_count", "completion_rate",
    "completed_not_due_today", "status_distribution", "type_distribution",
    "tag_distribution",
}

SESSION_LOG_KEYS = {"total", "limit", "offset", "items"}
SESSION_ITEM_KEYS = {
    "id", "start_time", "end_time", "duration_minutes",
    "mission_id", "mission_name", "habit_id", "habit_name",
}


def test_day_stats_contract_is_unchanged(client, auth_headers):
    h = auth_headers("c38c_day")
    uid = client.get("/api/auth/me", headers=h).json()["id"]
    _seed(uid)

    body = client.get(f"/api/stats/day?day={DAY.isoformat()}", headers=h).json()
    assert set(body) == DAY_STATS_KEYS
    assert body["date"] == DAY.isoformat()
    # One of the two due that day was kept.
    assert body["total_count"] == 2
    assert body["completed_count"] == 1
    assert body["completion_rate"] == 50.0
    assert set(body["status_distribution"]) >= {"on_time"}


def test_focus_session_log_contract_is_unchanged(client, auth_headers):
    h = auth_headers("c38c_log")
    uid = client.get("/api/auth/me", headers=h).json()["id"]
    mid = _seed(uid)

    body = client.get("/api/stats/focus/sessions?limit=5", headers=h).json()
    assert set(body) == SESSION_LOG_KEYS
    assert body["limit"] == 5 and body["offset"] == 0
    assert body["total"] >= 1
    item = body["items"][0]
    assert set(item) == SESSION_ITEM_KEYS
    # The join that the inline version did by hand: the name, not just the id.
    assert item["mission_id"] == mid
    assert item["mission_name"] == "Kept it"
    assert item["duration_minutes"] == 50


def test_the_session_log_shows_no_other_owners_sessions(client, auth_headers):
    mine, theirs = auth_headers("c38c_mine"), auth_headers("c38c_theirs")
    their_uid = client.get("/api/auth/me", headers=theirs).json()["id"]
    _seed(their_uid)
    body = client.get("/api/stats/focus/sessions", headers=mine).json()
    assert body["total"] == 0
    assert body["items"] == []


# --- half two: the tool and the API can never diverge ----------------------

from services import alfred_tools, focus_service, stats_service   # noqa: E402

TOOLS = ("get_focus_day", "list_focus_sessions", "get_day_stats",
         "get_year_activity")


def _user_with_a_day():
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"c38c{datetime.now().timestamp()}",
                              hashed_password="x", timezone="UTC")
        db.add(u)
        db.commit()
        db.refresh(u)
        uid = u.id
    finally:
        db.close()
    _seed(uid)
    return uid


def _call(db, uid, name, **args):
    return alfred_tools.execute_tool(db, db.get(models.BatAccount, uid), name, args)


def test_each_tool_returns_exactly_what_the_service_returns():
    """The whole reason the logic moved out of main.py.

    If these drifted, Alfred and the screen would answer "what did I do
    yesterday?" from two implementations, and would start disagreeing at the
    first bug fix to either one.
    """
    uid = _user_with_a_day()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        assert (_call(db, uid, "get_focus_day", day=DAY.isoformat())
                == focus_service.day_timeline(db, user, DAY))
        assert (_call(db, uid, "get_day_stats", day=DAY.isoformat())
                == stats_service.day_stats(db, user, DAY))
        assert (_call(db, uid, "list_focus_sessions", limit=5)
                == stats_service.focus_session_log(db, user, 5, 0))
        assert (_call(db, uid, "get_year_activity", year=DAY.year)
                == stats_service.year_activity(db, user, DAY.year))
    finally:
        db.close()


def test_the_day_he_asks_for_is_the_day_he_gets():
    """A date, not an instant: "yesterday" is a day on the user's clock."""
    uid = _user_with_a_day()
    db = SessionLocal()
    try:
        out = _call(db, uid, "get_day_stats", day=DAY.isoformat())
        assert out["date"] == DAY.isoformat()
        assert out["total_count"] == 2 and out["completed_count"] == 1
    finally:
        db.close()


def test_no_tool_shows_another_owners_day():
    theirs = _user_with_a_day()
    db = SessionLocal()
    try:
        mine = models.BatAccount(username=f"c38cmine{datetime.now().timestamp()}",
                                 hashed_password="x", timezone="UTC")
        db.add(mine)
        db.commit()
        db.refresh(mine)
        empty = _call(db, mine.id, "get_day_stats", day=DAY.isoformat())
        assert empty["total_count"] == 0
        assert _call(db, mine.id, "list_focus_sessions")["total"] == 0
        assert _call(db, mine.id, "get_focus_day", day=DAY.isoformat()) != \
            _call(db, theirs, "get_focus_day", day=DAY.isoformat())
    finally:
        db.close()


def test_bad_input_is_an_error_not_a_stack_trace():
    uid = _user_with_a_day()
    db = SessionLocal()
    try:
        assert "error" in _call(db, uid, "get_day_stats", day="yesterday")
        assert "error" in _call(db, uid, "get_focus_day", day="12/03/2026")
        assert "error" in _call(db, uid, "get_year_activity", year=1999)
    finally:
        db.close()


def test_the_session_log_is_clamped_like_the_endpoint():
    """A tool call must not fetch a page the HTTP API would have refused."""
    uid = _user_with_a_day()
    db = SessionLocal()
    try:
        assert _call(db, uid, "list_focus_sessions", limit=5000)["limit"] == 100
        assert _call(db, uid, "list_focus_sessions", offset=-3)["offset"] == 0
    finally:
        db.close()


def test_these_tools_introduce_no_prescribed_number():
    """Rule 4. Session length comes from the user's own median, never a
    constant, and a description that mentioned one would put a myth in front
    of the model at every turn."""
    by_name = {t["name"]: t for t in alfred_tools.ALL_TOOLS}
    banned = ("25 minute", "25-minute", "52/17", "90 minute", "90-minute",
              "21 day", "21-day", "66 day", "10,000", "10000 hour")
    for name in TOOLS:
        text = by_name[name]["description"].lower()
        for phrase in banned:
            assert phrase not in text, f"{name} cites {phrase!r}"


def test_all_four_are_reads():
    names = set(TOOLS)
    assert names <= {t["name"] for t in alfred_tools.READ_TOOLS}
    assert not names & alfred_tools.TARGETED_TOOL_NAMES
    assert not names & {t["name"] for t in alfred_tools.DESTRUCTIVE_TOOLS}
