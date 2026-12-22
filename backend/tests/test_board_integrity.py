"""The board must mean what it says.

Three failures from one afternoon, found on the (since removed) work track
but all of them general:

- "add work task, priclist button creation" drew "I have added... you now have
  four new items", naming three things that had never been created. The next
  list showed them missing.
- "mark it done" completed the right task AND quietly removed a neighbouring
  one, so a nine-item list became seven.
- Ten hours of real work across two days could not be recorded at all, because
  focus only existed as a timer running at the time.

Once someone cannot trust the list, the board stops being worth keeping.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from services import (alfred_agent, alfred_tools, finance_service, goal_service,
                      list_service, section_service, focus_service)

_n = [990000]


def _mk_user():
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"bi{_n[0]}", hashed_password="x",
                              timezone="UTC", alfred_address="Master Wayne",
                              )
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


# --- acting on the right record -------------------------------------------

def test_completing_the_wrong_task_is_refused():
    """A nine-item list became seven: "mark it done" landed on a neighbour too."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        right = models.BatMission(owner_id=uid, title="intercompany produkt sonlar",
                                  status="pending")
        wrong = models.BatMission(owner_id=uid, title="takliflarni pastga o'tkazib qo'yish POS",
                                  status="pending")
        db.add_all([right, wrong])
        db.commit()

        out = alfred_agent.wrong_target(db, user, "complete_mission", {
            "mission_id": wrong.id,
            "expected_title": "intercompany produkt sonlar"})
        assert out is not None and "WRONG TARGET" in out["error"]

        # The right one passes untouched.
        assert alfred_agent.wrong_target(db, user, "complete_mission", {
            "mission_id": right.id,
            "expected_title": "intercompany produkt sonlar"}) is None
    finally:
        db.close()


def test_every_targeted_mutation_can_state_its_target():
    """Miss one and that tool keeps the old act-on-a-guessed-id behaviour."""
    for tool in alfred_tools.ALL_TOOLS:
        if tool["name"] not in alfred_tools.TARGETED_TOOL_NAMES:
            continue
        schema = tool.get("parameters") or tool.get("input_schema") or {}
        assert "expected_title" in schema.get("properties", {}), tool["name"]


def test_the_resolver_knows_every_targeted_tool():
    """An unresolvable target would silently skip the check entirely."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = models.BatMission(owner_id=uid, title="A mission", status="pending")
        h = models.BatHabit(owner_id=uid, name="A habit", frequency="daily")
        note = models.BatNote(owner_id=uid, title="A note")
        lst = list_service.create_list(db, user, name="A list")
        sec = section_service.create_section(db, user, list_id=lst.id,
                                             name="A section")
        db.add_all([m, h, note])
        db.flush()
        cash = finance_service.create_account(db, user, "Cash", "cash", "UZS")
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS")
        txn = finance_service.create_transaction(
            db, user, "expense", 6000, date(2026, 12, 5),
            from_account=cash.id, note="Bus")
        db.commit()

        cases = {
            "complete_mission": ({"mission_id": m.id}, "A mission"),
            "update_mission": ({"mission_id": m.id}, "A mission"),
            # Its target is always a COMPLETED mission, so it resolves through
            # get_mission rather than the open-board list the others use.
            "reopen_mission": ({"mission_id": m.id}, "A mission"),
            "check_in_habit": ({"habit_id": h.id}, "A habit"),
            "log_habit_amount": ({"habit_id": h.id}, "A habit"),
            "update_habit": ({"habit_id": h.id}, "A habit"),
            "rest_habit": ({"habit_id": h.id}, "A habit"),
            "unrest_habit": ({"habit_id": h.id}, "A habit"),
            "update_note": ({"note_id": note.id}, "A note"),
            # Lists and sections are addressed by NAME: `get_lists` gives him
            # names and no ids, so the name is the title the gate shows.
            "update_list": ({"list": "A list"}, "A list"),
            "rename_section": ({"list": "A list", "section": "A section"},
                               "A section"),
            # A record has no title. What identifies it to a person is the
            # kind, the amount and what they wrote on it.
            "update_transaction": ({"transaction_id": txn.id},
                                   "expense of 60.00 UZS — Bus"),
            "update_goal": ({"goal_id": goal.id}, "The car"),
        }
        assert set(cases) == alfred_tools.TARGETED_TOOL_NAMES
        for name, (args, title) in cases.items():
            assert alfred_tools.describe_tool_target(db, user, name, args) == title, name
    finally:
        db.close()


def test_the_charter_forbids_reporting_a_change_that_did_not_happen():
    """"I have added... four new items" when one call was made."""
    prompt = alfred_agent.IDENTITY_CORE.lower()
    assert "never report a change you did not just make" in prompt
    assert "counts come from the tool" in prompt


# --- recording work that already happened ----------------------------------

def _hours_ago(h):
    return datetime.now(timezone.utc) - timedelta(hours=h)


def test_focus_can_be_logged_after_the_fact():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = models.BatMission(owner_id=uid, title="fix discrepency", status="pending")
        db.add(m)
        db.commit()
        s = focus_service.log_past_session(db, user, minutes=120,
                                           when=_hours_ago(26),
                                           mission_id=m.id)
        assert s.duration_minutes == 120
        assert s.logged_manually is True
        assert s.end_time > s.start_time
    finally:
        db.close()


def test_backfilled_time_credits_the_mission_it_belongs_to():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = models.BatMission(owner_id=uid, title="Write the thing", status="pending")
        db.add(m)
        db.commit()
        focus_service.log_past_session(db, user, minutes=90, when=_hours_ago(5),
                                       mission_id=m.id)
        db.refresh(m)
        assert m.focus_minutes == 90
    finally:
        db.close()


def test_backfilled_time_awards_no_points():
    """Points are a record of what happened, not a claim that can be typed in."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        before = user.points
        focus_service.log_past_session(db, user, minutes=120, when=_hours_ago(4))
        db.refresh(user)
        assert user.points == before
    finally:
        db.close()


