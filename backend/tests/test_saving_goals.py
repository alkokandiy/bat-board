"""Things you are saving for, and whether the date you picked is reachable.

The research says a savings goal's defensible promise is clarity, not that
naming one makes anybody save — so the arithmetic is the entire feature and a
wrong figure is the only way it can fail. Two wrong figures are possible here
and both are quiet: a progress bar comparing dollars to som, and a monthly
amount that nobody mentions has never once been managed.

Figures are invented throughout. No real ledger belongs in this repository.
"""

from datetime import date

import pytest

import models
from database import SessionLocal
from services import finance_service, goal_service, money_shape

_n = [5200000]

TODAY = date(2026, 12, 20)


def _mk_user(currency="UZS"):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"goal{_n[0]}", hashed_password="x",
                              timezone="UTC", finance_enabled=True,
                              main_currency=currency, points=0, bat_level=1,
                              period_start_day=1)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _account(db, user, name="Savings", group="savings", currency="UZS", opening=0):
    return finance_service.create_account(db, user, name, group, currency,
                                          opening_balance_minor=opening)


def _months(db, user, account, rows):
    """rows: {month: (income_minor, expense_minor)} for 2026."""
    for month, (income, expense) in rows.items():
        if income:
            finance_service.create_transaction(
                db, user, "income", income, date(2026, month, 5),
                to_account=account.id)
        if expense:
            finance_service.create_transaction(
                db, user, "expense", expense, date(2026, month, 18),
                from_account=account.id)


# A steady record: six complete months, surplus 1 000 000 minor every time.
STEADY = {m: (300000000, 200000000) for m in range(6, 12)}


# --- what a goal is ---------------------------------------------------------


def test_a_goal_holds_no_money_of_its_own():
    """Saving toward a goal is having more in an account. If a goal carried a
    balance there would be two ledgers and a way for them to disagree."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        pot = _account(db, user, opening=500000000)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                        account_ids=[pot.id])
        before = finance_service.account_balance_minor(db, user, pot.id)
        assert goal_service.saved_minor(db, user, goal) == before
        assert goal_service.delete_goal(db, user, goal.id) is True
        # The money is exactly where it was.
        assert finance_service.account_balance_minor(db, user, pot.id) == before
    finally:
        db.close()


def test_progress_is_what_is_in_the_accounts_that_count():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        pot = _account(db, user, opening=450000000)
        _account(db, user, "Cash", "cash", opening=900000000)   # not attached
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                        account_ids=[pot.id])
        out = goal_service.progress(db, user, goal, TODAY)
        assert out["saved"]["minor"] == 450000000
        assert out["remaining"]["minor"] == 1350000000
        assert out["progress"] == 0.25
        assert out["reached"] is False
    finally:
        db.close()


def test_being_past_the_target_reads_as_done_not_as_118_percent():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        pot = _account(db, user, opening=2000000000)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                        account_ids=[pot.id])
        out = goal_service.progress(db, user, goal, TODAY)
        assert out["progress"] == 1.0
        assert out["reached"] is True
        assert out["remaining"]["minor"] == 0
    finally:
        db.close()


def test_a_target_has_to_be_more_than_nothing():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        for bad in (0, -5):
            with pytest.raises(ValueError):
                goal_service.create_goal(db, user, "Nope", bad, "UZS")
    finally:
        db.close()


def test_a_goal_needs_a_name():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        with pytest.raises(ValueError):
            goal_service.create_goal(db, user, "   ", 100000, "UZS")
    finally:
        db.close()


def test_deleting_an_account_stops_it_counting():
    """Rather than leaving a stale id that counts as nothing silently, or
    worse, blows up the goal it was attached to."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        pot = _account(db, user, opening=450000000)
        spare = _account(db, user, "Spare", "cash", opening=100000000)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                        account_ids=[pot.id, spare.id])
        assert goal_service.progress(db, user, goal, TODAY)["saved"]["minor"] == 550000000
        finance_service.remove_account(db, user, spare.id)
        db.refresh(goal)
        out = goal_service.progress(db, user, goal, TODAY)
        assert out["saved"]["minor"] == 450000000
        assert [a["name"] for a in out["accounts"]] == ["Savings"]
    finally:
        db.close()


