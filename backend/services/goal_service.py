"""Things they are saving for, and whether the date they picked is reachable.

A goal here is a target and the accounts that count toward it. It holds no
balance of its own and moves no money: saving toward a goal is the ordinary
act of having more in an account, so there is no second ledger to reconcile
and no way for the two to disagree. Deleting a goal takes nothing with it.

What the research supports, and what it does not: a savings goal's defensible
promise is CLARITY, not that naming one makes anybody save. The arithmetic is
therefore the whole feature, and the honest verdict is the valuable half of
it — "to reach it by August you would need 900 000 a month, which you have
cleared in one of the last six" tells somebody something a progress bar never
will. Nothing here claims a goal will work.

ONE CURRENCY PER GOAL, AND THE ACCOUNTS MUST SHARE IT. This is the bug the
feature exists to not have. A target of 18 000 USD measured against a som
account produces a plausible-looking progress bar, a believable percentage
and a completely meaningless answer, and nobody would catch it. So the
currency is fixed when the goal is made and an account in another one cannot
be attached.

AND A PACE IS NOT CONVERTED. When the goal is in a currency that is not their
main one, the progress is still exact — same units on both sides — but how
many months away it is depends on an exchange rate, and nothing in the ledger
says what that rate will be when they get there. It says so instead of
guessing. `money_shape` refuses the same thing for the same reason.
"""

import math
from datetime import date
from typing import Optional

from sqlalchemy.orm import Session

import models
from services import finance_service, money_shape

MAX_NAME = 60

# A target has to be worth something. Zero is not a goal, and a negative one
# is a bug that would read as already achieved.
MIN_TARGET_MINOR = 1


def _clean_name(name: Optional[str]) -> str:
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValueError("A goal needs a name")
    return cleaned[:MAX_NAME]


def get_goal(db: Session, user: models.BatAccount, goal_id: int):
    """One goal of theirs, or None. Scoped by owner, like every other read."""
    return (db.query(models.FinanceGoal)
            .filter(models.FinanceGoal.id == goal_id,
                    models.FinanceGoal.owner_id == user.id)
            .first())


def list_goals(db: Session, user: models.BatAccount, include_archived: bool = False):
    q = db.query(models.FinanceGoal).filter(models.FinanceGoal.owner_id == user.id)
    if not include_archived:
        q = q.filter(models.FinanceGoal.archived.is_(False))
    return q.order_by(models.FinanceGoal.sort_order,
                      models.FinanceGoal.id).all()


def _resolve_accounts(db: Session, user: models.BatAccount, currency: str,
                      account_ids) -> list:
    """Their accounts, by id, every one of them in the goal's currency.

    Refuses rather than silently dropping a mismatch: someone who attached
    their som account to a dollar goal and was told nothing would read a
    progress figure that quietly left it out.
    """
    out = []
    for raw in (account_ids or []):
        account = finance_service.get_account(db, user, int(raw))
        if account is None:
            raise ValueError("That account is not one of yours")
        if account.currency != currency:
            raise ValueError(
                f"{account.name} is in {account.currency} and this goal is in "
                f"{currency}. An account can only count toward a goal in its "
                f"own currency.")
        if account.id not in [a.id for a in out]:
            out.append(account)
    return out


def create_goal(db: Session, user: models.BatAccount, name: str,
                target_minor: int, currency: str,
                target_date: Optional[date] = None,
                account_ids=None) -> models.FinanceGoal:
    name = _clean_name(name)
    target_minor = int(target_minor)
    if target_minor < MIN_TARGET_MINOR:
        raise ValueError("A target has to be more than nothing")
    currency = (currency or "").strip().upper()
    if len(currency) != 3:
        raise ValueError("A currency is a three-letter code")
    accounts = _resolve_accounts(db, user, currency, account_ids)

    goal = models.FinanceGoal(
        name=name, target_minor=target_minor, currency=currency,
        target_date=target_date, owner_id=user.id,
        sort_order=len(list_goals(db, user, include_archived=True)))
    db.add(goal)
    db.flush()
    for account in accounts:
        db.add(models.FinanceGoalAccount(goal_id=goal.id, account_id=account.id))
    db.commit()
    db.refresh(goal)
    return goal


# "This field was not sent", which None does not mean: None clears the date.
_KEEP = ...


def update_goal(db: Session, user: models.BatAccount, goal_id: int, *,
                name=None, target_minor=None, target_date=_KEEP,
                account_ids=_KEEP, archived=None) -> models.FinanceGoal:
    goal = get_goal(db, user, goal_id)
    if goal is None:
        raise ValueError("No such goal")
    if name is not None:
        goal.name = _clean_name(name)
    if target_minor is not None:
        if int(target_minor) < MIN_TARGET_MINOR:
            raise ValueError("A target has to be more than nothing")
        goal.target_minor = int(target_minor)
    if target_date is not _KEEP:
        goal.target_date = target_date
    if archived is not None:
        goal.archived = bool(archived)
    if account_ids is not _KEEP:
        # The currency is never editable, so the accounts are checked against
        # the one the goal was created with and cannot drift away from it.
        accounts = _resolve_accounts(db, user, goal.currency, account_ids)
        db.query(models.FinanceGoalAccount).filter(
            models.FinanceGoalAccount.goal_id == goal.id).delete()
        db.flush()
        for account in accounts:
            db.add(models.FinanceGoalAccount(goal_id=goal.id, account_id=account.id))
    db.commit()
    db.refresh(goal)
    return goal