@pytest.mark.parametrize("kwargs, fragment", [
    ({"minutes": 2}, "at least"),
    ({"minutes": 20 * 60}, "hours in one entry"),
])
def test_implausible_entries_are_refused(kwargs, fragment):
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        with pytest.raises(ValueError) as exc:
            focus_service.log_past_session(db, user, when=_hours_ago(2), **kwargs)
        assert fragment in str(exc.value)
    finally:
        db.close()


def test_the_future_cannot_be_logged_as_focus():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        with pytest.raises(ValueError) as exc:
            focus_service.log_past_session(
                db, user, minutes=60,
                when=datetime.now(timezone.utc) + timedelta(days=1))
        assert "future" in str(exc.value)
    finally:
        db.close()


def test_a_session_belongs_to_one_thing_only():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = models.BatMission(owner_id=uid, title="M", status="pending")
        h = models.BatHabit(owner_id=uid, name="H", frequency="daily")
        db.add_all([m, h])
        db.commit()
        with pytest.raises(ValueError) as exc:
            focus_service.log_past_session(db, user, minutes=30, when=_hours_ago(2),
                                           mission_id=m.id, habit_id=h.id)
        assert "one thing" in str(exc.value)
    finally:
        db.close()


def test_backfilling_onto_someone_elses_record_is_refused():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        m = models.BatMission(owner_id=theirs, title="Not yours", status="pending")
        db.add(m)
        db.commit()
        with pytest.raises(ValueError) as exc:
            focus_service.log_past_session(db, db.get(models.BatAccount, mine),
                                           minutes=30, when=_hours_ago(2),
                                           mission_id=m.id)
        assert "not found" in str(exc.value).lower()
    finally:
        db.close()


# --- time that cannot have happened ----------------------------------------

def test_two_blocks_cannot_share_the_same_hours():
    """Logging 2h from 14:00 and 4h from 15:00 reported six hours for five.

    Nobody focuses on two things at once, so an overlap means one of the two
    entries is wrong — and silently accepting both makes every total a guess.
    """
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        start = datetime.now(timezone.utc) - timedelta(hours=8)
        focus_service.log_past_session(db, user, minutes=120, when=start)
        with pytest.raises(ValueError) as exc:
            focus_service.log_past_session(db, user, minutes=120,
                                           when=start + timedelta(hours=1))
        assert "overlaps" in str(exc.value)
    finally:
        db.close()


def test_blocks_placed_end_to_end_are_accepted():
    """The correct way to record a long day, and it must stay easy."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        start = datetime.now(timezone.utc) - timedelta(hours=9)
        focus_service.log_past_session(db, user, minutes=120, when=start)
        focus_service.log_past_session(db, user, minutes=180,
                                       when=start + timedelta(hours=2))
        total = sum(f.duration_minutes for f in
                    db.query(models.BatFocus).filter_by(owner_id=uid).all())
        assert total == 300
    finally:
        db.close()


def test_a_block_may_not_run_into_the_future():
    """Starting two hours ago and running for four records work not yet done."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        with pytest.raises(ValueError) as exc:
            focus_service.log_past_session(
                db, user, minutes=240,
                when=datetime.now(timezone.utc) - timedelta(hours=2))
        assert "into the future" in str(exc.value)
    finally:
        db.close()


