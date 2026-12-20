"""What Alfred is allowed to conclude about somebody's money.

Phase 36. The habit myths have been banned since Alfred could speak about
habits — 21 days, 25-minute blocks, willpower as a battery — and the reason
was never tidiness: a confident butler reciting a number that is not true is
worse than a quiet one. Money has its own folklore and no equivalent guard,
so a capable model behind him would happily offer 50/30/20 to someone whose
rent is most of their income.

The ban is only half of it, and the smaller half. A Dominican Republic trial
found rule-of-thumb training improved financial practice, records and revenue
where full accounting training did not — so the rule here is not "never give
a rule". It is "never give one you did not derive from their own ledger",
which is what `get_money_shape` exists to make possible. The tests below hold
both halves, because dropping either turns this into the wrong feature: all
prohibition, or all confidence.

Figures are invented throughout. No real ledger belongs in this repository.
"""

from datetime import date

import models
from database import SessionLocal
from services import (alfred_agent, alfred_principles, alfred_tools,
                      finance_service)

_n = [7700000]


def _mk_user(finance=True, sees_rows=None):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"reg{_n[0]}", hashed_password="x",
                              timezone="UTC", finance_enabled=finance,
                              alfred_sees_rows=sees_rows,
                              main_currency="UZS", points=0, bat_level=1,
                              period_start_day=1)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _prompt(uid):
    db = SessionLocal()
    try:
        return alfred_agent._build_system_prompt(db.get(models.BatAccount, uid), db)
    finally:
        db.close()


# --- the ban, on the same footing as the habit myths ------------------------

# Each of these is popular, none is supported, and every one is the sort of
# thing a model will produce unprompted the moment it is asked about money.
BANNED = [
    "50/30/20",
    "six months of expenses",
    "latte factor",
    "smallest-balance-first",
    "highest-interest-first",
    "rate of return",
]


def test_every_banned_claim_is_named_where_he_will_read_it():
    """Naming them is the mechanism. A general instruction to be careful does
    not stop a model producing the specific sentence."""
    low = alfred_agent.MONEY_BOUNDARY.lower()
    for claim in BANNED:
        assert claim in low, claim


def test_the_ban_reaches_a_user_whose_money_track_is_on():
    low = _prompt(_mk_user(finance=True)).lower()
    for claim in BANNED:
        assert claim in low, claim


def test_it_does_not_reach_a_user_whose_money_track_is_off():
    """Rule 5: off means off everywhere. Someone with no ledger should not be
    carrying four hundred tokens of rules about one."""
    low = _prompt(_mk_user(finance=False)).lower()
    assert "50/30/20" not in low
    assert "get_money_shape" not in low


def test_the_habit_myths_are_still_banned_too():
    """The money block is an addition, not a replacement. A trim that bought
    room for one by dropping the other would be a regression nothing else
    here would notice."""
    low = _prompt(_mk_user(finance=True)).lower()
    assert "21 days" in low and "25 minutes" in low


# --- and the half that is not a ban -----------------------------------------


def test_a_rule_he_worked_out_himself_is_explicitly_allowed():
    """Without this the block reads as "never give a rule", which is the
    opposite of what the evidence says. Simple rules beat full accounting;
    the distinction is derived versus recited."""
    low = alfred_principles.MONEY_FOLKLORE.lower()
    assert "derive it or do not say it" in low
    assert "their ledger" in low
    # The worked example, so the allowance is concrete rather than a
    # permission a model has to infer.
    assert "1.4 times a normal one" in low


def test_he_is_told_never_to_flag_one_number_on_its_own():
    """Warning people about card fees cut those 13%, and 31% of the people who
    avoided them overdrew a current account instead. A lone alarming figure
    moves the cost rather than removing it."""
    low = alfred_principles.MONEY_JUDGEMENT.lower()
    assert "never flag one number alone" in low
    assert "what is left and what is still coming" in low


def test_the_goal_is_theirs_to_name():
    low = alfred_principles.MONEY_JUDGEMENT.lower()
    assert "their goal, not yours" in low
    assert "never pick it" in low


def test_he_may_not_diagnose_a_person_from_their_ledger():
    """"Eating out tripled in October" is a fact about the board. "You were
    stress-spending" is a claim about someone's mind, from a row that carries
    an amount, a date and a label and nothing else."""
    low = alfred_principles.MONEY_JUDGEMENT.lower()
    assert "stress-spending" in low
    assert "describe, do not diagnose" in low


def test_he_must_say_what_a_figure_rests_on():
    low = alfred_principles.MONEY_JUDGEMENT.lower()
    assert "how many months" in low


