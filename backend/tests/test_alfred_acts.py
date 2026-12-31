"""Alfred acting on his own, and every one of those acts being reversible."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from services import alfred_actions as actions, autopilot
from services.timezones import local_today

_n = [910000]


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


def _user(db, **kw):
    _n[0] += 1
    u = models.BatAccount(username=f"act{_n[0]}", hashed_password="x", timezone="UTC", **kw)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _mission(db, user, title, days=None, priority="medium", hour=0):
    due = None
    if days is not None:
        d = local_today(user) + timedelta(days=days)
        due = datetime(d.year, d.month, d.day, hour, tzinfo=timezone.utc)
    m = models.BatMission(owner_id=user.id, title=title, status="pending",
                          priority=priority, due_date=due)
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def _gap(user, m):
    return (m.due_date.date() - local_today(user)).days


def test_he_touches_nothing_until_allowed(db):
    u = _user(db)
    m = _mission(db, u, "Sort the shelf", -2)
    autopilot.run(db, u, local_today(u))
    db.refresh(m)
    assert _gap(u, m) == -2
    assert actions.recent(db, u) == []


def test_small_late_things_move_and_big_ones_do_not(db):
    u = _user(db, alfred_acts=True)
    small = _mission(db, u, "Sort the shelf", -2, "low")
    big = _mission(db, u, "File the form", -1, "high")
    autopilot.run(db, u, local_today(u))
    db.refresh(small), db.refresh(big)
    assert _gap(u, small) >= 0
    assert _gap(u, big) == -1


def test_he_does_not_pile_everything_onto_today(db):
    u = _user(db, alfred_acts=True)
    ms = [_mission(db, u, f"Thing {i}", -1) for i in range(7)]
    autopilot.run(db, u, local_today(u))
    for m in ms:
        db.refresh(m)
    gaps = [_gap(u, m) for m in ms]
    assert max(gaps.count(g) for g in set(gaps)) <= autopilot.DAY_CAPACITY


def test_a_mission_with_a_countdown_warning_is_left_alone(db):
    u = _user(db, alfred_acts=True)
    m = _mission(db, u, "Renew the card", -1, "low")
    db.add(models.BatReminder(owner_id=u.id, message="x", send_time="08:00",
                              recurrence="relative", offset_days=1, mission_id=m.id))
    db.commit()
    autopilot.run(db, u, local_today(u))
    db.refresh(m)
    assert _gap(u, m) == -1


def test_a_third_move_is_not_made(db):
    u = _user(db, alfred_acts=True)
    m = _mission(db, u, "Sort the shelf", -1)
    for _ in range(autopilot.MAX_AUTO_MOVES + 1):
        autopilot.run(db, u, local_today(u))
        db.refresh(m)
        m.due_date = m.due_date - timedelta(days=9)
        db.commit()
    moves = [r for r in actions.recent(db, u) if r.origin == "auto"]
    assert len(moves) == autopilot.MAX_AUTO_MOVES


def test_undo_puts_back_the_whole_batch_and_he_does_not_try_again(db):
    u = _user(db, alfred_acts=True)
    a, b = _mission(db, u, "One", -2, hour=9), _mission(db, u, "Two", -3)
    was = (a.due_date, b.due_date)
    autopilot.run(db, u, local_today(u))
    out = actions.undo_last(db, u)
    db.refresh(a), db.refresh(b)
    assert sorted(out["undone"]) == ["One", "Two"]
    assert (a.due_date.replace(tzinfo=None), b.due_date.replace(tzinfo=None)) == \
        tuple(d.replace(tzinfo=None) for d in was)
    autopilot.run(db, u, local_today(u))
    db.refresh(a)
    assert _gap(u, a) == -2


def test_undo_never_overwrites_a_newer_change(db):
    u = _user(db)
    m = _mission(db, u, "One", -1)
    row, _ = actions.perform(db, u, "tomorrow", m.id)
    m.due_date = m.due_date + timedelta(days=5)
    db.commit()
    out = actions.undo(db, u, row.id)
    db.refresh(m)
    assert out["left_alone"] == ["One"] and _gap(u, m) == 6


def test_undoing_done_gives_the_points_back(db):
    u = _user(db)
    before = u.points or 0
    m = _mission(db, u, "One", 0)
    row, _ = actions.perform(db, u, "done", m.id)
    db.refresh(u)
    assert (u.points or 0) > before
    actions.undo(db, u, row.id)
    db.refresh(u), db.refresh(m)
    assert m.status == "pending" and (u.points or 0) == before


def test_drop_and_undo(db):
    u = _user(db)
    m = _mission(db, u, "One", 0)
    row, _ = actions.perform(db, u, "drop", m.id)
    db.refresh(m)
    assert m.is_dismissed
    actions.undo(db, u, row.id)
    db.refresh(m)
    assert not m.is_dismissed


def test_a_habit_tick_and_its_undo(db):
    u = _user(db)
    h = models.BatHabit(owner_id=u.id, name="Stretch", frequency="daily")
    db.add(h)
    db.commit()
    row, _ = actions.perform(db, u, "tick", h.id)
    again, said = actions.perform(db, u, "tick", h.id)
    assert again is None and "Already" in said
    actions.undo(db, u, row.id)
    assert not actions._ticked_on(db, u, h.id, local_today(u).isoformat())


def test_a_counting_habit_without_a_step_asks_for_the_number(db):
    u = _user(db)
    h = models.BatHabit(owner_id=u.id, name="Read", frequency="daily",
                        goal_milli=10000, unit="pages", entry_mode="auto")
    db.add(h)
    db.commit()
    row, said = actions.perform(db, u, "tick", h.id)
    assert row is None and "number" in said


def test_undoing_an_amount_keeps_what_was_logged_elsewhere(db):
    u = _user(db)
    h = models.BatHabit(owner_id=u.id, name="Read", frequency="daily", goal_milli=10000,
                        step_milli=2000, unit="pages", entry_mode="auto")
    db.add(h)
    db.commit()
    from services import habit_service
    habit_service.log_amount(db, u, h.id, amount=5)
    row, _ = actions.perform(db, u, "tick", h.id)
    actions.undo(db, u, row.id)
    assert actions._amount_on(db, u, h.id, local_today(u).isoformat()) == 5000


def test_nobody_reaches_anothers_board(db):
    mine, theirs = _user(db), _user(db)
    m = _mission(db, theirs, "Private", -1)
    assert actions.perform(db, mine, "done", m.id)[0] is None
    row, _ = actions.perform(db, theirs, "tomorrow", m.id)
    assert actions.undo(db, mine, row.id)["found"] is False


def test_an_empty_day_gets_one_undated_thing(db):
    u = _user(db, alfred_acts=True)
    m = _mission(db, u, "Someday", None, "high")
    _mission(db, u, "Someday two", None, "low")
    autopilot.run(db, u, local_today(u))
    db.refresh(m)
    assert _gap(u, m) == 0
    assert len(actions.recent(db, u)) == 1
    assert "today" in actions.describe(actions.recent(db, u)[0], local_today(u))


# --- the web side of it -----------------------------------------------------

def test_the_profile_page_reads_changes_and_undoes(client, auth_headers):
    h = auth_headers("acts_web")
    stranger = auth_headers("acts_web_other")
    assert client.get("/api/alfred/settings", headers=h).json() == {
        "check_ins": True, "acts_alone": False, "works_overnight": False}
    # One switch at a time: the other keeps its value.
    assert client.put("/api/alfred/settings", headers=h, json={"acts_alone": True}).json() == {
        "check_ins": True, "acts_alone": True, "works_overnight": False}

    db = SessionLocal()
    try:
        user = db.query(models.BatAccount).filter_by(username="acts_web").first()
        m = models.BatMission(owner_id=user.id, title="Return the lamp", status="pending")
        db.add(m)
        db.commit()
        actions.perform(db, user, "done", m.id)
        mid = m.id
    finally:
        db.close()
    row = client.get("/api/alfred/actions", headers=h).json()[0]
    assert row["said"] == "Marked Return the lamp done" and row["undone"] is False
    assert client.get("/api/alfred/actions", headers=stranger).json() == []
    assert client.post(f"/api/alfred/actions/{row['id']}/undo", headers=stranger).status_code == 404
    assert client.post(f"/api/alfred/actions/{row['id']}/undo", headers=h).json()["undone"] \
        == ["Return the lamp"]
    db = SessionLocal()
    try:
        assert db.get(models.BatMission, mid).status == "pending"
    finally:
        db.close()