# --- the currency bug this feature exists to not have -----------------------


def test_an_account_in_another_currency_cannot_be_attached():
    """A target of 18 000 USD measured against a som account gives a
    plausible bar, a believable percentage and a meaningless answer."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        som = _account(db, user, "Savings", "savings", "UZS", opening=450000000)
        with pytest.raises(ValueError) as e:
            goal_service.create_goal(db, user, "The car", 1800000, "USD",
                                     account_ids=[som.id])
        assert "UZS" in str(e.value) and "USD" in str(e.value)
    finally:
        db.close()


def test_it_refuses_rather_than_quietly_dropping_the_mismatch():
    """Silently leaving the account out would show a progress figure that is
    missing money, with nothing on screen to say so."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        som = _account(db, user, "Som", "savings", "UZS", opening=450000000)
        usd = _account(db, user, "Dollars", "savings", "USD", opening=180000)
        with pytest.raises(ValueError):
            goal_service.create_goal(db, user, "The car", 1800000, "USD",
                                     account_ids=[usd.id, som.id])
        assert goal_service.list_goals(db, user) == []
    finally:
        db.close()


def test_a_goal_in_another_currency_still_gets_exact_progress():
    """Same units on both sides, so this half needs no rate at all."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        usd = _account(db, user, "Dollars", "savings", "USD", opening=450000)
        _months(db, user, _account(db, user, "Cash", "cash"), STEADY)
        goal = goal_service.create_goal(db, user, "The car", 1800000, "USD",
                                        account_ids=[usd.id])
        out = goal_service.progress(db, user, goal, TODAY)
        assert out["saved"]["said"].endswith(" USD")
        assert out["progress"] == 0.25
    finally:
        db.close()


def test_but_not_a_number_of_months_away():
    """How long a som surplus takes to become dollars depends on a rate, and
    nothing in the ledger says what that rate will be when they get there."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        usd = _account(db, user, "Dollars", "savings", "USD", opening=450000)
        _months(db, user, _account(db, user, "Cash", "cash"), STEADY)
        goal = goal_service.create_goal(db, user, "The car", 1800000, "USD",
                                        account_ids=[usd.id])
        pace = goal_service.progress(db, user, goal, TODAY)["pace"]
        assert pace["basis"] == "other_currency"
        assert "months_to_target" not in pace
        assert pace["main_currency"] == "UZS"
    finally:
        db.close()


def test_the_currency_cannot_be_edited_away_from_the_accounts():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        som = _account(db, user, "Som", "savings", "UZS", opening=450000000)
        usd = _account(db, user, "Dollars", "savings", "USD", opening=180000)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                        account_ids=[som.id])
        with pytest.raises(ValueError):
            goal_service.update_goal(db, user, goal.id, account_ids=[usd.id])
        db.refresh(goal)
        assert goal.currency == "UZS"
        assert [a.id for a in goal_service.goal_accounts(db, user, goal)] == [som.id]
    finally:
        db.close()


# --- the pace --------------------------------------------------------------


def test_time_to_target_uses_the_median_month_not_the_last_one():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash", opening=0)
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        # Five steady months of 1 000 000 surplus and one freak bonus month.
        rows = {m: (300000000, 200000000) for m in range(6, 11)}
        rows[11] = (900000000, 200000000)
        _months(db, user, cash, rows)
        goal = goal_service.create_goal(db, user, "The car", 1400000000, "UZS",
                                        account_ids=[pot.id])
        pace = goal_service.progress(db, user, goal, TODAY)["pace"]
        assert pace["basis"] == "history"
        assert pace["periods"] == 6
        # The median of 1M x5 and 7M is 1M. A mean would be 2M and would
        # halve the answer on the strength of one month.
        assert pace["monthly_surplus"]["minor"] == 100000000
        assert pace["months_to_target"] == 12
        assert pace["projected_date"] == "2027-12-20"
    finally:
        db.close()