# --- the tool that makes the allowance possible -----------------------------


def test_the_shape_tool_is_offered_to_a_finance_user():
    uid = _mk_user(finance=True)
    db = SessionLocal()
    try:
        names = {t["name"] for t in alfred_tools.tools_for(
            db, db.get(models.BatAccount, uid))}
        assert "get_money_shape" in names
    finally:
        db.close()


def test_the_shape_tool_is_hidden_when_money_is_off():
    uid = _mk_user(finance=False)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        names = {t["name"] for t in alfred_tools.tools_for(db, user)}
        assert "get_money_shape" not in names
        # And refused if he reaches for it from a stale list.
        out = alfred_tools.execute_tool(db, user, "get_money_shape", {})
        assert "error" in out
    finally:
        db.close()


def test_the_shape_tool_answers_and_says_what_it_rests_on():
    uid = _mk_user(finance=True)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        out = alfred_tools.execute_tool(db, user, "get_money_shape", {})
        # Nothing logged yet, so the honest answer is that there is not enough.
        assert out["basis"] == "thin"
        assert out["periods"] == 0
    finally:
        db.close()


def test_he_is_pointed_at_the_tool_instead_of_a_rule():
    low = alfred_agent.MONEY_BOUNDARY.lower()
    assert "get_money_shape" in low
    assert "never answer one of those from a rule" in low


# --- rows or totals ---------------------------------------------------------


def test_rows_are_allowed_by_default():
    """Rule 3. `list_transactions` has worked since the ledger existed, and
    someone who asked for nothing should not find it quietly gone."""
    uid = _mk_user(finance=True, sees_rows=None)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        assert finance_service.alfred_sees_rows(user) is True
        names = {t["name"] for t in alfred_tools.tools_for(db, user)}
        assert "list_transactions" in names
    finally:
        db.close()


def test_turning_it_off_hides_the_list_and_refuses_it():
    uid = _mk_user(finance=True, sees_rows=False)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        names = {t["name"] for t in alfred_tools.tools_for(db, user)}
        assert "list_transactions" not in names
        out = alfred_tools.execute_tool(db, user, "list_transactions", {})
        assert "error" in out
        # It must not read as "your ledger is off", which is a different
        # setting with a different answer.
        assert "totals" in out["error"].lower()
    finally:
        db.close()


def test_he_is_not_told_to_change_the_setting_himself():
    """The same shape as the finance-off refusal: a butler who offers to
    undo the privacy decision he has just run into is not one."""
    uid = _mk_user(finance=True, sees_rows=False)
    db = SessionLocal()
    try:
        out = alfred_tools.execute_tool(
            db, db.get(models.BatAccount, uid), "list_transactions", {})
        assert "do not offer to change the setting" in out["error"].lower()
    finally:
        db.close()


def test_totals_and_the_shape_still_work_with_rows_off():
    """Otherwise it is not "aggregates rather than rows", it is finance off
    by another name."""
    uid = _mk_user(finance=True, sees_rows=False)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        names = {t["name"] for t in alfred_tools.tools_for(db, user)}
        assert "get_finance_overview" in names
        assert "get_money_shape" in names
        assert "log_expense" in names
        assert "error" not in alfred_tools.execute_tool(
            db, user, "get_finance_overview", {})
    finally:
        db.close()


def test_correcting_a_row_he_just_made_still_works_with_rows_off():
    """update_transaction needs an id he can only have because he created the
    row in this conversation, so it enumerates nothing — and losing it would
    mean a receipt he misread a moment ago could not be put right."""
    uid = _mk_user(finance=True, sees_rows=False)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        names = {t["name"] for t in alfred_tools.tools_for(db, user)}
        assert "update_transaction" in names
        cash = finance_service.create_account(db, user, "Cash", "cash", "UZS")
        txn = finance_service.create_transaction(
            db, user, "expense", 600000, date(2026, 12, 14),
            from_account=cash.id)
        out = alfred_tools.execute_tool(db, user, "update_transaction",
                                        {"transaction_id": txn.id,
                                         "amount": 8000})
        assert "error" not in out
    finally:
        db.close()


# --- and none of it writes anything ----------------------------------------


def test_the_register_earns_no_bat_points():
    """Rule 5, asserted at this level too: the one new money tool must not
    become the fourth writer of points."""
    uid = _mk_user(finance=True)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        before = (user.points, user.bat_level)
        alfred_tools.execute_tool(db, user, "get_money_shape", {})
        db.refresh(user)
        assert (user.points, user.bat_level) == before
    finally:
        db.close()