def delete_goal(db: Session, user: models.BatAccount, goal_id: int) -> bool:
    """Remove the goal. The money stays exactly where it is.

    Deleting outright rather than archiving, because a goal holds nothing: it
    is a question somebody asked about their own accounts, and no record is
    lost by withdrawing the question.
    """
    goal = get_goal(db, user, goal_id)
    if goal is None:
        return False
    db.delete(goal)
    db.commit()
    return True


def goal_accounts(db: Session, user: models.BatAccount, goal: models.FinanceGoal) -> list:
    """The accounts counting toward this goal that still exist."""
    ids = [link.account_id for link in goal.accounts]
    if not ids:
        return []
    return [a for a in finance_service.list_accounts(db, user, include_archived=True)
            if a.id in ids]


def saved_minor(db: Session, user: models.BatAccount, goal: models.FinanceGoal) -> int:
    """What is sitting in the accounts that count toward it.

    Every one of them is in the goal's currency — `_resolve_accounts` is the
    only way one gets attached — so this is a sum of like units and never a
    conversion.
    """
    return sum(finance_service.account_balance_minor(db, user, a.id)
               for a in goal_accounts(db, user, goal))


def months_between(start: date, end: date) -> int:
    """Whole months from `start` to `end`, never below zero.

    The day-of-month adjustment matters: on the 20th of December, a target of
    the 5th of March is two whole months away and not three, and rounding it
    up would understate what they need to put aside each month.
    """
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return max(0, months)


def _add_months(start: date, months: int) -> date:
    """`start` moved on by whole months, clamped to the end of the month."""
    total = (start.year * 12 + start.month - 1) + int(months)
    year, month = divmod(total, 12)
    month += 1
    if month == 12:
        last = date(year + 1, 1, 1)
    else:
        last = date(year, month + 1, 1)
    day = min(start.day, (last - date(year, month, 1)).days)
    return date(year, month, day)


def progress(db: Session, user: models.BatAccount, goal: models.FinanceGoal,
             today: date) -> dict:
    """Everything true about one goal: where it stands, and what it asks for.

    Three layers, and each only appears when it can be honest. Progress is
    always available, because it is a sum of like units. The pace needs
    enough complete months to read and the goal to be in their main currency.
    The verdict needs a date as well.
    """
    saved = saved_minor(db, user, goal)
    target = int(goal.target_minor)
    remaining = max(0, target - saved)
    currency = goal.currency

    def money(minor: int) -> dict:
        return {"said": finance_service.say_amount(minor, currency),
                "minor": int(minor)}

    out = {
        "id": goal.id,
        "name": goal.name,
        "currency": currency,
        "target": money(target),
        "saved": money(saved),
        "remaining": money(remaining),
        # Clamped, because an account that has gone past the target should
        # read as done rather than as 118% of a car.
        "progress": round(min(1.0, max(0.0, saved / target)), 4) if target > 0 else 0.0,
        "reached": remaining == 0,
        "target_date": goal.target_date.isoformat() if goal.target_date else None,
        "accounts": [{"id": a.id, "name": a.name}
                     for a in goal_accounts(db, user, goal)],
        "archived": bool(goal.archived),
    }

    periods = None
    main = (finance_service.main_currency(user)
            or finance_service.sole_currency(db, user))
    if currency != main:
        # The progress above is exact. How many months away it is is not
        # something this ledger can say without inventing an exchange rate,
        # and a date made of a guessed rate is worse than no date.
        out["pace"] = {"basis": "other_currency", "main_currency": main}
    else:
        periods = money_shape.complete_periods(db, user, today)
        if len(periods) < money_shape.MIN_PERIODS:
            out["pace"] = {"basis": "thin", "periods": len(periods),
                           "needs_periods": money_shape.MIN_PERIODS}
        else:
            # The median, not the mean, and not the last month: one bonus or
            # one bad month would otherwise set the pace for the whole goal.
            surplus = money_shape.median([p["net_minor"] for p in periods])
            pace = {"basis": "history", "periods": len(periods),
                    "monthly_surplus": money(surplus)}
            if remaining == 0:
                pass
            elif surplus <= 0:
                # Saying "never" would be a forecast. Saying nothing is being
                # put aside is a description of the last few months.
                pace["months_to_target"] = None
                pace["reason"] = "nothing_spare"
            else:
                months = math.ceil(remaining / surplus)
                pace["months_to_target"] = months
                pace["projected_date"] = _add_months(today, months).isoformat()
            out["pace"] = pace

    if goal.target_date and remaining > 0:
        months_left = months_between(today, goal.target_date)
        # A date this month, or one already past, asks for the whole of what
        # is left now rather than dividing by zero.
        required = remaining if months_left == 0 else math.ceil(remaining / months_left)
        verdict = {"months_left": months_left,
                   "required_monthly": money(required),
                   "overdue": goal.target_date < today}
        pace = out.get("pace", {})
        if pace.get("basis") == "history":
            # The honest half. A figure they have never once managed is a
            # different answer from one they clear most months, and the
            # required amount alone cannot tell them which they are looking at.
            verdict["cleared_in"] = sum(
                1 for p in periods if p["net_minor"] >= required)
            verdict["out_of"] = len(periods)
        out["verdict"] = verdict

    return out


def all_progress(db: Session, user: models.BatAccount, today: date,
                 include_archived: bool = False) -> list:
    return [progress(db, user, g, today)
            for g in list_goals(db, user, include_archived)]