def test_too_few_months_and_it_says_so_instead_of_a_date():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        _months(db, user, cash, {10: (300000000, 200000000),
                                 11: (300000000, 200000000)})
        goal = goal_service.create_goal(db, user, "The car", 1400000000, "UZS",
                                        account_ids=[pot.id])
        pace = goal_service.progress(db, user, goal, TODAY)["pace"]
        assert pace["basis"] == "thin"
        assert pace["periods"] == 2
        assert pace["needs_periods"] == money_shape.MIN_PERIODS
        assert "months_to_target" not in pace
    finally:
        db.close()


def test_nothing_spare_is_described_not_forecast_as_never():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        # Spending more than comes in, every month.
        _months(db, user, cash, {m: (200000000, 300000000) for m in range(6, 12)})
        goal = goal_service.create_goal(db, user, "The car", 1400000000, "UZS",
                                        account_ids=[pot.id])
        pace = goal_service.progress(db, user, goal, TODAY)["pace"]
        assert pace["months_to_target"] is None
        assert pace["reason"] == "nothing_spare"
        assert pace["monthly_surplus"]["minor"] < 0
    finally:
        db.close()


def test_a_goal_already_reached_is_not_given_a_date():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=2000000000)
        _months(db, user, cash, STEADY)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                        account_ids=[pot.id])
        pace = goal_service.progress(db, user, goal, TODAY)["pace"]
        assert "months_to_target" not in pace
        assert "projected_date" not in pace
    finally:
        db.close()


# --- the verdict, which is the half worth having ----------------------------


def test_a_date_turns_into_what_it_demands_each_month():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        _months(db, user, cash, STEADY)
        goal = goal_service.create_goal(db, user, "The car", 1400000000, "UZS",
                                        target_date=date(2027, 6, 20),
                                        account_ids=[pot.id])
        verdict = goal_service.progress(db, user, goal, TODAY)["verdict"]
        assert verdict["months_left"] == 6
        # 1 200 000 000 remaining over six months.
        assert verdict["required_monthly"]["minor"] == 200000000
        assert verdict["overdue"] is False
    finally:
        db.close()


def test_and_says_how_often_they_have_actually_managed_it():
    """The required figure alone cannot tell somebody whether they are looking
    at a stretch or at something they have never once done."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        # Four months of 1M surplus, two of 3M.
        rows = {m: (300000000, 200000000) for m in (6, 7, 8, 9)}
        rows[10] = (500000000, 200000000)
        rows[11] = (500000000, 200000000)
        _months(db, user, cash, rows)
        goal = goal_service.create_goal(db, user, "The car", 1400000000, "UZS",
                                        target_date=date(2027, 6, 20),
                                        account_ids=[pot.id])
        verdict = goal_service.progress(db, user, goal, TODAY)["verdict"]
        assert verdict["required_monthly"]["minor"] == 200000000
        assert verdict["cleared_in"] == 2
        assert verdict["out_of"] == 6
    finally:
        db.close()


def test_a_date_this_month_asks_for_the_whole_of_what_is_left():
    """And must not divide by zero getting there."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        _months(db, user, cash, STEADY)
        goal = goal_service.create_goal(db, user, "The car", 1400000000, "UZS",
                                        target_date=date(2026, 12, 28),
                                        account_ids=[pot.id])
        verdict = goal_service.progress(db, user, goal, TODAY)["verdict"]
        assert verdict["months_left"] == 0
        assert verdict["required_monthly"]["minor"] == 1200000000
    finally:
        db.close()


