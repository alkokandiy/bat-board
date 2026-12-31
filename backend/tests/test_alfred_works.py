"""Work he is given, done with nobody watching. All names are invented."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from routers import telegram as tg
from services import (alfred_agent, alfred_jobs as jobs, alfred_snapshot, alfred_tools,
                      alfred_worker as worker, briefings, llm_provider, scheduler,
                      telegram_service)
from services.llm_providers.base import LLMResponse, ProviderCapabilities, ToolCall

_n = [0]


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture
def me():
    _n[0] += 1
    db = SessionLocal()
    # The queue is shared by everybody, so each test starts with an empty one.
    db.query(models.BatAlfredJob).delete()
    db.query(models.BatAlfredStanding).delete()
    db.query(models.BatAccount).update({"alfred_overnight": None})
    user = telegram_service.create_telegram_account(db, f"job{_n[0]}")
    user.timezone = "UTC"
    db.commit()
    yield db, user, f"job{_n[0]}"
    db.close()


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(telegram_service, "send_telegram_message",
                        lambda t, c, text, **kw: out.append((c, text, kw.get("reply_markup"))) or True)
    monkeypatch.setattr(telegram_service, "answer_callback_query",
                        lambda t, i, text="", **kw: out.append(("toast", text, None)) or True)
    monkeypatch.setattr(telegram_service, "edit_keyboard", lambda *a, **k: True)
    return out


class Brain:
    def __init__(self, *script):
        self.script, self.seen, self.tools = list(script), [], []

    async def generate(self, messages, tools, system_instruction=None):
        self.seen.append([dict(m) for m in messages])
        self.tools.append({t["name"] for t in tools})
        step = self.script.pop(0)
        if callable(step):
            step = step()
        if isinstance(step, Exception):
            raise step
        return LLMResponse(text=step) if isinstance(step, str) else step

    def capabilities(self, model_name=None):
        return ProviderCapabilities(supports_tool_calling=True)


def _use(monkeypatch, *script):
    brain = Brain(*script)
    monkeypatch.setattr(alfred_agent, "resolve_adapter_for_user", lambda db, u: brain)
    return brain


def _mission(db, user, title="Learn knots", **kw):
    m = models.BatMission(owner_id=user.id, title=title, status="pending", **kw)
    db.add(m)
    db.commit()
    return m


def _clock(monkeypatch, *when):
    """Local time everywhere the worker and the scheduler look."""
    fixed = datetime(*when, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)
    monkeypatch.setattr(worker, "datetime", Clock)
    return fixed


def _tap(chat, data):
    _n[0] += 1
    _run(tg.process_telegram_update({"update_id": 9_000_000 + _n[0], "callback_query": {
        "id": "q", "from": {"id": chat}, "data": data,
        "message": {"message_id": 7, "chat": {"id": chat}}}}, None))


LONG = "Step one. " * 100
DONE = f"DONE: Five knots, easiest first.\n\n{LONG}"


# --- from asking to having ---------------------------------------------------

def test_a_mission_handed_over_comes_back_as_a_note_and_a_message(me, sent, monkeypatch):
    db, user, chat = me
    m = _mission(db, user, notes="for sailing")
    brain = _use(monkeypatch, DONE, DONE)
    job = jobs.start(db, user, mission_id=m.id)
    _run(worker.run())
    db.refresh(job)
    note = db.get(models.BatNote, job.note_id)
    assert (job.status, note.title, note.body) == ("done", "Learn knots", LONG.strip())
    assert "for sailing" in brain.seen[0][1]["content"]
    assert len(sent) == 1 and "Five knots, easiest first." in sent[0][1]
    assert LONG.strip() not in sent[0][1]
    assert f"job:read:{job.id}" in json.dumps(sent[0][2])
    # The work is his. Whether the mission is finished is theirs.
    db.refresh(m)
    assert m.status == "pending"
    _run(worker.run())
    assert len(sent) == 1

    _tap(chat, f"job:read:{job.id}")
    assert LONG.strip() in [s[1] for s in sent]
    db.refresh(job)
    assert job.seen_at is not None


def test_a_short_result_is_simply_the_message(me, sent, monkeypatch):
    db, user, _ = me
    _use(monkeypatch, "DONE: Ready.\n\nDear Sam, see you Monday.", RuntimeError("no second look"))
    job = jobs.start(db, user, title="Note to Sam")
    _run(worker.run())
    assert "Dear Sam, see you Monday." in sent[0][1]
    assert "job:read" not in json.dumps(sent[0][2])
    db.refresh(job)
    assert job.seen_at is not None


def test_the_second_look_may_improve_but_not_gut_it(me, sent, monkeypatch):
    db, user, _ = me
    _use(monkeypatch, DONE, "DONE: Looks good.")
    job = jobs.start(db, user, title="Knots")
    _run(worker.run())
    db.refresh(job)
    assert jobs.result(db, job) == LONG.strip()


@pytest.mark.parametrize("said, status", [
    ("QUESTION: Which boat?", "question"), ("CANNOT: It needs hands.", "declined"),
    ("**DONE:** Here.\n\n## Plan\n**First** this", "done"), ("Just the text, no label", "done")])
def test_what_he_hands_in_is_read_correctly(said, status):
    got = worker.parse(said)
    assert got.status == status and "*" not in got.body and "#" not in got.body


def test_no_answer_is_not_an_answer():
    assert worker.parse("") is None and worker.parse("DONE:") is None


def test_a_question_can_be_answered_and_the_answer_reaches_him(me, sent, monkeypatch):
    db, user, _ = me
    brain = _use(monkeypatch, "QUESTION: Which boat?", DONE, DONE)
    job = jobs.start(db, user, title="Knots")
    _run(worker.run())
    assert "Which boat?" in sent[0][1]
    assert db.query(models.BatNote).filter_by(owner_id=user.id).count() == 0
    alfred_tools.execute_tool(db, user, "start_work", {
        "improve_job_id": job.id, "instructions": "A small dinghy"})
    _run(worker.run())
    assert "A small dinghy" in brain.seen[1][1]["content"]


def test_changing_it_keeps_the_version_they_had(me, sent, monkeypatch):
    db, user, _ = me
    brain = _use(monkeypatch, DONE, DONE, "DONE: Shorter.\n\nTwo knots.", "DONE: Shorter.\n\nTwo knots.")
    first = jobs.start(db, user, title="Knots")
    _run(worker.run())
    second = jobs.revise(db, user, first.id, "only two")
    _run(worker.run())
    db.expire_all()
    assert LONG.strip() in brain.seen[2][1]["content"]
    assert jobs.result(db, first) == LONG.strip() and jobs.result(db, second) == "Two knots."


# --- what he may touch --------------------------------------------------------

def test_nothing_he_reads_can_make_him_change_anything(me, sent, monkeypatch):
    db, user, _ = me
    m = _mission(db, user)
    brain = _use(monkeypatch, LLMResponse(tool_calls=[
        ToolCall("complete_mission", {"mission_id": m.id, "expected_title": m.title}),
        ToolCall("delete_mission", {"mission_id": m.id, "expected_title": m.title}),
        ToolCall("get_finance_overview", {})]), DONE, DONE)
    jobs.start(db, user, title="Knots")
    _run(worker.run())
    results = [x["result"] for x in brain.seen[1] if x["role"] == "tool"]
    assert len(results) == 3 and all("Not available" in r["error"] for r in results)
    db.refresh(m)
    assert m.status == "pending"
    assert db.query(models.BatPendingAlfredAction).filter_by(owner_id=user.id).count() == 0


def test_he_is_offered_only_things_that_read():
    changing = {t["name"] for t in alfred_tools.WRITE_TOOLS + alfred_tools.DESTRUCTIVE_TOOLS}
    # get_lists is filed with the write tools and only reads.
    assert not worker.READS & ((changing - {"get_lists"}) | alfred_tools.FINANCE_TOOL_NAMES)


def test_a_job_that_only_ever_looks_things_up_still_ends(me, sent, monkeypatch):
    db, user, _ = me
    look = LLMResponse(tool_calls=[ToolCall("list_missions", {})])
    brain = _use(monkeypatch, *[look] * (worker.MAX_MODEL_CALLS - 1), DONE, DONE)
    job = jobs.start(db, user, title="Knots")
    _run(worker.run())
    db.refresh(job)
    assert job.status == "done" and brain.tools[worker.MAX_MODEL_CALLS - 1] == set()


# --- when it goes wrong -------------------------------------------------------

def test_a_busy_provider_is_tried_again_later_and_said_once(me, sent, monkeypatch):
    db, user, _ = me
    _use(monkeypatch, *[llm_provider.LLMServiceError("down")] * 3)
    job = jobs.start(db, user, title="Knots")
    for _ in range(3):
        _run(worker.run())
        _run(worker.run())               # not before its time
        db.query(models.BatAlfredJob).update({"run_after": None})
        db.commit()
    db.refresh(job)
    assert (job.status, job.attempts) == ("failed", 3)
    assert len(sent) == 1 and f"job:again:{job.id}" in json.dumps(sent[0][2])


def test_a_job_cut_off_by_a_restart_is_picked_up(me, sent, monkeypatch):
    db, user, _ = me
    _use(monkeypatch, DONE, DONE)
    job = jobs.start(db, user, title="Knots")
    job.status, job.attempts = "running", 1
    job.started_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    _run(worker.run())
    db.refresh(job)
    assert job.status == "running"       # somebody may still be on it
    job.started_at = datetime.now(timezone.utc) - timedelta(minutes=20)
    db.commit()
    _run(worker.run())
    db.query(models.BatAlfredJob).update({"run_after": None})
    db.commit()
    _run(worker.run())
    db.refresh(job)
    assert job.status == "done"


def test_stopping_it_halfway_means_nothing_arrives(me, sent, monkeypatch):
    db, user, _ = me
    job = jobs.start(db, user, title="Knots")

    def stopped_meanwhile():
        other = SessionLocal()
        jobs.stop(other, other.get(models.BatAccount, user.id), job.id)
        other.close()
        return DONE
    _use(monkeypatch, stopped_meanwhile, DONE)
    _run(worker.run())
    db.expire_all()
    assert db.get(models.BatAlfredJob, job.id).status == "stopped"
    assert sent == [] and db.query(models.BatNote).filter_by(owner_id=user.id).count() == 0


def test_two_workers_never_do_the_same_job(me):
    db, user, _ = me
    jobs.start(db, user, title="Knots")
    other = SessionLocal()
    assert worker._claim(db) is not None and worker._claim(other) is None
    other.close()


def test_a_job_taken_between_looking_and_claiming_is_left_alone(me):
    from sqlalchemy import event
    from database import engine
    db, user, _ = me
    jobs.start(db, user, title="Knots")
    taken = []

    def other_server_is_quicker(conn, cursor, statement, params, context, many):
        if statement.startswith("UPDATE bat_alfred_jobs") and not taken:
            taken.append(True)
            other = SessionLocal()
            taken.append(worker._claim(other))
            other.close()
    event.listen(engine, "before_cursor_execute", other_server_is_quicker)
    try:
        mine = worker._claim(db)
    finally:
        event.remove(engine, "before_cursor_execute", other_server_is_quicker)
    assert taken[1] is not None and mine is None


# --- limits and owners --------------------------------------------------------

def test_asking_twice_starts_it_once(me):
    db, user, _ = me
    m = _mission(db, user)
    assert jobs.start(db, user, mission_id=m.id).id == jobs.start(db, user, mission_id=m.id).id
    assert jobs.start(db, user, title="A").id == jobs.start(db, user, title="A").id


def test_there_is_a_limit_for_a_day(me, monkeypatch):
    db, user, _ = me
    monkeypatch.setattr(jobs, "MAX_PER_DAY", 2)
    jobs.start(db, user, title="A")
    jobs.start(db, user, title="B")
    assert "limit" in alfred_tools.execute_tool(db, user, "start_work", {"title": "C"})["error"]


def test_nobody_elses_work_can_be_seen_or_touched(me, client, auth_headers):
    db, user, _ = me
    m = _mission(db, user)
    job = jobs.start(db, user, mission_id=m.id)
    regular = jobs.add_standing(db, user, title="Weekly", instructions="", at="09:00")
    h = auth_headers("work_stranger")
    assert client.get("/api/alfred/work", headers=h).json() == {
        "doing": [], "ready": [], "regular": []}
    assert client.post("/api/alfred/work", headers=h, json={"mission_id": m.id}).status_code == 400
    assert client.post(f"/api/alfred/work/{job.id}/stop", headers=h).status_code == 404
    assert client.post(f"/api/alfred/work/{job.id}/seen", headers=h).status_code == 404
    assert client.post(f"/api/alfred/work/{job.id}/again", headers=h, json={}).status_code == 404
    assert client.delete(f"/api/alfred/work/regular/{regular.id}", headers=h).status_code == 404
    db.refresh(job)
    assert job.status == "queued"


def test_a_stranger_cannot_read_it_in_telegram(me, sent, monkeypatch):
    db, user, chat = me
    _use(monkeypatch, DONE, DONE)
    job = jobs.start(db, user, title="Knots")
    _run(worker.run())
    telegram_service.create_telegram_account(db, f"w{chat}")
    before = len(sent)
    _tap(f"w{chat}", f"job:read:{job.id}")
    assert [s[1] for s in sent[before:]] == ["That note is gone."]


# --- by the clock --------------------------------------------------------------

def test_regular_work_is_done_once_on_its_day(me, sent, monkeypatch):
    db, user, _ = me
    s = jobs.add_standing(db, user, title="Plan the week", instructions="", at="19:00",
                          weekdays="Sun")
    s.created_at = datetime(2027, 1, 1, tzinfo=timezone.utc)
    db.commit()
    _clock(monkeypatch, 2027, 1, 2, 19, 5)      # Saturday
    assert worker.prepare(db) == 0
    _clock(monkeypatch, 2027, 1, 3, 18, 0)      # Sunday, too early
    assert worker.prepare(db) == 0
    _clock(monkeypatch, 2027, 1, 3, 19, 5)
    assert (worker.prepare(db), worker.prepare(db)) == (1, 0)


def test_he_works_at_night_only_when_told_he_may(me, monkeypatch):
    db, user, _ = me
    _mission(db, user)
    _clock(monkeypatch, 2027, 1, 3, 4, 0)
    assert worker.prepare(db) == 0
    alfred_tools.execute_tool(db, user, "set_nudge_settings", {"work_overnight": True})
    assert (worker.prepare(db), worker.prepare(db)) == (1, 0)
    _clock(monkeypatch, 2027, 1, 4, 12, 0)
    assert worker.prepare(db) == 0


def _night(db, user):
    return jobs.enqueue(db, user, title="x", brief="", origin="night", once_key=f"n{_n[0]}")


def test_the_nights_work_is_told_in_the_morning_brief_and_not_twice(me, sent, monkeypatch):
    db, user, _ = me
    m = _mission(db, user)
    db.add(models.BatBriefing(owner_id=user.id, kind="morning", send_time="07:00", enabled=True))
    db.commit()
    _use(monkeypatch, json.dumps({"id": m.id, "work": "a knot guide"}), DONE, DONE)
    job = _night(db, user)
    _clock(monkeypatch, *datetime.now(timezone.utc).replace(hour=8, minute=30).timetuple()[:5])
    _run(worker.run())
    db.refresh(job)
    assert (job.status, job.mission_id) == ("done", m.id) and sent == []

    b = db.query(models.BatBriefing).filter_by(owner_id=user.id).one()
    at = datetime.now(timezone.utc).replace(hour=7, minute=1)
    monkeypatch.setattr(scheduler, "_within_window", lambda *a: True)
    _run(scheduler._fire_briefings(db, user, "c", at, {"briefings_sent": 0, "briefings_failed": 0}))
    assert "While you slept" in sent[0][1] and f"job:read:{job.id}" in json.dumps(sent[0][2])
    _run(worker.run())
    assert len(sent) == 1 and b.enabled


def test_when_nothing_suits_he_says_nothing(me, sent, monkeypatch):
    db, user, _ = me
    _mission(db, user, "Lift the piano")
    for answer in ('{"id": null}', "I would rather not", '{"id": 999999, "work": "x"}'):
        _use(monkeypatch, answer)
        _n[0] += 1
        job = _night(db, user)
        _run(worker.run())
        db.refresh(job)
        assert job.status == "skipped"
    assert sent == []


def test_he_does_not_pick_the_same_mission_two_nights_running(me, monkeypatch):
    db, user, _ = me
    m = _mission(db, user)
    jobs.enqueue(db, user, title="old", brief="", origin="night", mission_id=m.id)
    brain = _use(monkeypatch)
    assert _run(worker._pick(db, user, _night(db, user), brain)) is False
    assert brain.seen == []


# --- in conversation and on the web --------------------------------------------

def test_he_knows_what_he_is_working_on(me, monkeypatch):
    db, user, _ = me
    job = jobs.start(db, user, title="Knots")
    assert f"Knots: being done now (job {job.id})" in alfred_snapshot.build(db, user)
    out = alfred_tools.execute_tool(db, user, "start_work", {
        "title": "Plan the week", "at": "19:00", "weekdays": "sunday"})
    assert out == {"regular_job": "Plan the week", "days": "Sun", "at": "19:00"}
    listed = alfred_tools.execute_tool(db, user, "list_work", {})
    assert listed["doing"][0]["title"] == "Knots" and listed["regular"][0]["days"] == "Sun"
    assert "stopped" in alfred_tools.execute_tool(
        db, user, "stop_work", {"regular_id": listed["regular"][0]["regular_id"]})
    assert "error" in alfred_tools.execute_tool(db, user, "stop_work", {"job_id": 0})


def test_you_do_it_from_a_button(me, sent):
    db, user, chat = me
    m = _mission(db, user)
    _tap(chat, f"job:do:{m.id}")
    assert jobs.active(db, user)[0].mission_id == m.id
    assert sent[0][0] == "toast" and sent[0][1].startswith("On it")


def test_his_question_can_be_answered_on_the_web(client, auth_headers, monkeypatch):
    monkeypatch.setattr(worker, "run", lambda: None)
    h = auth_headers("work_answers")
    db = SessionLocal()
    user = db.query(models.BatAccount).filter_by(username="work_answers").first()
    job = jobs.start(db, user, title="Bike trip", instructions="two days")
    url = f"/api/alfred/work/{job.id}/again"
    assert client.post(url, headers=h, json={"said": "x"}).status_code == 400   # still going
    db.query(models.BatAlfredJob).filter_by(id=job.id).update({"status": "running"})
    db.commit()
    worker._hand_in(db, job.id, worker.Outcome("question", "How far?", ""))
    assert client.post(url, headers=h, json={"said": "40 km"}).status_code == 200
    board = client.get("/api/alfred/work", headers=h).json()
    assert board["ready"] == [] and len(board["doing"]) == 1
    db.expire_all()
    brief = jobs.active(db, user)[0].brief
    assert "two days" in brief and "40 km" in brief
    db.close()


def test_the_web_can_hand_over_and_put_away(client, auth_headers, monkeypatch):
    monkeypatch.setattr(worker, "run", lambda: None)
    h = auth_headers("work_web")
    db = SessionLocal()
    user = db.query(models.BatAccount).filter_by(username="work_web").first()
    m = _mission(db, user)
    got = client.post("/api/alfred/work", headers=h, json={"mission_id": m.id}).json()
    assert client.get("/api/alfred/work", headers=h).json()["doing"][0]["title"] == "Learn knots"
    db.query(models.BatAlfredJob).filter_by(id=got["id"]).update({"status": "running"})
    db.commit()
    worker._hand_in(db, got["id"], worker.Outcome("done", "Five knots.", LONG))
    ready = client.get("/api/alfred/work", headers=h).json()["ready"]
    assert ready[0]["note_id"] and ready[0]["summary"] == "Five knots."
    client.post(f"/api/alfred/work/{got['id']}/seen", headers=h)
    assert client.get("/api/alfred/work", headers=h).json()["ready"] == []
    assert client.put("/api/alfred/settings", headers=h,
                      json={"works_overnight": True}).json()["works_overnight"] is True
    db.query(models.BatAccount).update({"alfred_overnight": None})
    db.commit()
    db.close()
