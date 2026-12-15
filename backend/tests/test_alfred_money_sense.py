"""What Alfred got wrong about money, and what stops each of it coming back.

Every test here is a line from one real conversation, screenshotted and sent
back by the owner. He asked Alfred what he had spent this month and was told
"39,900,000" — the raw minor-unit sum, a hundred times the 399 000,00 on the
screen beside it. He was told his accounts "use different currencies" when
both were in som. He was recited database ids: "1 for Cash and 2 for your
Card". And he logged a hat and a scarf as clothes, which went under Food.

None of those were model mistakes in the sense of being unfixable from here.
Each one was a tool handing over something easy to misread: an unlabelled
integer, a note instead of a figure, an id instead of a name, a flat list of
categories with the tree thrown away.
"""

from datetime import date, timedelta

import models
from database import SessionLocal
from services import alfred_tools, finance_service
from services.timezones import local_today

_n = [8300000]


def _mk_user(currency="UZS", period_start_day=1):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"sense{_n[0]}", hashed_password="x",
                              timezone="UTC", finance_enabled=True,
                              main_currency=currency, points=0,
                              period_start_day=period_start_day)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _tool(db, uid, name, **args):
    return alfred_tools.execute_tool(db, db.get(models.BatAccount, uid), name, args)


def _tree(db, uid):
    """Food > Lunch and Shopping > Clothes — the pair the real misfile needed."""
    user = db.get(models.BatAccount, uid)
    food = finance_service.create_category(db, user, "Food", "expense", "🍜")
    lunch = finance_service.create_category(db, user, "Lunch", "expense", "🍛", food.id)
    shopping = finance_service.create_category(db, user, "Shopping", "expense", "🛍️")
    clothes = finance_service.create_category(db, user, "Clothes", "expense", "👕", shopping.id)
    return food, lunch, shopping, clothes


# --- the figure he says is the figure on the screen -------------------------


def test_an_amount_is_said_the_way_the_app_prints_it():
    """`formatMinor` in the browser and `say_amount` here must not drift: the
    person is looking at one of them while Alfred reads the other."""
    assert finance_service.say_amount(59900000, "UZS") == "599 000,00 UZS"
    assert finance_service.say_amount(600, "UZS") == "6,00 UZS"
    assert finance_service.say_amount(-4210000, "UZS") == "-42 100,00 UZS"
    # No minor digits at all, so no decimal mark to invent.
    assert finance_service.say_amount(1200, "JPY") == "1 200 JPY"
    # Three of them, and the grouping still goes in threes from the point.
    assert finance_service.say_amount(1234567, "KWD") == "1 234,567 KWD"


def test_the_currency_cannot_be_separated_from_the_number():
    """The whole failure was an integer quoted without its unit. A string that
    carries its own currency cannot be read as anything else."""
    assert finance_service.say_amount(59900000, "UZS").endswith(" UZS")


def test_a_balance_arrives_already_written_out():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        account = _tool(db, uid, "get_finance_overview")["accounts"][0]
        assert account["said"] == "0,00 UZS"
    finally:
        db.close()


# --- the tree is the information -------------------------------------------


def test_subcategories_arrive_under_their_parents():
    """Handed a flat list, a reader cannot tell Lunch belongs to Food — nor
    that there is a Clothes to put clothes in. That is how a hat and a scarf
    were filed under Food."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        _tree(db, uid)
        out = _tool(db, uid, "get_finance_overview")
        assert "categories" not in out, "the flat list is what caused the misfile"
        tops = {c["name"]: c for c in out["expense_categories"]}
        assert set(tops) == {"Food", "Shopping"}
        assert [c["name"] for c in tops["Shopping"]["children"]] == ["Clothes"]
        assert tops["Shopping"]["children"][0]["icon"] == "👕"
    finally:
        db.close()


def test_the_two_trees_are_kept_apart():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_category(db, user, "Food", "expense")
        finance_service.create_category(db, user, "Salary", "income")
        out = _tool(db, uid, "get_finance_overview")
        assert [c["name"] for c in out["expense_categories"]] == ["Food"]
        assert [c["name"] for c in out["income_categories"]] == ["Salary"]
    finally:
        db.close()


# --- names, not database ids ------------------------------------------------


def test_an_account_can_be_named_the_way_a_person_names_it():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        finance_service.create_account(db, user, "Humo", "card", "UZS")
        out = _tool(db, uid, "log_expense", amount="6000", from_account="cash")
        assert out["transaction"]["from_account"] == "Cash"
    finally:
        db.close()


def test_a_name_that_could_mean_two_accounts_is_refused_not_guessed():
    """Spending from the wrong wallet is not visible to the person and not
    recoverable from a chat, so an ambiguous name stops and asks."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Card Humo", "card", "UZS")
        finance_service.create_account(db, user, "Card Uzcard", "card", "UZS")
        out = _tool(db, uid, "log_expense", amount="6000", from_account="card")
        assert "error" in out
        assert "Card Humo" in out["error"] and "Card Uzcard" in out["error"]
        assert not finance_service.list_transactions(db, user)
    finally:
        db.close()