def test_what_it_demands_rounds_up_never_down():
    """A required amount rounded down is a figure that does not get them
    there — six months of it leaves them short, and the screen said it would
    do. Every other case here divides exactly, which hides the difference."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        _months(db, user, cash, STEADY)
        # 1 200 000 100 left over six months is 200 000 016.67 a month.
        goal = goal_service.create_goal(db, user, "The car", 1400000100, "UZS",
                                        target_date=date(2027, 6, 20),
                                        account_ids=[pot.id])
        verdict = goal_service.progress(db, user, goal, TODAY)["verdict"]
        assert verdict["required_monthly"]["minor"] == 200000017
        # Six of those actually reach it; six of the rounded-down figure do not.
        assert verdict["required_monthly"]["minor"] * 6 >= 1200000100
    finally:
        db.close()


def test_a_date_already_past_says_so():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        _months(db, user, cash, STEADY)
        goal = goal_service.create_goal(db, user, "The car", 1400000000, "UZS",
                                        target_date=date(2026, 9, 1),
                                        account_ids=[pot.id])
        verdict = goal_service.progress(db, user, goal, TODAY)["verdict"]
        assert verdict["overdue"] is True
        assert verdict["months_left"] == 0
    finally:
        db.close()


def test_a_goal_already_reached_gets_no_verdict_at_all():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=2000000000)
        _months(db, user, cash, STEADY)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                        target_date=date(2027, 6, 20),
                                        account_ids=[pot.id])
        assert "verdict" not in goal_service.progress(db, user, goal, TODAY)
    finally:
        db.close()


def test_a_whole_month_is_only_counted_once_the_day_comes_round():
    """On the 20th of December, the 5th of March is two whole months away and
    not three. Rounding it up understates what has to go aside each month."""
    assert goal_service.months_between(date(2026, 12, 20), date(2027, 3, 5)) == 2
    assert goal_service.months_between(date(2026, 12, 20), date(2027, 3, 20)) == 3
    assert goal_service.months_between(date(2026, 12, 20), date(2026, 6, 1)) == 0


def test_a_projected_date_lands_on_a_day_that_exists():
    assert goal_service._add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert goal_service._add_months(date(2026, 12, 31), 1) == date(2027, 1, 31)
    assert goal_service._add_months(date(2026, 11, 30), 1) == date(2026, 12, 30)


# --- scoping and the rules that hold everywhere ----------------------------


def test_another_users_account_cannot_be_attached():
    uid = _mk_user()
    other = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        theirs = _account(db, db.get(models.BatAccount, other), "Theirs",
                          "savings", opening=900000000)
        with pytest.raises(ValueError):
            goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                     account_ids=[theirs.id])
    finally:
        db.close()


def test_another_users_goal_is_invisible():
    uid = _mk_user()
    other = _mk_user()
    db = SessionLocal()
    try:
        theirs = goal_service.create_goal(
            db, db.get(models.BatAccount, other), "Theirs", 100000, "UZS")
        user = db.get(models.BatAccount, uid)
        assert goal_service.get_goal(db, user, theirs.id) is None
        assert goal_service.delete_goal(db, user, theirs.id) is False
        assert goal_service.list_goals(db, user) == []
    finally:
        db.close()


def test_saving_for_something_earns_no_bat_points():
    """Rule 5. Points are written in exactly three services and finance is
    not a fourth — a goal reached is not an achievement to be scored."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        pot = _account(db, user, opening=2000000000)
        before = (user.points, user.bat_level)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS",
                                        account_ids=[pot.id])
        goal_service.progress(db, user, goal, TODAY)
        db.refresh(user)
        assert (user.points, user.bat_level) == before
    finally:
        db.close()


