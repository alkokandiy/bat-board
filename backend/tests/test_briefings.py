"""Phase F: proactive briefings & reminders.

Covers the pure scheduling logic (windows, recurrence), the exactly-once tick,
content building (named items, buttons, section toggles),
news parsing/degradation, the config service validation, and the cron endpoint
guard. Delivery is stubbed — no real Telegram or provider calls.
"""

import asyncio
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

import models
from database import SessionLocal
from services import briefings, briefing_service, scheduler

_uid = [700000]


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _chat_of(uid):
    db = SessionLocal()
    try:
        row = (db.query(models.BatPersonalAccessToken)
               .filter_by(owner_id=uid, revoked=False).first())
        return row.telegram_chat_id if row else None
    finally:
        db.close()


def _mine(sink, uid):
    """Only the messages sent to THIS test's user. run_tick serves every linked
    account, so a shared sink also catches other tests' users."""
    cid = _chat_of(uid)
    return [text for (chat_id, text) in sink if chat_id == cid]


def _mk_user(tz="UTC", linked=True):
    _uid[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"brief{_uid[0]}", hashed_password="x",
                              timezone=tz, alfred_address="Master Wayne",
                              # these tests aren't about proactive check-ins
                              nudges_enabled=False)
        db.add(u)
        db.commit()
        db.refresh(u)
        if linked:
            db.add(models.BatPersonalAccessToken(
                owner_id=u.id, token_hash=f"h{_uid[0]}", telegram_chat_id=str(9000 + _uid[0])))
            db.commit()
        return u.id
    finally:
        db.close()


def _now_hhmm(tz, offset_minutes=0):
    return (datetime.now(ZoneInfo(tz)) + timedelta(minutes=offset_minutes)).strftime("%H:%M")


@pytest.fixture
def sink(monkeypatch):
    """Capture outbound Telegram messages instead of sending them."""
    sent = []
    monkeypatch.setattr(scheduler.telegram_service, "send_telegram_message",
                        lambda token, chat_id, text, **kw: (sent.append((chat_id, text)) or True))
    monkeypatch.setattr(scheduler, "get_settings", lambda: type("S", (), {"telegram_bot_token": "t"})())
    return sent


# --- pure window / recurrence logic ----------------------------------------

def test_within_window_fires_on_time_and_skips_late():
    base = datetime(2026, 1, 5, 7, 0, tzinfo=ZoneInfo("UTC"))  # Monday 07:00
    assert scheduler._within_window(base, time(7, 0)) is True
    assert scheduler._within_window(base + timedelta(minutes=59), time(7, 0)) is True
    assert scheduler._within_window(base + timedelta(hours=2, minutes=59), time(7, 0)) is True
    # more than 3h late → skip (no stale morning brief at noon)
    assert scheduler._within_window(base + timedelta(hours=3, minutes=1), time(7, 0)) is False
    # before the scheduled minute → not yet
    assert scheduler._within_window(base - timedelta(minutes=1), time(7, 0)) is False


def test_reminder_recurrence_matching():
    monday = datetime(2026, 1, 5, 8, 0, tzinfo=ZoneInfo("UTC"))  # weekday()==0

    daily = models.BatReminder(recurrence="daily", send_time="08:00", message="m")
    assert scheduler._reminder_due_today(daily, monday)

    wk = models.BatReminder(recurrence="weekly", send_time="08:00", weekdays="0,3", message="m")
    assert scheduler._reminder_due_today(wk, monday)
    assert not scheduler._reminder_due_today(wk, monday + timedelta(days=1))  # Tuesday

    mo = models.BatReminder(recurrence="monthly", send_time="08:00", day_of_month=5, message="m")
    assert scheduler._reminder_due_today(mo, monday)
    assert not scheduler._reminder_due_today(mo, monday + timedelta(days=1))

    once = models.BatReminder(recurrence="once", send_time="08:00", run_date="2026-01-05", message="m")
    assert scheduler._reminder_due_today(once, monday)
    assert not scheduler._reminder_due_today(once, monday + timedelta(days=1))


