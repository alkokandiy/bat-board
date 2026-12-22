"""What a normal month costs this person, and what a bad one costs.

The question Alfred could not answer before this module: "how much should I
keep in cash?" — from the person's own ledger rather than a number out of a
book.

The rule of thumb this replaces, "keep six months of expenses", is not merely
vague. JPMorgan Chase Institute's administrative-data work on 250 000
households argues it is actively misleading: a rule-of-thumb savings strategy
"may actually leave families with an inadequate cash buffer", because what a
household needs depends on how volatile ITS OWN income and spending are. They
propose a monthly stress test instead — which is arithmetic on a ledger, and
the ledger is already here.

Three deliberate choices, each of which the arithmetic would be wrong without:

MEDIANS, NEVER MEANS. One hospital bill or one bonus destroys a mean, and the
person then disbelieves the whole report — correctly. The house precedent is
`focus_service.suggested_focus_minutes`: their own median, never a constant.

THE CURRENT PERIOD IS EXCLUDED. A budget month three days old holds three days
of spending. Left in, it reads as the cheapest month on record and drags the
median down at exactly the moment someone is asking what a normal month costs.

EMPTY PERIODS ARE NOT CHEAP MONTHS. A month with nothing logged in it looks
exactly like a month in which nothing was earned or spent, and someone who
started keeping records in November has ten empty periods behind them. Left
in, they would cast nine of eleven votes for a median of zero.

IT REFUSES BELOW A FLOOR. A median of two numbers is not a median, and a
"worst month" chosen from two months is just the larger one. Below
MIN_PERIODS this returns the count and nothing else, so the caller has to be
honest instead of quoting a figure that rests on nothing.
"""

from datetime import date
from typing import Optional

from sqlalchemy.orm import Session

import models
from services import finance_service

# Complete periods required before any figure is offered. Three is the point
# at which a median has a middle and a maximum is a choice rather than a pair.
MIN_PERIODS = 3

# How far back to read. Matches the strip on the Stats page, so the two can
# never disagree about what a year looked like.
SAMPLE_PERIODS = 12


def median(values: list) -> int:
    """The middle value, in minor units.

    Integer arithmetic throughout: these are counts of tiyin, and a float
    median of a ledger is the drift this project already refused once.
    """
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return int(ordered[mid])
    return (int(ordered[mid - 1]) + int(ordered[mid])) // 2


def _on_hand(db: Session, user: models.BatAccount, currency: str) -> dict:
    """Cash and bank, in the main currency only.

    Accounts in another currency are counted OUT and reported as a number of
    accounts rather than converted at today's rate. A buffer is a promise
    about a bad month; converting a balance at a rate that will have moved by
    then makes the promise about an exchange rate as well, and nothing in the
    ledger says what that rate will be.
    """
    total = 0
    skipped = 0
    for account in finance_service.list_accounts(db, user):
        if account.group not in finance_service.ON_HAND_GROUPS:
            continue
        if account.currency != currency:
            skipped += 1
            continue
        total += finance_service.account_balance_minor(db, user, account.id)
    return {"minor": total, "accounts_in_other_currencies": skipped}


def complete_periods(db: Session, user: models.BatAccount, today: date) -> list:
    """The budget months there is something to read, newest last.

    Two exclusions, and both are load-bearing. Anything reasoning about this
    person's months — a buffer, a saving rate, a verdict on a target — goes
    through here rather than re-deriving them, because two definitions of
    "a month I can read" would eventually disagree in front of the user.

    THE RUNNING PERIOD IS OUT. A budget month three days old holds three days
    of spending. Left in, it reads as the cheapest month on record at exactly
    the moment someone is asking what a normal one costs.

    A PERIOD WITH NOTHING IN IT IS OUT. It is not a cheap month, it is a month
    that was not recorded, and from the ledger the two are identical.
    Counting them is the difference between "a normal month costs 2,4M" and
    "a normal month costs nothing": someone who started logging in November
    has ten complete, empty periods behind them, and nine of eleven votes for
    a median of zero would be cast by months nobody wrote anything in.
    """
    series = finance_service.monthly_series(db, user, today, months=SAMPLE_PERIODS)
    current_start, _current_end = finance_service.current_window(user, today)
    return [p for p in series
            if p["start"] < current_start
            and (p["income_minor"] or p["expense_minor"])]


def shape(db: Session, user: models.BatAccount, today: date) -> dict:
    """The stress test, on this person's own periods.

    Always returns `basis` and `periods`. `basis` is "history" when there is
    enough of their record to read, and otherwise names what is missing, so a
    caller cannot accidentally present a guess as their own figure.
    """
    currency = (finance_service.main_currency(user)
                or finance_service.sole_currency(db, user))
    if not currency:
        # Several currencies and none named as the main one. Summing them
        # would invent an exchange rate; a buffer in two currencies at once
        # is not a number.
        return {"basis": "mixed_currencies", "periods": 0}

    complete = complete_periods(db, user, today)
    if len(complete) < MIN_PERIODS:
        return {"basis": "thin", "periods": len(complete),
                "needs_periods": MIN_PERIODS, "currency": currency}

    expenses = [p["expense_minor"] for p in complete]
    incomes = [p["income_minor"] for p in complete]
    nets = [p["net_minor"] for p in complete]

    normal = median(expenses)
    worst = max(expenses)
    normal_income = median(incomes)
    leanest_income = min(incomes)

    # The stress test proper: the worst spending month met by the leanest
    # earning month. Deliberately a CONSTRUCTION, not a month that happened —
    # the two may well be different months — because the point of a buffer is
    # to survive the combination, which is the case over 60% of households in
    # the JPMCI data could not absorb. The caller is told it is constructed.
    bad_month = max(0, worst - leanest_income)

    # And the worst month that actually did happen, as a shortfall. This one
    # is believable in a way the construction is not, so both are given and
    # neither has to carry the other's weight.
    deepest = min(nets)
    worst_actual = max(0, -deepest)

    on_hand = _on_hand(db, user, currency)

    def money(minor: int) -> dict:
        return {"said": finance_service.say_amount(minor, currency),
                "minor": int(minor)}

    return {
        "basis": "history",
        "periods": len(complete),
        "currency": currency,
        "first_period": complete[0]["start"].isoformat(),
        "last_period": complete[-1]["end"].isoformat(),
        "normal_month": money(normal),
        "worst_month": money(worst),
        "normal_income": money(normal_income),
        "leanest_income": money(leanest_income),
        "bad_month": money(bad_month),
        "worst_actual": money(worst_actual),
        "on_hand": money(on_hand["minor"]),
        "on_hand_accounts_skipped": on_hand["accounts_in_other_currencies"],
        # The derived rule, in one ratio: "your worst month cost 1.4x a normal
        # one". None rather than a fiction when a normal month cost nothing.
        "spike_ratio": round(worst / normal, 2) if normal > 0 else None,
        # Whether what they hold would absorb the bad month. A bool, because
        # "nearly" is a sentence for the caller to write, not a figure.
        "covered": on_hand["minor"] >= bad_month,
        "shortfall": money(max(0, bad_month - on_hand["minor"])),
    }