def test_an_unknown_account_says_which_ones_exist():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        out = _tool(db, uid, "log_expense", amount="6000", from_account="Payoneer")
        assert "Cash" in out["error"]
    finally:
        db.close()


def test_a_name_never_reaches_another_persons_wallet():
    """The ownership guarantee is the one thing widening the input must not
    loosen. Matching happens inside this user's own rows and nowhere else."""
    mine = _mk_user()
    theirs = _mk_user()
    db = SessionLocal()
    try:
        other = db.get(models.BatAccount, theirs)
        finance_service.create_account(db, other, "Vault", "cash", "UZS")
        me = db.get(models.BatAccount, mine)
        finance_service.create_account(db, me, "Cash", "cash", "UZS")
        out = _tool(db, mine, "log_expense", amount="1", from_account="Vault")
        assert "error" in out
    finally:
        db.close()


def test_a_category_is_matched_in_its_own_tree_only():
    """"Food" the expense and "Food" the income category are different rows,
    and a name resolved across both would file a wage under groceries.

    Asserting only that a cross-tree match ERRORS proves nothing: the posting
    rules refuse an expense category on an income either way, so the test
    passed with the tree filter removed. What has to be pinned is WHICH row
    the name picked.
    """
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = finance_service.create_account(db, user, "Cash", "cash", "UZS")
        spent = finance_service.create_category(db, user, "Food", "expense")
        earned = finance_service.create_category(db, user, "Food", "income")
        out = _tool(db, uid, "log_income", amount="100", to_account=cash.id,
                    category="Food")
        assert out["transaction"]["category_id"] == earned.id
        assert out["transaction"]["category_id"] != spent.id
    finally:
        db.close()


def test_a_subcategory_is_filed_by_its_own_name():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        _tree(db, uid)
        out = _tool(db, uid, "log_expense", amount="200000",
                    from_account="Cash", category="Clothes",
                    note="shapka va sharif")
        assert out["transaction"]["category"] == "Shopping > Clothes"
    finally:
        db.close()


# --- one wallet is not a choice ---------------------------------------------


def test_a_single_account_does_not_have_to_be_named():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        spent = _tool(db, uid, "log_expense", amount="6000")
        earned = _tool(db, uid, "log_income", amount="78000")
        assert spent["transaction"]["from_account"] == "Cash"
        assert earned["transaction"]["to_account"] == "Cash"
    finally:
        db.close()


def test_two_accounts_still_have_to_be_told_apart():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        finance_service.create_account(db, user, "Humo", "card", "UZS")
        out = _tool(db, uid, "log_expense", amount="6000")
        assert "error" in out and "Cash" in out["error"] and "Humo" in out["error"]
    finally:
        db.close()


def test_a_transfer_never_fills_in_its_own_other_end():
    """A transfer needs two ends. Defaulting either from a sole account would
    post money from an account to itself."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = finance_service.create_account(db, user, "Cash", "cash", "UZS")
        assert "error" in _tool(db, uid, "log_transfer", amount="1",
                                from_account=cash.id)
    finally:
        db.close()


# --- the confirmation shows the shape of the row ----------------------------


def test_the_confirmation_names_the_category_it_went_under():
    """"I have logged that expense of 200,000 for your clothes" was true and
    useless: it went under Food, and he found out from the ledger. The
    summary carries the category so a misfile is visible as it is made."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        _tree(db, uid)
        out = _tool(db, uid, "log_expense", amount="200000",
                    from_account="Cash", category="Clothes",
                    when="2026-12-05")
        assert out["summary"] == (
            "expense of 200 000,00 UZS from Cash, Shopping > Clothes, "
            "on 2026-12-05")
        assert out["uncategorised"] is False
    finally:
        db.close()