def test_monthly_clamps_to_month_end():
    # day_of_month=31 should fire on 28 Feb (non-leap 2026)
    feb28 = datetime(2026, 2, 28, 9, 0, tzinfo=ZoneInfo("UTC"))
    r = models.BatReminder(recurrence="monthly", send_time="09:00", day_of_month=31, message="m")
    assert scheduler._reminder_due_today(r, feb28)


# --- exactly-once tick (integration) ---------------------------------------

def test_briefing_fires_once_then_dedupes(sink):
    uid = _mk_user(tz="UTC")
    db = SessionLocal()
    try:
        briefing_service.upsert_briefing(db, db.get(models.BatAccount, uid),
                                         kind="morning", send_time=_now_hhmm("UTC"))
    finally:
        db.close()

    db = SessionLocal()
    try:
        s1 = _run(scheduler.run_tick(db))
    finally:
        db.close()
    assert s1["briefings_sent"] == 1
    assert len(_mine(sink, uid)) == 1

    db = SessionLocal()
    try:
        s2 = _run(scheduler.run_tick(db))
    finally:
        db.close()
    assert s2["briefings_sent"] == 0  # already logged today
    assert len(_mine(sink, uid)) == 1


def test_disabled_briefing_does_not_fire(sink):
    uid = _mk_user(tz="UTC")
    db = SessionLocal()
    try:
        briefing_service.upsert_briefing(db, db.get(models.BatAccount, uid),
                                         kind="morning", enabled=False, send_time=_now_hhmm("UTC"))
    finally:
        db.close()
    db = SessionLocal()
    try:
        s = _run(scheduler.run_tick(db))
    finally:
        db.close()
    assert s["briefings_sent"] == 0
    assert _mine(sink, uid) == []


def test_user_without_telegram_is_skipped(sink):
    uid = _mk_user(tz="UTC", linked=False)
    db = SessionLocal()
    try:
        briefing_service.upsert_briefing(db, db.get(models.BatAccount, uid),
                                         kind="morning", send_time=_now_hhmm("UTC"))
    finally:
        db.close()
    db = SessionLocal()
    try:
        s = _run(scheduler.run_tick(db))
    finally:
        db.close()
    assert _mine(sink, uid) == []


def test_future_briefing_not_yet_due(sink):
    uid = _mk_user(tz="UTC")
    db = SessionLocal()
    try:
        briefing_service.upsert_briefing(db, db.get(models.BatAccount, uid),
                                         kind="night", send_time=_now_hhmm("UTC", offset_minutes=90))
    finally:
        db.close()
    db = SessionLocal()
    try:
        _run(scheduler.run_tick(db))
    finally:
        db.close()
    assert _mine(sink, uid) == []


def test_once_reminder_disables_after_firing(sink):
    uid = _mk_user(tz="UTC")
    today = datetime.now(ZoneInfo("UTC")).date().isoformat()
    db = SessionLocal()
    try:
        r = briefing_service.create_reminder(db, db.get(models.BatAccount, uid),
                                             message="take pill", recurrence="once",
                                             send_time=_now_hhmm("UTC"), run_date=today)
        rid = r.id
    finally:
        db.close()
    db = SessionLocal()
    try:
        s = _run(scheduler.run_tick(db))
    finally:
        db.close()
    assert s["reminders_sent"] == 1
    db = SessionLocal()
    try:
        assert db.get(models.BatReminder, rid).enabled is False
    finally:
        db.close()


def test_daily_reminder_fires_in_the_persons_own_words(sink):
    uid = _mk_user(tz="UTC")
    db = SessionLocal()
    try:
        briefing_service.create_reminder(db, db.get(models.BatAccount, uid),
                                         message="drink water", recurrence="daily",
                                         send_time=_now_hhmm("UTC"))
    finally:
        db.close()
    db = SessionLocal()
    try:
        _run(scheduler.run_tick(db))
    finally:
        db.close()
    mine = _mine(sink, uid)
    assert len(mine) == 1
    assert mine[0].endswith("drink water")


