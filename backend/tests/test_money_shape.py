"""What a normal month costs, and what a bad one costs.

This is the arithmetic behind the only money advice Alfred is allowed to give:
a buffer derived from the person's own record instead of "six months of
expenses" out of a book. Every figure here is invented. No real ledger belongs
in this repository.

The tests are mostly about what must NOT move the answer — one expensive
month, a month still running, a month nobody logged, a transfer between the
person's own accounts. A buffer figure is quoted back at someone as their own,
so a wrong one is worse than no figure at all.
"""

from datetime import date

import models
from database import SessionLocal
from services import finance_service, money_shape

_n = [4100000]

TODAY = date(2026, 12, 20)


def _mk_user(currency="UZS", period_start_day=1):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"shape{_n[0]}", hashed_password="x",
                              timezone="UTC", finance_enabled=True,
                              main_currency=currency, points=0, bat_level=1,
                              period_start_day=period_start_day)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _cash(db, user, name="Cash", group="cash", currency="UZS", opening=0):
    return finance_service.create_account(db, user, name, group, currency,
                                          opening_balance_minor=opening)


def _spend(db, user, account, amount, day):
    return finance_service.create_transaction(
        db, user, "expense", amount, day, from_account=account.id)


def _earn(db, user, account, amount, day):
    return finance_service.create_transaction(
        db, user, "income", amount, day, to_account=account.id)


def _months(db, user, account, rows):
    """rows: {month: (income_minor, expense_minor)} for 2026."""
    for month, (income, expense) in rows.items():
        if income:
            _earn(db, user, account, income, date(2026, month, 5))
        if expense:
            _spend(db, user, account, expense, date(2026, month, 18))


# --- it refuses to guess ---------------------------------------------------


def test_two_months_is_not_enough_to_say_anything():
    """A median of two numbers has no middle and a "worst month" picked from
    two is just the larger. Below the floor it returns the count and nothing
    a caller could quote."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {10: (500000, 300000), 11: (500000, 320000)})
        out = money_shape.shape(db, user, TODAY)
        assert out["basis"] == "thin"
        assert out["periods"] == 2
        assert out["needs_periods"] == money_shape.MIN_PERIODS
        assert "normal_month" not in out
        assert "bad_month" not in out
    finally:
        db.close()


def test_three_months_is():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (500000, 300000), 10: (500000, 320000),
                                 11: (500000, 310000)})
        out = money_shape.shape(db, user, TODAY)
        assert out["basis"] == "history"
        assert out["periods"] == 3
    finally:
        db.close()


def test_several_currencies_and_none_named_is_refused():
    """Summing them would invent an exchange rate, and a buffer held in two
    currencies at once is not a number."""
    uid = _mk_user(currency=None)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        _cash(db, user, "Som", currency="UZS")
        _cash(db, user, "Dollars", currency="USD")
        out = money_shape.shape(db, user, TODAY)
        assert out["basis"] == "mixed_currencies"
    finally:
        db.close()


def test_one_currency_never_named_is_still_answerable():
    """Someone with two som accounts and no main currency set has not got a
    mixed ledger — they have a currency they never had to name."""
    uid = _mk_user(currency=None)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user, "Cash", currency="UZS")
        _cash(db, user, "Humo", group="bank", currency="UZS")
        _months(db, user, cash, {9: (500000, 300000), 10: (500000, 320000),
                                 11: (500000, 310000)})
        out = money_shape.shape(db, user, TODAY)
        assert out["basis"] == "history"
        assert out["currency"] == "UZS"
    finally:
        db.close()


# --- one bad month must not become the normal one --------------------------


def test_the_normal_month_is_a_median_not_a_mean():
    """The whole reason the house rule says medians: one hospital bill
    destroys a mean, and the person then disbelieves the entire report —
    correctly."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {8: (900000, 300000), 9: (900000, 310000),
                                 10: (900000, 320000), 11: (900000, 9000000)})
        out = money_shape.shape(db, user, TODAY)
        # Middle two of 300k/310k/320k/9M.
        assert out["normal_month"]["minor"] == 315000
        assert out["worst_month"]["minor"] == 9000000
        # The mean would be 2 482 500 — nearly eight times a normal month.
        assert out["normal_month"]["minor"] < 400000
    finally:
        db.close()


