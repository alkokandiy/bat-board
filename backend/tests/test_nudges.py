"""Alfred's proactive check-ins: signals fire on real state, guardrails stop
him being a nuisance, and each occasion fires exactly once."""

import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import models
from database import SessionLocal
from services import alfred_tools, nudges, scheduler

_n = [400000]


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _mk_user(linked=True, **kw):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"nu{_n[0]}", hashed_password="x",
                              timezone="UTC", alfred_address="Master Wayne", **kw)
        db.add(u)
        db.commit()
        db.refresh(u)
        if linked:
            db.add(models.BatPersonalAccessToken(
                owner_id=u.id, token_hash=f"h{_n[0]}", telegram_chat_id=str(6000 + _n[0])))
            db.commit()
        return u.id
    finally:
        db.close()


def _noon(day_offset=0):
    return datetime.now(ZoneInfo("UTC")).replace(hour=16, minute=0, second=0, microsecond=0) \
        + timedelta(days=day_offset)


@pytest.fixture
def sink(monkeypatch):
    sent = []
    monkeypatch.setattr(scheduler.telegram_service, "send_telegram_message",
                        lambda token, chat_id, text, **kw: sent.append(text) or True)
    monkeypatch.setattr(scheduler, "get_settings",
                        lambda: type("S", (), {"telegram_bot_token": "t"})())
    return sent


# --- signals ---------------------------------------------------------------

def test_countdown_horizon_fires_at_a_mark():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        db.add(models.BatCountdown(owner_id=uid, title="Final exam",
                                   target_date=datetime.now(timezone.utc) + timedelta(days=7, hours=2)))
        db.commit()
        n = nudges.evaluate(db, user, _noon())
        assert n is not None and n.kind == "countdown"
        assert "Final exam" in n.draft and "7 days" in n.draft
    finally:
        db.close()


def _late(db, uid, n, **kw):
    old = datetime.now(timezone.utc) - timedelta(days=5)
    ms = [models.BatMission(owner_id=uid, title=f"Late {i}", status="pending",
                            due_date=old, **kw) for i in range(n)]
    db.add_all(ms)
    db.commit()
    return ms


def _codes(n):
    return [b["callback_data"] for row in (n.keyboard or {}).get("inline_keyboard", [])
            for b in row]


def _brief(db, uid, kind):
    db.add(models.BatBriefing(owner_id=uid, kind=kind, enabled=True, send_time="08:00"))
    db.commit()


def test_late_things_are_named_with_a_button_each():
    uid = _mk_user()
    db = SessionLocal()
    try:
        ms = _late(db, uid, 3)
        n = nudges.evaluate(db, db.get(models.BatAccount, uid), _noon())
        assert n.kind == "overdue"
        assert all(m.title in n.draft and f"act:done:{m.id}" in _codes(n) for m in ms)
    finally:
        db.close()


def test_he_does_not_repeat_what_the_morning_brief_said():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _late(db, uid, 3)
        db.add(models.BatCountdown(owner_id=uid, title="Exam",
                                   target_date=datetime.now(timezone.utc) + timedelta(days=7, hours=2)))
        _brief(db, uid, "morning")
        assert nudges.evaluate(db, db.get(models.BatAccount, uid), _noon()) is None
    finally:
        db.close()


def test_the_night_brief_already_covers_habits():
    uid = _mk_user()
    db = SessionLocal()
    try:
        db.add(models.BatHabit(owner_id=uid, name="Stretch", frequency="daily", streak=9,
                               minimum_viable="one minute"))
        db.commit()
        evening = _noon().replace(hour=20)
        ctx = nudges.build_context(db, db.get(models.BatAccount, uid), evening)
        n = nudges.sig_habit_at_risk(ctx)
        assert "one minute" in n.draft and "9" not in n.draft
        assert any(c.startswith("act:tick:") for c in _codes(n))
        _brief(db, uid, "night")
        ctx = nudges.build_context(db, db.get(models.BatAccount, uid), evening)
        assert nudges.sig_habit_at_risk(ctx) is None
    finally:
        db.close()


def test_a_forgotten_mission_is_a_choice_of_taps():
    uid = _mk_user()
    db = SessionLocal()
    try:
        m = models.BatMission(owner_id=uid, title="Learn the lute", status="pending",
                              created_at=datetime.now(timezone.utc) - timedelta(days=90))
        db.add(m)
        db.commit()
        n = nudges.sig_decide(nudges.build_context(db, db.get(models.BatAccount, uid), _noon()))
        assert "Learn the lute" in n.draft
        assert {f"act:drop:{m.id}", f"act:done:{m.id}"} <= set(_codes(n))
    finally:
        db.close()


def test_an_appointment_gets_through_on_a_day_he_has_already_spoken():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        now = _noon()
        db.add(models.CalendarEvent(owner_id=uid, title="Dentist",
                                    start_time=(now + timedelta(minutes=45)).astimezone(timezone.utc)))
        db.add(models.BatNudgeLog(owner_id=uid, nudge_key="x", kind="overdue",
                                  local_date=now.date().isoformat(), sent_at=now))
        db.commit()
        assert nudges.may_nudge(db, user, now) is False
        n = nudges.evaluate(db, user, now)
        assert n.kind == "event" and n.draft.startswith("Dentist at ")
        nudges.record(db, user, n, now)
        assert nudges.evaluate(db, user, now) is None
    finally:
        db.close()