# --- content ---------------------------------------------------------------

def _brief(db, uid, kind="morning", **kw):
    user = db.get(models.BatAccount, uid)
    b = briefing_service.upsert_briefing(db, user, kind=kind, send_time="07:00", **kw)
    return _run(briefings.build_briefing(db, user, b))


def _codes(brief):
    rows = (brief.keyboard or {}).get("inline_keyboard", [])
    return [b["callback_data"] for row in rows for b in row]


def _late(db, uid, title, days=2, **kw):
    now = datetime.now(ZoneInfo("UTC"))
    m = models.BatMission(owner_id=uid, title=title, status=kw.pop("status", "pending"),
                          due_date=datetime(now.year, now.month, now.day)
                          - timedelta(days=days), **kw)
    db.add(m)
    db.commit()
    return m


def test_the_morning_names_things_and_puts_a_button_under_each():
    uid = _mk_user()
    db = SessionLocal()
    try:
        habit = models.BatHabit(owner_id=uid, name="Meditate", frequency="daily")
        db.add(habit)
        m = _late(db, uid, "Return the lamp", 2)
        brief = _brief(db, uid)
        assert "1. Return the lamp (2 days late)" in brief.text
        assert "Meditate" in brief.text
        assert f"act:done:{m.id}" in _codes(brief)
        assert f"act:tick:{habit.id}" in _codes(brief)
        assert "*" not in brief.text
    finally:
        db.close()


def test_a_dropped_mission_is_never_called_late():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _late(db, uid, "Abandoned plan", is_dismissed=True)
        for kind in ("morning", "night"):
            assert "Abandoned plan" not in _brief(db, uid, kind).text
    finally:
        db.close()


def test_section_toggle_removes_content():
    uid = _mk_user()
    db = SessionLocal()
    try:
        db.add(models.BatHabit(owner_id=uid, name="Pushups", frequency="daily"))
        _late(db, uid, "Return the lamp")
        brief = _brief(db, uid, include_habits=False, include_missions=False)
        assert "Pushups" not in brief.text and "lamp" not in brief.text
        assert brief.keyboard is None
    finally:
        db.close()


def test_he_reports_what_he_moved_with_an_undo():
    uid = _mk_user()
    db = SessionLocal()
    try:
        db.get(models.BatAccount, uid).alfred_acts = True
        _late(db, uid, "Return the lamp")
        brief = _brief(db, uid)
        assert "Moved Return the lamp to today." in brief.text
        assert any(c.startswith("undo:") for c in _codes(brief))
    finally:
        db.close()


def test_asking_for_today_moves_nothing():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        user.alfred_acts = True
        m = _late(db, uid, "Return the lamp")
        was = m.due_date
        briefings.day_brief(db, user)
        db.refresh(m)
        assert m.due_date == was
    finally:
        db.close()


def test_the_night_brief_says_what_got_done():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _late(db, uid, "Finished thing", 0, status="completed",
              completed_at=datetime.now(ZoneInfo("UTC")).replace(tzinfo=None))
        assert "1 done" in _brief(db, uid, "night").text
    finally:
        db.close()


def test_every_code_fits_in_what_telegram_allows():
    uid = _mk_user()
    db = SessionLocal()
    try:
        for i in range(9):
            _late(db, uid, "A very long title that goes on and on " * 3)
            db.add(models.BatHabit(owner_id=uid, name="Habit " * 12, frequency="daily"))
        db.commit()
        assert all(len(c.encode()) <= 64 for c in _codes(_brief(db, uid)))
    finally:
        db.close()


# --- news ------------------------------------------------------------------

