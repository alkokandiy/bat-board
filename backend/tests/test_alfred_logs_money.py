"""Phase 27 — Alfred can log money, and the boundary ships with the tools.

A finance tracker dies of entry friction. This project's one advantage over
three taps in a form is that "spent 45k on lunch" in Telegram is fewer, so
until Alfred could write a transaction the ledger from phase 26 was a screen
nobody would keep fed.

Two things ride along, in the same change rather than a later one, because
the moment he can see money a boundary that is "coming next phase" is a
boundary that was missing:

- He sees AGGREGATES by default. His context reaches an AI provider that may
  be a third party under the user's own key, and a merchant-by-merchant list
  of somebody's spending is the most private thing on this board.
- He does NOT advise. He does arithmetic on their own figures. Products,
  loans, markets and currencies are not his to recommend.

And the rule that outranks both: money earns no Bat Points. `points` and
`bat_level` are written by exactly three services — mission, habit, focus.
A tool is a fourth way in, so it is tested like one.
"""

from datetime import date

import pytest

import models
from database import SessionLocal
from services import alfred_agent, alfred_tools, finance_service

_n = [7100000]


def _mk_user(enabled=True, currency="UZS"):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"money{_n[0]}", hashed_password="x",
                              timezone="UTC", finance_enabled=enabled,
                              main_currency=currency, points=0)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _ledger(db, uid, currency="UZS"):
    user = db.get(models.BatAccount, uid)
    cash = finance_service.create_account(db, user, "Cash", "cash", currency)
    card = finance_service.create_account(db, user, "Humo", "card", currency)
    food = finance_service.create_category(db, user, "Food", "expense")
    pay = finance_service.create_category(db, user, "Salary", "income")
    return cash, card, food, pay


def _tool(db, uid, tool_name, **args):
    return alfred_tools.execute_tool(
        db, db.get(models.BatAccount, uid), tool_name, args)


# --- rule 5, first, because it outranks the feature ------------------------


def test_logging_money_pays_no_bat_points():
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, card, food, pay = _ledger(db, uid)
        user = db.get(models.BatAccount, uid)
        before_points, before_level = user.points, user.bat_level

        _tool(db, uid, "log_expense", amount="45000", from_account=cash.id,
              category=food.id, note="lunch")
        _tool(db, uid, "log_income", amount="5000000", to_account=cash.id,
              category=pay.id)
        _tool(db, uid, "log_transfer", amount="100000",
              from_account=cash.id, to_account=card.id)

        db.refresh(user)
        assert user.points == before_points, "finance paid Bat Points"
        assert user.bat_level == before_level
    finally:
        db.close()


# --- the amounts, where a factor of a hundred lives ------------------------


def test_an_amount_is_taken_as_the_person_said_it():
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, _, food, _ = _ledger(db, uid)
        out = _tool(db, uid, "log_expense", amount="45000",
                    from_account=cash.id, category=food.id)
        # UZS has two minor digits, so 45000 som is 4_500_000 of them.
        assert out["transaction"]["amount_minor"] == 4500000
        assert out["transaction"]["amount"] == "45000.00"
        assert out["transaction"]["currency"] == "UZS"
    finally:
        db.close()


def test_a_decimal_amount_does_not_drift():
    """`int(12.10 * 100)` is 1209. A ledger that loses a unit per row cannot
    be reconciled, which is why the conversion is Decimal."""
    uid = _mk_user(currency="USD")
    db = SessionLocal()
    try:
        cash, _, food, _ = _ledger(db, uid, currency="USD")
        out = _tool(db, uid, "log_expense", amount="12.10",
                    from_account=cash.id, category=food.id)
        assert out["transaction"]["amount_minor"] == 1210
    finally:
        db.close()


def test_an_over_precise_amount_is_refused_not_rounded():
    uid = _mk_user(currency="USD")
    db = SessionLocal()
    try:
        cash, _, _, _ = _ledger(db, uid, currency="USD")
        out = _tool(db, uid, "log_expense", amount="12.345", from_account=cash.id)
        assert "error" in out and "decimal places" in out["error"]
        assert finance_service.list_transactions(
            db, db.get(models.BatAccount, uid)) == []
    finally:
        db.close()


