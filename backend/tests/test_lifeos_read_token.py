"""A token that can only read, and one endpoint that accepts it.

The security claim being tested is structural, not a list: every other
authenticated route resolves its user through `get_current_user`, which
decodes a JWT, so a `bbpat_` string fails there before route code runs. The
sweep below proves that against the application's OWN route table rather than
against a hand-written list of routes — a list goes stale the first time
somebody adds an endpoint, which is exactly when it matters.
"""

from datetime import datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from services import pat_service

_n = [883000]


def _user(tz="Asia/Tashkent"):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"pat{_n[0]}", hashed_password="x", timezone=tz)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _mint(uid, name="Life OS", expires_at=None):
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        _, raw = pat_service.create_read_token(db, user, name, expires_at)
        return raw
    finally:
        db.close()


def _bearer(raw):
    return {"Authorization": f"Bearer {raw}"}


# --- what the token can do -------------------------------------------------

class TestTheTokenReads:
    def test_it_opens_the_summary(self, client, auth_headers):
        uid = _user()
        raw = _mint(uid)
        r = client.get("/api/lifeos/summary", headers=_bearer(raw))
        assert r.status_code == 200, r.text

    def test_a_normal_login_opens_it_too(self, client, auth_headers):
        h = auth_headers("pat_jwt_reader")
        assert client.get("/api/lifeos/summary", headers=h).status_code == 200

    def test_it_is_the_right_users_board(self, client, auth_headers):
        mine, theirs = _user(), _user()
        db = SessionLocal()
        try:
            db.add(models.BatMission(owner_id=theirs, title="Not yours", status="pending"))
            db.add(models.BatMission(owner_id=mine, title="Mine", status="pending"))
            db.commit()
        finally:
            db.close()

        out = client.get("/api/lifeos/summary", headers=_bearer(_mint(mine))).json()
        titles = [m["title"] for m in out["missions"]]
        assert "Mine" in titles
        assert "Not yours" not in titles


# --- what the token cannot do ----------------------------------------------

class TestTheTokenCannotWrite:
    def test_it_is_refused_on_every_write_route_in_the_application(self, client):
        """Swept from the app's own route table, so a route added later is
        covered without anybody remembering to add it here."""
        from main import app

        import re

        raw = _mint(_user())
        checked = 0
        for route in app.routes:
            path = getattr(route, "path", "")
            methods = getattr(route, "methods", set()) or set()
            writes = methods & {"POST", "PUT", "PATCH", "DELETE"}
            if not writes:
                continue
            # Parameterised routes are the majority and must be swept too — a
            # DELETE /api/missions/{id} is exactly the call that must fail.
            # The id never has to exist: auth is resolved before the handler,
            # so a live token would 404 and a refused one 401.
            path = re.sub(r"\{[^}]+\}", "1", path)
            # Unauthenticated-by-design entry points: logging in, registering,
            # the Telegram webhook (guarded by its own secret) and the cron
            # tick (guarded by X-Cron-Secret). None take a bearer at all.
            if path.startswith(("/api/auth", "/api/telegram/webhook",
                                "/api/internal/cron")):
                continue
            for method in sorted(writes):
                r = client.request(method, path, headers=_bearer(raw), json={})
                assert r.status_code in (401, 403), (
                    f"{method} {path} answered {r.status_code} to a READ-ONLY "
                    f"token — it must be 401/403")
                checked += 1
        # A canary on the FILTER, not a target: every eligible route is swept
        # above, and this only catches a change that makes the loop match
        # nothing. 21 at the time of writing.
        assert checked >= 20, f"only swept {checked} write routes; the sweep is broken"

    def test_it_cannot_mint_another_token(self, client):
        raw = _mint(_user())
        r = client.post("/api/account/tokens", headers=_bearer(raw), json={"name": "more"})
        assert r.status_code in (401, 403)

    def test_it_cannot_list_or_revoke_tokens(self, client):
        raw = _mint(_user())
        assert client.get("/api/account/tokens", headers=_bearer(raw)).status_code in (401, 403)
        assert client.delete("/api/account/tokens/1", headers=_bearer(raw)).status_code in (401, 403)

    def test_it_cannot_read_anything_else_either(self, client):
        """Not only writes. The token opens one endpoint, not the API."""
        raw = _mint(_user())
        for path in ("/api/missions", "/api/habits", "/api/notes",
                     "/api/account", "/api/finance/accounts", "/api/finance/settings"):
            r = client.get(path, headers=_bearer(raw))
            assert r.status_code in (401, 403), f"GET {path} answered {r.status_code}"

    def test_the_summary_never_carries_money(self, client):
        """Finance is excluded on purpose: a file on a laptop is not the right
        key for somebody's ledger."""
        uid = _user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            from services import finance_service
            cash = finance_service.create_account(db, user, "Cash", "cash", "UZS")
            cat = finance_service.create_category(db, user, "Food", "expense")
            finance_service.create_transaction(
                db, user, "expense", 123456, datetime.now(timezone.utc).date(),
                from_account=cash.id, category=cat.id, note="SECRETSPEND")
        finally:
            db.close()

        body = client.get("/api/lifeos/summary", headers=_bearer(_mint(uid))).text
        assert "SECRETSPEND" not in body
        assert "123456" not in body
        for key in ("finance", "accounts", "transactions", "balance"):
            assert key not in body.lower()