def test_omitting_the_time_places_the_block_ending_now():
    """"I just did two hours" must not land on an arbitrary hour."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        s = focus_service.log_past_session(db, user, minutes=90)
        ended = s.end_time.replace(tzinfo=timezone.utc)
        assert abs((datetime.now(timezone.utc) - ended).total_seconds()) < 120
        assert s.duration_minutes == 90
    finally:
        db.close()


def test_an_overlap_with_a_live_timed_session_is_also_caught():
    """A running session has no end_time yet; it must not be double-booked
    once it finishes either."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        start = datetime.now(timezone.utc) - timedelta(hours=3)
        db.add(models.BatFocus(owner_id=uid,
                               start_time=start.replace(tzinfo=None),
                               end_time=(start + timedelta(hours=2)).replace(tzinfo=None),
                               duration_minutes=120))
        db.commit()
        with pytest.raises(ValueError) as exc:
            focus_service.log_past_session(db, user, minutes=60,
                                           when=start + timedelta(minutes=30))
        assert "overlaps" in str(exc.value)
    finally:
        db.close()


# --- logging hours from the keyboard, not only through Alfred --------------

def _tz_where_local_hour_is(hour: int) -> str:
    """A fixed-offset zone in which it is currently `hour` o'clock.

    Lets a test about "today" stop depending on what time it is here. Etc/GMT
    signs are inverted: Etc/GMT-5 is UTC+5.
    """
    want = (hour - datetime.now(timezone.utc).hour) % 24
    offset = want if want <= 12 else want - 24          # into [-11, 12]
    return f"Etc/GMT{-offset:+d}"


def test_the_web_can_log_hours_that_already_happened(client, auth_headers):
    """It existed only as an Alfred tool, so somebody at the keyboard had no
    way to say "I did two hours on this yesterday"."""
    h = auth_headers("logpast_web")
    # Pinned to a zone where it is currently the middle of the day, so the
    # block lands inside the user's own today. Read against the real clock
    # this failed every night between midnight and 05:00 UTC.
    midday = _tz_where_local_hour_is(12)
    assert client.put("/api/account", headers=h,
                      json={"timezone": midday}).status_code == 200
    mission = client.post("/api/missions", headers=h,
                          json={"title": "fix discrepency"}).json()

    when = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
    r = client.post("/api/focus/log-past", headers=h,
                    json={"minutes": 120, "when": when, "mission_id": mission["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["minutes"] == 120
    assert r.json()["logged_manually"] is True

    # And it reaches the day's record, which is the whole point.
    day = client.get("/api/focus/day", headers=h).json()
    assert sum(s["minutes"] for s in day["sessions"]) >= 120


def test_the_web_refuses_an_overlapping_block_with_a_readable_reason(client, auth_headers):
    h = auth_headers("logpast_overlap")
    start = (datetime.now(timezone.utc) - timedelta(hours=8)).isoformat()
    assert client.post("/api/focus/log-past", headers=h,
                       json={"minutes": 120, "when": start}).status_code == 201

    r = client.post("/api/focus/log-past", headers=h,
                    json={"minutes": 120, "when": (
                        datetime.now(timezone.utc) - timedelta(hours=7)).isoformat()})
    assert r.status_code == 400
    assert "overlaps" in r.json()["detail"]


def test_the_web_refuses_a_block_running_into_the_future(client, auth_headers):
    h = auth_headers("logpast_future")
    r = client.post("/api/focus/log-past", headers=h,
                    json={"minutes": 240,
                          "when": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()})
    assert r.status_code == 400
    assert "future" in r.json()["detail"]


def test_logging_without_a_time_places_the_block_ending_now(client, auth_headers):
    h = auth_headers("logpast_now")
    r = client.post("/api/focus/log-past", headers=h, json={"minutes": 45})
    assert r.status_code == 201 and r.json()["minutes"] == 45


def test_another_users_record_cannot_be_logged_against(client, auth_headers):
    owner = auth_headers("logpast_owner")
    mission = client.post("/api/missions", headers=owner, json={"title": "theirs"}).json()

    intruder = auth_headers("logpast_intruder")
    r = client.post("/api/focus/log-past", headers=intruder,
                    json={"minutes": 30, "mission_id": mission["id"]})
    assert r.status_code == 400
    assert "not found" in r.json()["detail"].lower()