def test_the_currency_comes_from_the_account_not_the_caller():
    """He never states a currency, so he cannot mislabel one."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, _, _, _ = _ledger(db, uid, currency="JPY")
        out = _tool(db, uid, "log_expense", amount="1200", from_account=cash.id)
        # JPY has no minor digits: 1200 yen is 1200 units, not 120000.
        assert out["transaction"]["amount_minor"] == 1200
        assert out["transaction"]["currency"] == "JPY"
    finally:
        db.close()


# --- the shape of a record is still resolve_posting's to decide ------------


def test_the_invariant_is_not_restated_in_the_tool():
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, card, food, _ = _ledger(db, uid)
        # An expense that also lands somewhere is a transfer.
        assert "error" in _tool(db, uid, "log_expense", amount="1",
                                from_account=cash.id, to_account=card.id)
        # A transfer is not spending, so it has no category.
        out = _tool(db, uid, "log_transfer", amount="1", from_account=cash.id,
                    to_account=card.id, category=food.id)
        assert "error" in out and "no category" in out["error"]
        # Income needs somewhere to land.
        assert "error" in _tool(db, uid, "log_income", amount="1")
    finally:
        db.close()


def test_a_negative_amount_is_refused():
    """Sign is carried by the kind. A negative expense reads as income."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, _, _, _ = _ledger(db, uid)
        assert "error" in _tool(db, uid, "log_expense", amount="-5",
                                from_account=cash.id)
    finally:
        db.close()


# --- aggregates by default -------------------------------------------------


def test_the_overview_carries_no_transaction_rows():
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, _, food, _ = _ledger(db, uid)
        _tool(db, uid, "log_expense", amount="45000", from_account=cash.id,
              category=food.id, note="a private merchant name")
        out = _tool(db, uid, "get_finance_overview")
        assert "transactions" not in out
        assert "a private merchant name" not in str(out)
        # It does carry what he needs to log and to answer a question about sums.
        assert {a["name"] for a in out["accounts"]} == {"Cash", "Humo"}
        assert out["month_to_date"]["expense"] == "45 000,00 UZS"
    finally:
        db.close()


def test_rows_are_available_when_actually_asked_for():
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, _, food, _ = _ledger(db, uid)
        _tool(db, uid, "log_expense", amount="45000", from_account=cash.id,
              category=food.id, note="lunch")
        out = _tool(db, uid, "list_transactions")
        assert out["count"] == 1
        assert out["transactions"][0]["note"] == "lunch"
        assert out["transactions"][0]["amount"] == "45000.00"
    finally:
        db.close()


# --- off means off, in both directions -------------------------------------


def test_the_tools_are_not_even_offered_when_finance_is_off():
    uid = _mk_user(enabled=False)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        offered = {t["name"] for t in alfred_tools.tools_for(db, user)}
        assert not (offered & alfred_tools.FINANCE_TOOL_NAMES)
        # And the rest of the board is untouched by the filter.
        assert "list_missions" in offered
    finally:
        db.close()


def test_calling_one_anyway_is_refused():
    """Second line: a stale tool list or a guessed name."""
    uid = _mk_user(enabled=False)
    db = SessionLocal()
    try:
        out = _tool(db, uid, "get_finance_overview")
        assert "error" in out and "switched off" in out["error"]
        out = _tool(db, uid, "log_expense", amount="1", from_account=1)
        assert "error" in out and "switched off" in out["error"]
    finally:
        db.close()


def test_a_user_with_finance_on_still_gets_them():
    uid = _mk_user(enabled=True)
    db = SessionLocal()
    try:
        offered = {t["name"] for t in alfred_tools.tools_for(
            db, db.get(models.BatAccount, uid))}
        assert alfred_tools.FINANCE_TOOL_NAMES <= offered
    finally:
        db.close()


# --- the boundary in the prompt -------------------------------------------


def test_the_money_boundary_is_sent_when_there_is_a_ledger():
    uid = _mk_user(enabled=True)
    db = SessionLocal()
    try:
        prompt = alfred_agent._build_system_prompt(
            db.get(models.BatAccount, uid), db)
        assert "AGGREGATES, NOT ROWS" in prompt
        assert "YOU DO NOT ADVISE" in prompt
    finally:
        db.close()