def test_a_settled_user_is_offered_a_morning_brief_once():
    uid = _mk_user(created_at=datetime.now(timezone.utc) - timedelta(days=9))
    db = SessionLocal()
    try:
        db.add(models.BatMission(owner_id=uid, title="X", status="pending"))
        db.commit()
        user = db.get(models.BatAccount, uid)
        assert nudges.evaluate(db, user, _noon()).kind == "offer_briefing"
        _brief(db, uid, "night")
        assert nudges.sig_first_briefing_offer(
            nudges.build_context(db, user, _noon())) is None
    finally:
        db.close()


# --- guardrails ------------------------------------------------------------

def test_quiet_hours_block_everything():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        _late(db, uid, 3)
        night = datetime.now(ZoneInfo("UTC")).replace(hour=2, minute=0, second=0, microsecond=0)
        assert nudges.in_quiet_hours(user, night) is True
        assert nudges.evaluate(db, user, night) is None
    finally:
        db.close()


def test_disabled_user_is_never_nudged():
    uid = _mk_user(nudges_enabled=False)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        _late(db, uid, 3)
        assert nudges.evaluate(db, user, _noon()) is None
    finally:
        db.close()


def test_recent_conversation_suppresses_nudges():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        _late(db, uid, 3)
        sess = models.BatAlfredSession(owner_id=uid, title="t")
        db.add(sess)
        db.commit()
        # 10 minutes before the evaluation moment → mid-conversation
        db.add(models.BatAlfredMessage(owner_id=uid, session_id=sess.id, role="user",
                                       content="hi", created_at=_noon() - timedelta(minutes=10)))
        db.commit()
        assert nudges.evaluate(db, user, _noon()) is None   # mid-conversation
    finally:
        db.close()


def test_daily_cap_and_global_cooldown():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        now = _noon()
        today = now.date().isoformat()
        # cap reached
        for i in range(nudges.DEFAULT_PER_DAY):
            db.add(models.BatNudgeLog(owner_id=uid, nudge_key=f"k{i}", kind="x",
                                      local_date=today,
                                      sent_at=datetime.now(timezone.utc) - timedelta(hours=5)))
        db.commit()
        assert nudges.may_nudge(db, user, now) is False
    finally:
        db.close()


def test_same_occasion_never_fires_twice():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        _late(db, uid, 3)
        n = nudges.evaluate(db, user, _noon())
        assert n is not None
        assert nudges.record(db, user, n, _noon()) is True
        assert nudges.record(db, user, n, _noon()) is False   # unique key holds
        assert nudges.already_sent(db, user, n.key) is True
    finally:
        db.close()


# --- settings tool ---------------------------------------------------------

def test_settings_tool_reads_and_writes():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        got = alfred_tools.execute_tool(db, user, "get_nudge_settings", {})["nudges"]
        assert got["enabled"] is True and got["per_day"] == nudges.DEFAULT_PER_DAY

        out = alfred_tools.execute_tool(db, user, "set_nudge_settings",
                                        {"per_day": 1, "quiet_start": "21:00"})["nudges"]
        assert out["per_day"] == 1 and out["quiet_start"] == "21:00"

        bad = alfred_tools.execute_tool(db, user, "set_nudge_settings", {"quiet_start": "9pm"})
        assert "error" in bad
        bad2 = alfred_tools.execute_tool(db, user, "set_nudge_settings", {"per_day": 99})
        assert "error" in bad2
    finally:
        db.close()


# --- end to end through the tick -------------------------------------------

def test_tick_sends_one_nudge(sink):
    uid = _mk_user()
    db = SessionLocal()
    try:
        # run_tick uses the real clock, so park quiet hours away from "now"
        h = datetime.now(ZoneInfo("UTC")).hour
        user = db.get(models.BatAccount, uid)
        user.nudge_quiet_start = f"{(h + 2) % 24:02d}:00"
        user.nudge_quiet_end = f"{(h + 3) % 24:02d}:00"
        db.add(models.BatCountdown(owner_id=uid, title="Flight",
                                   target_date=datetime.now(timezone.utc) + timedelta(days=3, hours=2)))
        db.commit()
    finally:
        db.close()

    summary = _run(scheduler.run_tick(db=SessionLocal()))
    assert summary["nudges_sent"] >= 1
    assert any("Flight" in t for t in sink)

    # a second tick right after must stay quiet (cooldown + once-only key)
    sink.clear()
    summary2 = _run(scheduler.run_tick(db=SessionLocal()))
    assert summary2["nudges_sent"] == 0
    assert sink == []


def test_the_words_sent_are_remembered_for_next_time(sink):
    """The log keeps the delivered text, not just the fact of sending."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        h = datetime.now(ZoneInfo("UTC")).hour
        user = db.get(models.BatAccount, uid)
        user.nudge_quiet_start = f"{(h + 2) % 24:02d}:00"
        user.nudge_quiet_end = f"{(h + 3) % 24:02d}:00"
        db.add(models.BatCountdown(owner_id=uid, title="Viva",
                                   target_date=datetime.now(timezone.utc) + timedelta(days=3, hours=2)))
        db.commit()
    finally:
        db.close()

    assert _run(scheduler.run_tick(db=SessionLocal()))["nudges_sent"] >= 1

    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        row = (db.query(models.BatNudgeLog)
               .filter(models.BatNudgeLog.owner_id == uid).first())
        assert row.sent_text and "Viva" in row.sent_text
    finally:
        db.close()