def test_the_spike_ratio_is_the_rule_in_one_number():
    """"Your worst month cost 1.5x a normal one" is a rule derived from their
    own ledger. "Keep six months of expenses" is one from a book."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (900000, 200000), 10: (900000, 200000),
                                 11: (900000, 300000)})
        out = money_shape.shape(db, user, TODAY)
        assert out["normal_month"]["minor"] == 200000
        assert out["spike_ratio"] == 1.5
    finally:
        db.close()


# --- what must not count ---------------------------------------------------


def test_the_month_still_running_is_left_out():
    """A budget month three days old holds three days of spending. Left in it
    reads as the cheapest month on record, at exactly the moment someone is
    asking what a normal month costs."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (900000, 400000), 10: (900000, 420000),
                                 11: (900000, 410000)})
        # Three days into December.
        _spend(db, user, cash, 15000, date(2026, 12, 2))
        out = money_shape.shape(db, user, TODAY)
        assert out["periods"] == 3
        assert out["normal_month"]["minor"] == 410000
        assert out["last_period"] == "2026-11-30"
    finally:
        db.close()


def test_a_month_nobody_logged_is_not_a_cheap_month():
    """Someone who started keeping records in September has eight complete,
    empty periods behind them. Counted, they would cast most of the votes for
    a median of nothing."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (900000, 400000), 10: (900000, 420000),
                                 11: (900000, 410000)})
        out = money_shape.shape(db, user, TODAY)
        assert out["periods"] == 3
        assert out["normal_month"]["minor"] > 0
        assert out["first_period"] == "2026-09-01"
    finally:
        db.close()


def test_moving_your_own_money_is_not_spending():
    """A buffer built on transfers would count a payday sweep into savings as
    a month of heavy spending, and tell the person they need a bigger buffer
    the more carefully they save."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        savings = _cash(db, user, "Savings", group="savings")
        _months(db, user, cash, {9: (900000, 400000), 10: (900000, 420000),
                                 11: (900000, 410000)})
        before = money_shape.shape(db, user, TODAY)["worst_month"]["minor"]
        finance_service.create_transaction(
            db, user, "transfer", 5000000, date(2026, 11, 6),
            from_account=cash.id, to_account=savings.id)
        after = money_shape.shape(db, user, TODAY)["worst_month"]["minor"]
        assert after == before == 420000
    finally:
        db.close()


# --- the stress test itself ------------------------------------------------


def test_a_bad_month_is_the_worst_spend_against_the_leanest_earnings():
    """The combination is the point — over 60% of households in the JPMCI data
    could not absorb an income dip and a spending spike at once. It is a
    construction, not a month that happened, and the caller is told so."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (900000, 400000),
                                 10: (400000, 420000),   # the lean month
                                 11: (900000, 800000)})  # the spike
        out = money_shape.shape(db, user, TODAY)
        assert out["worst_month"]["minor"] == 800000
        assert out["leanest_income"]["minor"] == 400000
        assert out["bad_month"]["minor"] == 400000
    finally:
        db.close()


def test_a_bad_month_never_goes_below_nothing():
    """If the leanest month still covers the worst spending there is no
    shortfall. A negative buffer is not a smaller buffer."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (9000000, 400000), 10: (9000000, 420000),
                                 11: (9000000, 410000)})
        out = money_shape.shape(db, user, TODAY)
        assert out["bad_month"]["minor"] == 0
        assert out["covered"] is True
        assert out["shortfall"]["minor"] == 0
    finally:
        db.close()