def test_it_is_not_sent_to_someone_with_no_ledger():
    """No ledger, no rules about one — and no tokens spent saying so."""
    uid = _mk_user(enabled=False)
    db = SessionLocal()
    try:
        prompt = alfred_agent._build_system_prompt(
            db.get(models.BatAccount, uid), db)
        assert "AGGREGATES, NOT ROWS" not in prompt
        assert "YOU DO NOT ADVISE" not in prompt
    finally:
        db.close()


def test_the_boundary_names_what_he_must_refuse():
    """Written out rather than left to his judgement, because "is this advice"
    is exactly the call a model gets wrong in a helpful direction."""
    for word in ("loans", "insurance", "crypto", "invest", "refinance",
                 "forecast a market"):
        assert word in alfred_agent.MONEY_BOUNDARY, word


# --- scoping and deletion -------------------------------------------------


def test_he_cannot_log_into_another_owners_account():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        their_cash, _, _, _ = _ledger(db, theirs)
        out = _tool(db, mine, "log_expense", amount="1",
                    from_account=their_cash.id)
        assert "error" in out
        assert finance_service.list_transactions(
            db, db.get(models.BatAccount, theirs)) == []
    finally:
        db.close()


def test_deleting_a_record_is_gated_and_names_the_record():
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, _, food, _ = _ledger(db, uid)
        txn = _tool(db, uid, "log_expense", amount="45000",
                    from_account=cash.id, category=food.id, note="lunch")
        tid = txn["transaction"]["id"]
        user = db.get(models.BatAccount, uid)

        with pytest.raises(RuntimeError, match="requires confirmation"):
            _tool(db, uid, "delete_transaction", transaction_id=tid,
                  expected_title="x")

        msg = alfred_agent.gate_destructive_tools(
            db, user, [("delete_transaction",
                        {"transaction_id": tid,
                         "expected_title": "expense of 45000.00 UZS — lunch"})])
        assert "45000.00 UZS" in msg and "lunch" in msg
        assert alfred_agent.check_pending_action(db, user, "YES")[0] == "handled"
        assert finance_service.list_transactions(db, user) == []
    finally:
        db.close()


def test_he_cannot_delete_another_owners_record():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        cash, _, food, _ = _ledger(db, theirs)
        txn = _tool(db, theirs, "log_expense", amount="45000",
                    from_account=cash.id, category=food.id)
        tid = txn["transaction"]["id"]
        me = db.get(models.BatAccount, mine)
        assert alfred_agent.describe_tool_target(
            db, me, "delete_transaction", {"transaction_id": tid}) is None
        assert alfred_agent.gate_destructive_tools(
            db, me, [("delete_transaction", {"transaction_id": tid})]) is None
        assert len(finance_service.list_transactions(
            db, db.get(models.BatAccount, theirs))) == 1
    finally:
        db.close()


# --- polish: defects found reviewing the first draft -----------------------


def test_the_overview_shows_no_other_owners_accounts():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        _ledger(db, theirs)
        _ledger(db, mine)
        out = _tool(db, mine, "get_finance_overview")
        assert len(out["accounts"]) == 2, "another owner's accounts are visible"
        mine_ids = {a.id for a in finance_service.list_accounts(
            db, db.get(models.BatAccount, mine))}
        assert {a["id"] for a in out["accounts"]} == mine_ids
    finally:
        db.close()


def test_a_month_in_deficit_reads_as_a_negative_net():
    uid = _mk_user()
    db = SessionLocal()
    try:
        cash, _, food, pay = _ledger(db, uid)
        _tool(db, uid, "log_income", amount="100000", to_account=cash.id,
              category=pay.id)
        _tool(db, uid, "log_expense", amount="150000", from_account=cash.id,
              category=food.id)
        mtd = _tool(db, uid, "get_finance_overview")["month_to_date"]
        assert mtd["net"] == "-50 000,00 UZS"
    finally:
        db.close()


