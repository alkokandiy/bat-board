"""Phase 38e — "will that reach me?" gets a true answer.

Briefings and reminders are delivered over Telegram and nowhere else. The
prompt tells Alfred to warn about that, and gave him no way to check it, so
the warning was either omitted or guessed. He could schedule a 7am briefing
for somebody who had never linked a chat, say it was set, and be wrong.

`get_setup_state` is that one read: the link, the timezone and form of
address, which tracks are on, and whether a provider is configured.

The timezone needs care. The column is nullable and null means UTC is being
assumed, so the tool reports the EFFECTIVE zone plus `timezone_is_default` —
otherwise he would tell someone he does not know what time it is for them
while in fact quietly assuming.

The rest of this file is rule 6. The tool sits next to an encrypted API key,
and the provider and model beside it are safe to discuss while the key is not
— in whole or in any part. So it is tested against the real encrypted row,
for the key, for its ciphertext, and for every short run of characters from
either.
"""

import json

import models
from database import SessionLocal
from services import alfred_tools, provider_config_service

_n = [5100000]

# Deliberately unlike anything else the payload could contain, so a fragment
# match means a leak rather than a coincidence.
RAW_KEY = "sk-zzqqxxjj-7Q4W9ZPLKVBNM-aaaaa-bbbbb-ccccc"


def _mk_user(tz=None, address=None):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"setup{_n[0]}", hashed_password="x",
                              timezone=tz, alfred_address=address)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _state(db, uid):
    return alfred_tools.execute_tool(
        db, db.get(models.BatAccount, uid), "get_setup_state", {})


# --- the question it exists to answer -------------------------------------


def test_an_unlinked_account_says_so():
    uid = _mk_user()
    db = SessionLocal()
    try:
        out = _state(db, uid)
        assert out["telegram_linked"] is False
        assert out["scheduled_delivery"] == "telegram_only"
    finally:
        db.close()


def test_a_linked_account_says_so():
    uid = _mk_user()
    db = SessionLocal()
    try:
        db.add(models.BatPersonalAccessToken(
            owner_id=uid, token_hash=f"h{uid}", name="telegram",
            telegram_chat_id=f"chat{uid}", revoked=False))
        db.commit()
        assert _state(db, uid)["telegram_linked"] is True
    finally:
        db.close()


# --- the timezone, where null is not "unknown" ----------------------------


def test_an_unset_timezone_reports_the_assumption_and_names_it_as_one():
    uid = _mk_user(tz=None)
    db = SessionLocal()
    try:
        out = _state(db, uid)
        assert out["timezone"] == "UTC"
        assert out["timezone_is_default"] is True
    finally:
        db.close()


def test_a_chosen_timezone_is_not_flagged_as_the_default():
    uid = _mk_user(tz="Asia/Tashkent", address="Master Wayne")
    db = SessionLocal()
    try:
        out = _state(db, uid)
        assert out["timezone"] == "Asia/Tashkent"
        assert out["timezone_is_default"] is False
        assert out["address"] == "Master Wayne"
    finally:
        db.close()


# --- rule 6 ---------------------------------------------------------------


def _fragments(secret, n=5):
    return {secret[i:i + n] for i in range(len(secret) - n + 1)}


def test_the_api_key_does_not_appear_in_any_form():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        row = provider_config_service.save_config(
            db, user, "anthropic", "claude-opus-5", RAW_KEY)
        ciphertext = row.api_key_encrypted
        assert ciphertext and ciphertext != RAW_KEY      # it really is encrypted

        payload = json.dumps(_state(db, uid))

        assert RAW_KEY not in payload
        assert ciphertext not in payload
        leaked = sorted(f for f in _fragments(RAW_KEY) if f in payload)
        assert not leaked, f"fragments of the key leaked: {leaked}"
        leaked = sorted(f for f in _fragments(ciphertext) if f in payload)
        assert not leaked, f"fragments of the ciphertext leaked: {leaked}"
        assert "api_key" not in payload
    finally:
        db.close()


def test_the_provider_and_model_are_reported_because_they_are_not_secret():
    """The point of the tool: he can say what is configured without the key."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        provider_config_service.save_config(
            db, db.get(models.BatAccount, uid), "anthropic", "claude-opus-5", RAW_KEY)
        out = _state(db, uid)["ai_provider"]
        assert out == {"configured": True, "provider": "anthropic",
                       "model": "claude-opus-5"}
    finally:
        db.close()


def test_no_provider_configured_is_stated_plainly():
    uid = _mk_user()
    db = SessionLocal()
    try:
        assert _state(db, uid)["ai_provider"] == {
            "configured": False, "provider": None, "model": None}
    finally:
        db.close()


# --- shape ----------------------------------------------------------------


def test_it_is_a_read_that_touches_nothing():
    assert "get_setup_state" in {t["name"] for t in alfred_tools.READ_TOOLS}
    assert "get_setup_state" not in alfred_tools.TARGETED_TOOL_NAMES
    assert "get_setup_state" not in {t["name"] for t in alfred_tools.DESTRUCTIVE_TOOLS}


def test_it_reports_whether_finance_is_on():
    """Finance is on by default — it used to resolve to "on only once there is
    finance data", which made the module unreachable, since the only way to
    create that data was through a panel the sidebar hid until it existed.
    What matters here is that Alfred reports the state truthfully either way."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        assert _state(db, uid)["tracks"]["finance"] is True
        db.get(models.BatAccount, uid).finance_enabled = False
        db.commit()
        assert _state(db, uid)["tracks"]["finance"] is False
        db.get(models.BatAccount, uid).finance_enabled = True
        db.commit()
        assert _state(db, uid)["tracks"]["finance"] is True
    finally:
        db.close()