def test_a_record_with_no_category_says_so_rather_than_hiding_it():
    """Leaving it blank is the right answer when nothing fits — but only if
    it is visible, because an empty field is fixed in one tap and a wrong one
    is never found."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        out = _tool(db, uid, "log_expense", amount="6000", from_account="Cash")
        assert out["uncategorised"] is True
        assert "no category" in out["summary"]
    finally:
        db.close()


# --- the month he is actually in --------------------------------------------


def test_the_overview_uses_the_budget_month_not_the_calendar_one():
    """The header on their screen starts on payday. An overview that started
    on the 1st would give a different answer to the same question, and the
    one he could check would be the one that disagreed."""
    uid = _mk_user(period_start_day=25)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = finance_service.create_account(db, user, "Cash", "cash", "UZS")
        # THEIR today, not the machine's. On a box five hours ahead of UTC
        # these are different dates for a quarter of the day, and this test
        # spent one of those quarters logging a row into the user's future
        # and then asking why the month-to-date had not counted it. The
        # naive-today bug, inside the test written to catch naive dates.
        today = local_today(user)
        _tool(db, uid, "log_expense", amount="10000", from_account=cash.id,
              when=today.isoformat())
        # Five weeks back is in the previous budget month however the dates fall.
        _tool(db, uid, "log_expense", amount="90000", from_account=cash.id,
              when=(today - timedelta(days=35)).isoformat())
        mtd = _tool(db, uid, "get_finance_overview")["month_to_date"]
        start, end = finance_service.current_window(user, today)
        assert start <= today <= end
        assert mtd["from"] == start.isoformat()
        assert mtd["expense"] == "10 000,00 UZS"
    finally:
        db.close()


def test_a_month_that_starts_on_payday_is_the_one_today_falls_in():
    """`period_window(today.year, today.month)` is not it: with a month that
    begins on the 25th, the 28th of December belongs to January's budget."""
    uid = _mk_user(period_start_day=25)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        start, end = finance_service.current_window(user, date(2026, 12, 28))
        assert (start, end) == (date(2026, 12, 25), date(2027, 1, 24))
        start, end = finance_service.current_window(user, date(2026, 12, 3))
        assert (start, end) == (date(2026, 11, 25), date(2026, 12, 24))
    finally:
        db.close()


# --- correcting a record, phase 40 ------------------------------------------


def test_alfred_corrects_a_record_instead_of_deleting_and_relogging():
    """A delete takes the receipt photo with it, loses the import key — so the
    next import of the same file restores the old version — and changes the
    id the person just referred to. The correction has to happen in place."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        _tree(db, uid)
        logged = _tool(db, uid, "log_expense", amount="6000",
                       from_account="Cash", category="Food")
        txn_id = logged["transaction"]["id"]

        out = _tool(db, uid, "update_transaction", transaction_id=txn_id,
                    amount="8000", category="Clothes")
        assert out["transaction"]["id"] == txn_id, "the same row, not a new one"
        assert out["transaction"]["said"] == "8 000,00 UZS"
        assert out["transaction"]["category"] == "Shopping > Clothes"
        assert "8 000,00 UZS" in out["summary"]
    finally:
        db.close()


def test_what_he_does_not_send_he_does_not_touch():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        _tree(db, uid)
        logged = _tool(db, uid, "log_expense", amount="6000", from_account="Cash",
                       category="Lunch", note="canteen")
        out = _tool(db, uid, "update_transaction",
                    transaction_id=logged["transaction"]["id"], amount="8000")
        assert out["transaction"]["note"] == "canteen"
        assert out["transaction"]["category"] == "Food > Lunch"
    finally:
        db.close()


def test_he_can_clear_a_category_he_got_wrong():
    """An empty string clears it. Leaving it out leaves it alone — and the
    two have to be told apart, or he could never undo his own misfile."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        _tree(db, uid)
        logged = _tool(db, uid, "log_expense", amount="6000", from_account="Cash",
                       category="Food")
        out = _tool(db, uid, "update_transaction",
                    transaction_id=logged["transaction"]["id"], category="")
        assert out["transaction"]["category"] is None
    finally:
        db.close()


def test_he_cannot_correct_a_record_that_is_not_theirs():
    mine = _mk_user()
    theirs = _mk_user()
    db = SessionLocal()
    try:
        other = db.get(models.BatAccount, theirs)
        finance_service.create_account(db, other, "Vault", "cash", "UZS")
        logged = _tool(db, theirs, "log_expense", amount="6000", from_account="Vault")
        out = _tool(db, mine, "update_transaction",
                    transaction_id=logged["transaction"]["id"], amount="1")
        assert "error" in out
    finally:
        db.close()


def test_correcting_is_not_behind_the_confirmation_gate():
    """A correction is the opposite of a destructive act, and gating it would
    put back exactly the friction this phase removes. It is still targeted:
    it names the one record it means."""
    assert "update_transaction" not in alfred_tools.DESTRUCTIVE_TOOL_NAMES
    assert "update_transaction" in alfred_tools.TARGETED_TOOL_NAMES


def test_a_correction_aimed_at_the_wrong_record_is_refused():
    """Rewriting the wrong record is quieter than deleting it and just as
    wrong. The same interlock that guards deletes guards this: he has to say
    what he believes he is correcting, and it is checked."""
    from services import alfred_agent

    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        finance_service.create_account(db, user, "Cash", "cash", "UZS")
        logged = _tool(db, uid, "log_expense", amount="6000",
                       from_account="Cash", note="Bus")
        args = {"transaction_id": logged["transaction"]["id"],
                "expected_title": "income of 78000.00 UZS — Parents",
                "amount": "8000"}
        refused = alfred_agent.wrong_target(db, user, "update_transaction", args)
        assert refused is not None and "WRONG TARGET" in refused["error"]

        args["expected_title"] = "expense of 6000.00 UZS — Bus"
        assert alfred_agent.wrong_target(db, user, "update_transaction", args) is None
    finally:
        db.close()