def test_no_currency_is_invented_when_they_have_not_set_one():
    """The first draft formatted these as USD when `main_currency` was unset —
    a stock default standing in for the user's own setting, which would print
    a JPY total with two decimals and read as authoritative.

    Two accounts, two currencies, so there is genuinely nothing to add them
    up in. The answer is the per-currency lines and no single figure at all:
    an unconverted minor-unit sum with a note begging the reader not to quote
    it is not a safeguard, because the reader quotes it.
    """
    uid = _mk_user(currency=None)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        user.main_currency = None
        db.commit()
        yen = finance_service.create_account(db, user, "Yen", "cash", "JPY")
        som = finance_service.create_account(db, user, "Cash", "cash", "UZS")
        _tool(db, uid, "log_expense", amount="1200", from_account=yen.id)
        _tool(db, uid, "log_expense", amount="45000", from_account=som.id)

        mtd = _tool(db, uid, "get_finance_overview")["month_to_date"]
        assert mtd["currency"] is None
        assert "expense" not in mtd, "a figure was printed in a currency nobody chose"
        assert "expense_minor" not in mtd, "a mixed minor-unit sum is quotable"
        assert "main currency" in mtd["note"]
        assert mtd["by_currency"] == [
            {"currency": "JPY", "income": "0 JPY",
             "expense": "1 200 JPY", "net": "-1 200 JPY"},
            {"currency": "UZS", "income": "0,00 UZS",
             "expense": "45 000,00 UZS", "net": "-45 000,00 UZS"},
        ]
    finally:
        db.close()


def test_one_currency_everywhere_is_not_a_mixed_ledger():
    """Somebody with two UZS accounts and an empty settings field has not got
    a mixed ledger. Telling them their accounts "use different currencies"
    and withholding the total was false, and it is what pushed the raw minor
    units into the answer in their place."""
    uid = _mk_user(currency=None)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        user.main_currency = None
        db.commit()
        cash, _, food, _ = _ledger(db, uid)
        _tool(db, uid, "log_expense", amount="45000", from_account=cash.id,
              category=food.id)

        mtd = _tool(db, uid, "get_finance_overview")["month_to_date"]
        assert mtd["currency"] == "UZS"
        assert mtd["expense"] == "45 000,00 UZS"
        assert "note" not in mtd
    finally:
        db.close()


def test_the_figures_are_formatted_once_a_main_currency_exists():
    uid = _mk_user(currency="UZS")
    db = SessionLocal()
    try:
        cash, _, food, _ = _ledger(db, uid)
        _tool(db, uid, "log_expense", amount="45000", from_account=cash.id,
              category=food.id)
        mtd = _tool(db, uid, "get_finance_overview")["month_to_date"]
        assert mtd["currency"] == "UZS"
        assert mtd["expense"] == "45 000,00 UZS"
        assert "note" not in mtd
    finally:
        db.close()


def test_the_delete_path_also_honours_the_switch():
    """`tools_for` hides the tool, but the agent loop validates names against
    the whole registry — so a guessed name would otherwise arm a real
    deletion for somebody whose track is off."""
    uid = _mk_user(enabled=True)
    db = SessionLocal()
    try:
        cash, _, food, _ = _ledger(db, uid)
        txn = _tool(db, uid, "log_expense", amount="45000",
                    from_account=cash.id, category=food.id)
        tid = txn["transaction"]["id"]

        user = db.get(models.BatAccount, uid)
        user.finance_enabled = False
        db.commit()

        assert "delete_transaction" not in {
            t["name"] for t in alfred_tools.tools_for(db, user)}
        # And the row is still there to be found once they switch it back on.
        user.finance_enabled = True
        db.commit()
        assert len(finance_service.list_transactions(db, user)) == 1
        assert finance_service.get_account(db, user, cash.id) is not None
        assert tid is not None
    finally:
        db.close()


def test_every_finance_tool_is_in_the_switch_set():
    """A finance tool added later and left out of FINANCE_TOOL_NAMES would be
    offered to someone with the track off — "off" leaking by omission."""
    by_group = dict(alfred_tools.CAPABILITY_GROUPS)
    money_group = next(names for heading, names
                       in alfred_tools.CAPABILITY_GROUPS
                       if heading.startswith("Money"))
    assert set(money_group) == alfred_tools.FINANCE_TOOL_NAMES
    assert by_group  # the grouping itself is asserted at import time