def test_the_worst_month_that_actually_happened_is_reported_too():
    """The construction is pessimistic by design. This one is believable, so
    both are given and neither has to carry the other's weight."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (900000, 400000),
                                 10: (400000, 420000),
                                 11: (900000, 800000)})
        out = money_shape.shape(db, user, TODAY)
        # October: earned 400 000, spent 420 000, so it cost 20 000 of savings.
        assert out["worst_actual"]["minor"] == 20000
        # And it is smaller than the construction, which is the whole point.
        assert out["worst_actual"]["minor"] < out["bad_month"]["minor"]
    finally:
        db.close()


def test_a_month_in_which_nothing_went_backwards_shows_no_shortfall():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (900000, 400000), 10: (900000, 420000),
                                 11: (900000, 410000)})
        out = money_shape.shape(db, user, TODAY)
        assert out["worst_actual"]["minor"] == 0
    finally:
        db.close()


# --- what they hold against it ---------------------------------------------


def test_on_hand_is_cash_and_bank_only():
    """A card is what you owe and savings is not what you reach for first. The
    buffer question is about what is in your pocket this week."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user, opening=1000000)
        _cash(db, user, "Humo", group="bank", opening=2000000)
        _cash(db, user, "Savings", group="savings", opening=50000000)
        _cash(db, user, "Uzum", group="card", opening=-700000)
        _months(db, user, cash, {9: (900000, 400000), 10: (900000, 420000),
                                 11: (900000, 410000)})
        out = money_shape.shape(db, user, TODAY)
        # 1 000 000 + 2 000 000, plus the three months of income that landed in
        # cash and minus what left it.
        balance = (finance_service.account_balance_minor(db, user, cash.id))
        assert out["on_hand"]["minor"] == balance + 2000000
        assert out["on_hand"]["minor"] < 50000000
    finally:
        db.close()


def test_a_balance_in_another_currency_is_counted_out_not_converted():
    """A buffer is a promise about a bad month. Converting at today's rate
    makes the promise about an exchange rate too, and nothing in the ledger
    says what that rate will be."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user, opening=1000000)
        _cash(db, user, "Dollars", group="bank", currency="USD", opening=400000)
        _months(db, user, cash, {9: (900000, 400000), 10: (900000, 420000),
                                 11: (900000, 410000)})
        out = money_shape.shape(db, user, TODAY)
        assert out["on_hand_accounts_skipped"] == 1
        assert out["on_hand"]["minor"] == finance_service.account_balance_minor(
            db, user, cash.id)
    finally:
        db.close()


def test_covered_and_the_shortfall_agree_with_each_other():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user, opening=0)
        _months(db, user, cash, {9: (900000, 400000),
                                 10: (100000, 420000),
                                 11: (900000, 3000000)})
        out = money_shape.shape(db, user, TODAY)
        bad = out["bad_month"]["minor"]
        hand = out["on_hand"]["minor"]
        assert out["covered"] is (hand >= bad)
        assert out["shortfall"]["minor"] == max(0, bad - hand)
        if not out["covered"]:
            assert out["shortfall"]["minor"] > 0
    finally:
        db.close()


# --- the figures arrive sayable --------------------------------------------


def test_every_figure_arrives_written_out():
    """The one real failure this project has had with money was an unlabelled
    minor-unit integer quoted aloud: 39,900,000 for 399 000,00 UZS."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user, opening=5000000)
        _months(db, user, cash, {9: (900000, 400000), 10: (900000, 420000),
                                 11: (900000, 410000)})
        out = money_shape.shape(db, user, TODAY)
        for key in ("normal_month", "worst_month", "normal_income",
                    "leanest_income", "bad_month", "worst_actual",
                    "on_hand", "shortfall"):
            assert out[key]["said"].endswith(" UZS"), key
        assert out["normal_month"]["said"] == "4 100,00 UZS"
    finally:
        db.close()


# --- and it writes nothing -------------------------------------------------


def test_reading_the_shape_of_someones_money_earns_no_points():
    """Rule 5. Points are written in exactly three services and finance is not
    a fourth."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _cash(db, user)
        _months(db, user, cash, {9: (900000, 400000), 10: (900000, 420000),
                                 11: (900000, 410000)})
        before = (user.points, user.bat_level)
        money_shape.shape(db, user, TODAY)
        db.refresh(user)
        assert (user.points, user.bat_level) == before
    finally:
        db.close()