# --- the lifecycle ---------------------------------------------------------

class TestLifecycle:
    def test_the_plaintext_is_returned_once_and_never_stored(self, client, auth_headers):
        h = auth_headers("pat_once")
        created = client.post("/api/account/tokens", headers=h, json={"name": "Life OS"})
        assert created.status_code == 201, created.text
        raw = created.json()["token"]
        assert raw.startswith("bbpat_")
        assert len(raw) > 40

        # Listing it again never includes the secret.
        listed = client.get("/api/account/tokens", headers=h).json()
        assert all("token" not in t for t in listed)
        assert listed[0]["token_prefix"] and listed[0]["token_prefix"] in raw
        assert listed[0]["token_prefix"] != raw

        db = SessionLocal()
        try:
            rows = db.query(models.BatPersonalAccessToken).filter(
                models.BatPersonalAccessToken.scope == "read").all()
            assert all(r.token_hash != raw for r in rows)
        finally:
            db.close()

    def test_a_revoked_token_stops_working_at_once(self, client, auth_headers):
        h = auth_headers("pat_revoke")
        created = client.post("/api/account/tokens", headers=h, json={"name": "Laptop"}).json()
        raw = created["token"]
        assert client.get("/api/lifeos/summary", headers=_bearer(raw)).status_code == 200

        assert client.delete(f"/api/account/tokens/{created['id']}", headers=h).status_code == 204
        assert client.get("/api/lifeos/summary", headers=_bearer(raw)).status_code == 401

    def test_a_revoked_token_is_still_listed_so_it_can_be_accounted_for(self, client, auth_headers):
        h = auth_headers("pat_revoke_listed")
        created = client.post("/api/account/tokens", headers=h, json={"name": "Lost"}).json()
        client.delete(f"/api/account/tokens/{created['id']}", headers=h)
        listed = client.get("/api/account/tokens", headers=h).json()
        assert any(t["id"] == created["id"] and t["revoked"] for t in listed)

    def test_an_expired_token_is_refused(self, client):
        uid = _user()
        raw = _mint(uid, expires_at=datetime.now(timezone.utc) + timedelta(seconds=1))
        db = SessionLocal()
        try:
            # Move its expiry into the past rather than sleeping.
            pat = db.query(models.BatPersonalAccessToken).filter(
                models.BatPersonalAccessToken.token_hash == pat_service.hash_token(raw)).first()
            pat.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
            db.commit()
        finally:
            db.close()
        assert client.get("/api/lifeos/summary", headers=_bearer(raw)).status_code == 401

    def test_an_expiry_in_the_past_is_refused_at_creation(self, client, auth_headers):
        h = auth_headers("pat_past_expiry")
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        r = client.post("/api/account/tokens", headers=h, json={"name": "x", "expires_at": past})
        assert r.status_code == 400

    def test_a_made_up_token_is_refused(self, client):
        for fake in ("bbpat_totallymadeup", "bbpat_", "not-a-token", ""):
            r = client.get("/api/lifeos/summary", headers=_bearer(fake))
            assert r.status_code == 401, fake

    def test_one_persons_token_cannot_be_revoked_by_another(self, client, auth_headers):
        mine = auth_headers("pat_owner_a")
        theirs = auth_headers("pat_owner_b")
        created = client.post("/api/account/tokens", headers=theirs, json={"name": "Theirs"}).json()
        assert client.delete(f"/api/account/tokens/{created['id']}", headers=mine).status_code == 404
        # And it still works for its owner.
        assert client.get("/api/lifeos/summary",
                          headers=_bearer(created["token"])).status_code == 200

    def test_the_telegram_link_is_untouched_by_all_of_this(self, client, auth_headers):
        """Telegram tokens are a different scope, resolved by chat id, and must
        keep working exactly as before — and must never appear in, or be
        revocable from, the API-token list."""
        h = auth_headers("pat_telegram")
        db = SessionLocal()
        try:
            user = db.query(models.BatAccount).filter_by(username="pat_telegram").first()
            tg = models.BatPersonalAccessToken(
                name="Telegram — Alfred", token_hash="deadbeef",
                telegram_chat_id="chat-pat-telegram", owner_id=user.id)
            db.add(tg)
            db.commit()
            tg_id = tg.id
            assert tg.scope == "telegram"
        finally:
            db.close()

        listed = client.get("/api/account/tokens", headers=h).json()
        assert all(t["id"] != tg_id for t in listed)
        assert client.delete(f"/api/account/tokens/{tg_id}", headers=h).status_code == 404

        from dependencies import get_user_by_telegram_chat_id
        db = SessionLocal()
        try:
            assert get_user_by_telegram_chat_id("chat-pat-telegram", db) is not None
        finally:
            db.close()

    def test_a_telegram_token_cannot_be_used_as_a_bearer(self, client, auth_headers):
        """Different scope, different door. Even knowing the raw value of a
        Telegram token must not open the summary."""
        h = auth_headers("pat_tg_bearer")
        raw = "bbpat_" + "t" * 40
        db = SessionLocal()
        try:
            user = db.query(models.BatAccount).filter_by(username="pat_tg_bearer").first()
            db.add(models.BatPersonalAccessToken(
                name="Telegram — Alfred", token_hash=pat_service.hash_token(raw),
                telegram_chat_id="chat-pat-tg-bearer", owner_id=user.id))
            db.commit()
        finally:
            db.close()
        assert client.get("/api/lifeos/summary", headers=_bearer(raw)).status_code == 401

    def test_there_is_a_ceiling_on_live_tokens(self, client, auth_headers):
        h = auth_headers("pat_many")
        # Minted through the service: going through the endpoint ten times
        # trips its rate limit first, which would pass this test for entirely
        # the wrong reason.
        db = SessionLocal()
        try:
            user = db.query(models.BatAccount).filter_by(username="pat_many").first()
            for i in range(pat_service.MAX_TOKENS_PER_USER):
                pat_service.create_read_token(db, user, f"t{i}")
        finally:
            db.close()
        over = client.post("/api/account/tokens", headers=h, json={"name": "one too many"})
        assert over.status_code == 400
        assert "revoke one" in over.json()["detail"]