def test_every_figure_arrives_written_out():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        cash = _account(db, user, "Cash", "cash")
        pot = _account(db, user, "Pot", "savings", opening=200000000)
        _months(db, user, cash, STEADY)
        goal = goal_service.create_goal(db, user, "The car", 1400000000, "UZS",
                                        target_date=date(2027, 6, 20),
                                        account_ids=[pot.id])
        out = goal_service.progress(db, user, goal, TODAY)
        for key in ("target", "saved", "remaining"):
            assert out[key]["said"].endswith(" UZS"), key
        assert out["pace"]["monthly_surplus"]["said"].endswith(" UZS")
        assert out["verdict"]["required_monthly"]["said"] == "2 000 000,00 UZS"
    finally:
        db.close()


# --- and the same thing through Alfred --------------------------------------
# The web API and Alfred call one service, so these are about the seam: the
# units he is handed, the gate in front of the delete, and the guard that
# stops either landing on the wrong goal.

from services import alfred_tools  # noqa: E402


def _tool(db, uid, _name, **args):
    """`_name` underscored: a goal tool takes its own `name` argument."""
    return alfred_tools.execute_tool(db, db.get(models.BatAccount, uid), _name, args)


def test_he_is_handed_real_money_not_minor_units():
    """The one real money failure this project has had was a minor-unit
    integer treated as a figure. He says 18 000; the ledger stores 1 800 000."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        out = _tool(db, uid, "create_goal", name="The car", amount=18000,
                    currency="UZS")
        assert out["goal"]["target"]["said"] == "18 000,00 UZS"
        assert out["goal"]["target"]["minor"] == 1800000
    finally:
        db.close()


def test_he_cannot_attach_an_account_in_the_wrong_currency():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        som = _account(db, user, "Som", "savings", "UZS", opening=450000000)
        out = _tool(db, uid, "create_goal", name="The car", amount=18000,
                    currency="USD", account_ids=[som.id])
        assert "error" in out
        assert goal_service.list_goals(db, user) == []
    finally:
        db.close()


def test_deleting_a_goal_needs_confirmation_first():
    uid = _mk_user()
    db = SessionLocal()
    try:
        assert "delete_goal" in alfred_tools.DESTRUCTIVE_TOOL_NAMES
        user = db.get(models.BatAccount, uid)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS")
        with pytest.raises(RuntimeError):
            _tool(db, uid, "delete_goal", goal_id=goal.id, expected_title="The car")
        # Still there.
        assert goal_service.get_goal(db, user, goal.id) is not None
    finally:
        db.close()


def test_the_confirmation_says_the_money_stays_put():
    """The generic "cannot be undone" line, read beside a pile of savings,
    says something false about the money."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        goal = goal_service.create_goal(db, user, "The car", 1800000000, "UZS")
        from services import alfred_agent
        prompt = alfred_agent._confirmation_template("delete_goal", goal.name)
        assert "keeps exactly what is in it" in prompt
        assert "cannot be undone" not in prompt.lower()
    finally:
        db.close()


def test_the_guard_refuses_a_goal_that_is_not_the_one_he_named():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        car = goal_service.create_goal(db, user, "The car", 1800000000, "UZS")
        goal_service.create_goal(db, user, "Wedding", 900000000, "UZS")
        assert alfred_tools.describe_tool_target(
            db, user, "update_goal", {"goal_id": car.id}) == "The car"
        assert alfred_tools.describe_tool_target(
            db, user, "delete_goal", {"goal_id": 99999}) is None
    finally:
        db.close()


def test_the_goal_tools_vanish_when_the_money_track_is_off():
    """Rule 5: off means off everywhere."""
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"goaloff{_n[0]}", hashed_password="x",
                              timezone="UTC", finance_enabled=False,
                              main_currency="UZS", points=0, bat_level=1)
        db.add(u)
        db.commit()
        db.refresh(u)
        names = {t["name"] for t in alfred_tools.tools_for(db, u)}
        for tool in ("list_goals", "create_goal", "update_goal", "delete_goal"):
            assert tool not in names, tool
        assert "error" in alfred_tools.execute_tool(db, u, "list_goals", {})
    finally:
        db.close()