_SAMPLE_RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Anthropic releases a new model - The Verge</title></item>
<item><title>UN summit on cyber defense concludes - Reuters</title></item>
<item><title>Third story - BBC</title></item>
<item><title>Fourth story - AP</title></item>
</channel></rss>"""


def test_parse_rss_limits_and_splits_the_publisher():
    found = briefings._parse_rss(_SAMPLE_RSS, 3)
    assert len(found) == 3
    assert found[0].title == "Anthropic releases a new model"
    assert found[0].publisher == "The Verge"


def test_parse_rss_handles_garbage():
    assert briefings._parse_rss("not xml <<<", 3) == []


def _h(title, link="https://example.com/a"):
    return briefings.Headline(title, "Paper", link)


def test_three_headlines_in_all_and_never_one_story_twice():
    news = {"ai": [_h("Regulator fines chatbot maker over privacy"), _h("Second model story")],
            "security": [_h("Chatbot maker fined over privacy by regulator"),
                         _h("Hospital network restored"), _h("Password rules change")]}
    picked = [h.title for h in briefings.pick_headlines(news)]
    assert len(picked) == briefings.MAX_HEADLINES
    assert "Chatbot maker fined over privacy by regulator" not in picked


def test_only_a_web_link_becomes_a_link():
    xml = ("<rss><channel><item><title>A - B</title><link>javascript:alert(1)</link>"
           "</item></channel></rss>")
    assert briefings._parse_rss(xml, 1)[0].link == ""


def test_fetch_news_degrades_on_http_error(monkeypatch):
    briefings._news_cache.clear()

    class FakeClient:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url): raise httpx.ConnectError("boom")

    monkeypatch.setattr(briefings.httpx, "AsyncClient", lambda **kw: FakeClient())
    out = _run(briefings.fetch_news(["AI"]))
    assert out == {"AI": []}


def test_fetch_news_parses_and_caches(monkeypatch):
    briefings._news_cache.clear()
    calls = [0]

    class FakeResp:
        text = _SAMPLE_RSS
        def raise_for_status(self): pass

    class FakeClient:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url):
            calls[0] += 1
            return FakeResp()

    monkeypatch.setattr(briefings.httpx, "AsyncClient", lambda **kw: FakeClient())
    out1 = _run(briefings.fetch_news(["cybersecurity"]))
    out2 = _run(briefings.fetch_news(["cybersecurity"]))  # served from cache
    assert len(out1["cybersecurity"]) == 4
    assert out2 == out1
    assert calls[0] == 1  # second call hit the cache


# --- config service validation ---------------------------------------------

def test_briefing_validation():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        with pytest.raises(ValueError):
            briefing_service.upsert_briefing(db, user, kind="noon", send_time="07:00")
        with pytest.raises(ValueError):
            briefing_service.upsert_briefing(db, user, kind="morning", send_time="25:00")
        with pytest.raises(ValueError):  # news on, no topics
            briefing_service.upsert_briefing(db, user, kind="morning",
                                             send_time="07:00", include_news=True)
        b = briefing_service.upsert_briefing(db, user, kind="morning", send_time="07:00",
                                             include_news=True, news_topics="AI, defense")
        assert b.include_news and b.news_topics == "AI, defense"
    finally:
        db.close()


def test_reminder_validation_and_weekday_normalization():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        with pytest.raises(ValueError):
            briefing_service.create_reminder(db, user, message="x", recurrence="weekly",
                                             send_time="09:00")  # no weekdays
        r = briefing_service.create_reminder(db, user, message="gym", recurrence="weekly",
                                             send_time="09:00", weekdays="Mon, Thursday, 0")
        assert r.weekdays == "0,3"
        with pytest.raises(ValueError):
            briefing_service.create_reminder(db, user, message="x", recurrence="monthly",
                                             send_time="09:00", day_of_month=40)
        with pytest.raises(ValueError):
            briefing_service.create_reminder(db, user, message="x", recurrence="once",
                                             send_time="09:00")  # no run_date
    finally:
        db.close()


def test_upsert_briefing_updates_in_place():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        briefing_service.upsert_briefing(db, user, kind="morning", send_time="07:00")
        briefing_service.upsert_briefing(db, user, kind="morning", send_time="08:30")
        rows = briefing_service.list_briefings(db, user)
        assert len(rows) == 1 and rows[0].send_time == "08:30"
    finally:
        db.close()


# --- cron endpoint guard ----------------------------------------------------

def test_cron_requires_configured_secret(client, monkeypatch):
    # By default CRON_SECRET is unset in tests → 503 (feature dormant).
    r = client.post("/api/internal/cron/tick")
    assert r.status_code == 503


def test_cron_rejects_wrong_secret(client, monkeypatch):
    from routers import cron
    monkeypatch.setattr(cron, "get_settings",
                        lambda: type("S", (), {"cron_secret": "right-secret"})())
    assert client.post("/api/internal/cron/tick",
                       headers={"X-Cron-Secret": "wrong"}).status_code == 401
    assert client.post("/api/internal/cron/tick").status_code == 401


def test_cron_accepts_correct_secret(client, monkeypatch):
    from routers import cron
    monkeypatch.setattr(cron, "get_settings",
                        lambda: type("S", (), {"cron_secret": "right-secret"})())

    async def fake_tick(db, adapter_for=None):
        return {"users": 0, "briefings_sent": 0, "briefings_failed": 0,
                "reminders_sent": 0, "reminders_failed": 0}

    monkeypatch.setattr(cron.scheduler, "run_tick", fake_tick)
    r = client.post("/api/internal/cron/tick", headers={"X-Cron-Secret": "right-secret"})
    assert r.status_code == 200 and r.json()["ok"] is True


# --- nothing between the facts and the reader -------------------------------

def test_a_headline_arrives_exactly_as_published(monkeypatch):
    """A shortened headline becomes a claim no outlet made."""
    title = "Anthropic breaches trigger White House reporting rules"

    async def fake_fetch(topics):
        return {"AI": [briefings.Headline(title, "Reuters", "https://example.com/x")]}

    monkeypatch.setattr(briefings, "fetch_news", fake_fetch)
    uid = _mk_user()
    db = SessionLocal()
    try:
        text = _brief(db, uid, include_news=True, news_topics="AI").text
    finally:
        db.close()
    assert f"[{title}](https://example.com/x) (Reuters)" in text


# --- news worth reading ----------------------------------------------------

def test_video_and_filler_headlines_are_dropped():
    """A "Video:" headline in a text briefing is noise — nothing to read."""
    assert not briefings._is_worth_reporting(
        "Video: Why A.I. Has This Mathematician in Tears - The New York Times")
    assert not briefings._is_worth_reporting("Watch: the whole thing - BBC")
    assert not briefings._is_worth_reporting("Podcast: the week in tech - Verge")
    assert not briefings._is_worth_reporting(
        "Cybersecurity research at UH Manoa earns national recognition - UH System")
    assert not briefings._is_worth_reporting(
        "Comcast Cybersecurity Experts Recognized with Industry Awards - Comcast")


def test_real_headlines_survive_the_filter():
    for good in (
        "AI is steamrolling through math. Why does that matter? - WBUR",
        "Lawmakers look to close cybersecurity gaps - WLBT",
        "Anthropic breaches trigger White House reporting rules - Reuters",
    ):
        assert briefings._is_worth_reporting(good), good


def test_the_filter_runs_inside_the_rss_parse():
    xml = """<rss><channel>
      <item><title>Video: a clip - NYT</title></item>
      <item><title>Lawmakers look to close cybersecurity gaps - WLBT</title></item>
    </channel></rss>"""
    found = briefings._parse_rss(xml, 5)
    assert [h.title for h in found] == ["Lawmakers look to close cybersecurity gaps"]