# --- the shape -------------------------------------------------------------

class TestTheShape:
    def test_every_key_is_present_even_on_an_empty_board(self, client):
        out = client.get("/api/lifeos/summary", headers=_bearer(_mint(_user()))).json()
        assert set(out) == {"generated_at", "missions", "habits", "focus",
                            "countdowns", "calendar_today", "notes", "points"}
        # Empty rather than absent: a client must not have to tell "no habits"
        # from "the habits key is missing".
        for key in ("missions", "habits", "countdowns", "calendar_today", "notes"):
            assert out[key] == []
        assert out["focus"] == {"today_minutes": 0, "week_minutes": 0, "active": None}

    def test_missions_are_soonest_first_with_undated_last(self, client):
        uid = _user()
        db = SessionLocal()
        try:
            db.add_all([
                models.BatMission(owner_id=uid, title="No date", status="pending"),
                models.BatMission(owner_id=uid, title="Later", status="pending",
                                  due_date=datetime(2027, 1, 10)),
                models.BatMission(owner_id=uid, title="Sooner", status="pending",
                                  due_date=datetime(2026, 12, 10)),
            ])
            db.commit()
        finally:
            db.close()
        titles = [m["title"] for m in
                  client.get("/api/lifeos/summary", headers=_bearer(_mint(uid))).json()["missions"]]
        assert titles == ["Sooner", "Later", "No date"]

    def test_finished_and_set_aside_missions_are_left_out(self, client):
        uid = _user()
        db = SessionLocal()
        try:
            db.add_all([
                models.BatMission(owner_id=uid, title="Done", status="completed"),
                models.BatMission(owner_id=uid, title="Aside", status="pending",
                                  is_dismissed=True),
                models.BatMission(owner_id=uid, title="Open", status="pending"),
            ])
            db.commit()
        finally:
            db.close()
        titles = [m["title"] for m in
                  client.get("/api/lifeos/summary", headers=_bearer(_mint(uid))).json()["missions"]]
        assert titles == ["Open"]

    def test_a_note_excerpt_is_capped(self, client):
        uid = _user()
        db = SessionLocal()
        try:
            db.add(models.BatNote(owner_id=uid, title="Long", body="x" * 500))
            db.commit()
        finally:
            db.close()
        notes = client.get("/api/lifeos/summary", headers=_bearer(_mint(uid))).json()["notes"]
        assert len(notes[0]["excerpt"]) == 200

    def test_three_times_a_week_is_not_done_on_the_first_of_the_three(self, client):
        """The client must not show a tick the app itself would not show."""
        uid = _user()
        db = SessionLocal()
        try:
            h = models.BatHabit(owner_id=uid, name="Gym", frequency="weekly",
                                times_per_period=3)
            db.add(h)
            db.commit()
        finally:
            db.close()
        habits = client.get("/api/lifeos/summary", headers=_bearer(_mint(uid))).json()["habits"]
        assert habits[0]["done_today"] is False

    def test_today_is_the_token_owners_today_not_a_fixed_zone(self, client):
        """Rule 1. An event at 02:00 in Tashkent is the previous day in UTC;
        bucketing it by a hard-coded zone is wrong for everybody."""
        uid = _user(tz="Asia/Tashkent")
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            from services.timezones import day_bounds_utc, local_today, user_tz
            start, _ = day_bounds_utc(local_today(user), user_tz(user))
            # Just after their local midnight — still "yesterday" in UTC.
            db.add(models.CalendarEvent(owner_id=uid, title="Early start",
                                        start_time=(start.replace(tzinfo=None)
                                                    + timedelta(minutes=30))))
            db.commit()
        finally:
            db.close()
        out = client.get("/api/lifeos/summary", headers=_bearer(_mint(uid))).json()
        assert [e["title"] for e in out["calendar_today"]] == ["Early start"]


def test_disabling_the_account_kills_its_tokens(client):
    """The lever an admin pulls when something has gone wrong. If a read token
    outlived a disabled account, disabling it would not actually stop access —
    which is the one thing it is for. Found by mutation testing: `is_active`
    was checked and nothing proved it."""
    uid = _user()
    raw = _mint(uid)
    assert client.get("/api/lifeos/summary", headers=_bearer(raw)).status_code == 200

    db = SessionLocal()
    try:
        db.get(models.BatAccount, uid).is_active = False
        db.commit()
    finally:
        db.close()

    assert client.get("/api/lifeos/summary", headers=_bearer(raw)).status_code == 401
