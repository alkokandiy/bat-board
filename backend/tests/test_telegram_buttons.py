"""A tap does the thing, says so, and turns into its own undo."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from routers import telegram as tg
from services import telegram_service

_n = [0]


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture
def wire(monkeypatch):
    out = {"sent": [], "toast": [], "edits": []}
    monkeypatch.setattr(telegram_service, "send_telegram_message",
                        lambda t, c, text, **kw: out["sent"].append((text, kw)) or True)
    monkeypatch.setattr(telegram_service, "answer_callback_query",
                        lambda t, i, text="", **kw: out["toast"].append(text) or True)
    monkeypatch.setattr(telegram_service, "edit_keyboard",
                        lambda t, c, m, markup, **kw: out["edits"].append(markup) or True)
    return out


@pytest.fixture
def me():
    _n[0] += 1
    db = SessionLocal()
    user = telegram_service.create_telegram_account(db, f"btn{_n[0]}")
    yield db, user, f"btn{_n[0]}"
    db.close()


def _tap(chat, data, keyboard, sent=None):
    _n[0] += 1
    _run(tg.process_telegram_update({"update_id": 5_000_000 + _n[0], "callback_query": {
        "id": "q", "from": {"id": chat}, "data": data,
        "message": {"message_id": 7, "chat": {"id": chat},
                    "date": int((sent or datetime.now(timezone.utc)).timestamp()),
                    "reply_markup": {"inline_keyboard": keyboard}}}}, None))


def _mission(db, user, days=-1):
    m = models.BatMission(owner_id=user.id, title="Return the lamp", status="pending",
                          due_date=datetime.now(timezone.utc) + timedelta(days=days))
    db.add(m)
    db.commit()
    return m


def test_done_then_undo_restores_the_row(me, wire):
    db, user, chat = me
    m = _mission(db, user)
    row = [{"text": "✓ 1", "callback_data": f"act:done:{m.id}"}]
    other = [{"text": "x", "callback_data": "act:done:0"}]
    _tap(chat, f"act:done:{m.id}", [row, other])
    db.refresh(m)
    assert m.status == "completed" and wire["toast"] == ["Done."]
    swapped = wire["edits"][-1]["inline_keyboard"]
    assert swapped[0][0]["callback_data"].startswith("undo:") and swapped[1] == other

    _tap(chat, swapped[0][0]["callback_data"], swapped)
    db.refresh(m)
    assert m.status == "pending"
    assert wire["edits"][-1]["inline_keyboard"] == [row, other]


def test_somebody_elses_mission_does_not_move(me, wire):
    db, user, chat = me
    stranger = telegram_service.create_telegram_account(db, f"other{chat}")
    m = _mission(db, stranger)
    _tap(chat, f"act:done:{m.id}", [])
    db.refresh(m)
    assert m.status == "pending" and wire["edits"] == []


def test_a_tap_after_midnight_counts_for_the_night_before(me, wire):
    db, user, chat = me
    h = models.BatHabit(owner_id=user.id, name="Stretch", frequency="daily")
    db.add(h)
    db.commit()
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    from services import alfred_actions
    from services.timezones import local_date, user_tz
    _tap(chat, f"act:tick:{h.id}", [], sent=yesterday)
    db.expire_all()
    assert alfred_actions._ticked_on(
        db, user, h.id, local_date(yesterday, user_tz(user)).isoformat())


def test_an_old_message_does_not_tick_today(me, wire):
    db, user, chat = me
    h = models.BatHabit(owner_id=user.id, name="Stretch", frequency="daily")
    db.add(h)
    db.commit()
    _tap(chat, f"act:tick:{h.id}", [], sent=datetime.now(timezone.utc) - timedelta(days=4))
    assert "days old" in wire["toast"][0]
    assert db.query(models.HabitCompletionLog).filter_by(habit_id=h.id).count() == 0


def test_sort_then_always(me, wire):
    db, user, chat = me
    _mission(db, user), _mission(db, user, -2)
    _tap(chat, "srt:go", [[{"text": "s", "callback_data": "srt:go"}]])
    text, kw = wire["sent"][-1]
    assert text.count("Moved Return the lamp") == 2
    db.refresh(user)
    assert not user.alfred_acts
    _tap(chat, "srt:always", kw["reply_markup"]["inline_keyboard"])
    db.refresh(user)
    assert user.alfred_acts is True


def test_nonsense_is_answered_and_changes_nothing(me, wire):
    _, _, chat = me
    for data in ("act:done:abc", "act:explode:1", "undo:x", "srt:what"):
        _tap(chat, data, [])
    assert len(wire["toast"]) == 4 and wire["edits"] == []


def test_today_needs_no_model(me, wire, monkeypatch):
    db, user, chat = me
    _mission(db, user)
    monkeypatch.setattr(tg.alfred_agent, "run_turn", None)
    _n[0] += 1
    _run(tg.process_telegram_update({"update_id": 5_000_000 + _n[0], "message": {
        "message_id": 1, "chat": {"id": chat}, "text": "/today"}}, None))
    assert "Return the lamp" in wire["sent"][-1][0]
