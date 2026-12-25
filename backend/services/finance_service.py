"""The ledger.

Every record moves money between accounts. Income arrives into one, an expense
leaves one, a transfer does both — and there is no fourth shape. That single
rule is what keeps a credit-card payment from being counted as spending twice,
and it is enforced in exactly one place: `resolve_posting`.

Money is a BigInteger count of minor units throughout. Never a float: floating
point cannot represent 0.10, and a ledger that drifts by a few tiyin is one
nobody can reconcile and therefore one nobody trusts.
"""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

import models
from services import timezones

KINDS = ("income", "expense", "transfer")
GROUPS = ("cash", "bank", "card", "savings", "investment", "loan", "insurance", "other")
# Groups whose balance is money you owe rather than money you have.
LIABILITY_GROUPS = ("card", "loan")
# Groups you could spend from today without moving anything first. Savings and
# investments are yours, but calling them spendable is how a month's budget
# quietly eats next year's deposit.
ON_HAND_GROUPS = ("cash", "bank")

MAX_NAME = 60
MAX_NOTE = 200

# Minor units per major unit. Two is right almost everywhere; these are the
# currencies where it is not, and getting it wrong means every amount is off by
# a factor of a hundred.
_EXPONENTS = {"JPY": 0, "KRW": 0, "VND": 0, "CLP": 0, "ISK": 0, "BIF": 0,
              "DJF": 0, "GNF": 0, "KMF": 0, "PYG": 0, "RWF": 0, "UGX": 0,
              "VUV": 0, "XAF": 0, "XOF": 0, "XPF": 0,
              "BHD": 3, "IQD": 3, "JOD": 3, "KWD": 3, "LYD": 3, "OMR": 3, "TND": 3}


def exponent(currency: str) -> int:
    """How many minor digits this currency has. Two unless it is one of the few."""
    return _EXPONENTS.get((currency or "").upper(), 2)


def to_minor(amount, currency: str) -> int:
    """A human amount ("45000", "12.50") as a whole number of minor units.

    Decimal, never float: `int(12.10 * 100)` is 1209, and a ledger that loses
    a unit per row cannot be reconciled against a statement. Rule 5 says every
    amount is a BigInteger count of minor units, and this is the only place
    that turns what a person said into one.

    It refuses rather than rounds. Someone typing "12.345" into a two-digit
    currency has either mistyped or means something this cannot represent, and
    silently keeping 12.34 is the kind of quiet loss nobody finds until the
    totals disagree with the bank.
    """
    try:
        value = Decimal(str(amount).strip().replace(",", ""))
    except (InvalidOperation, AttributeError, TypeError):
        raise ValueError(f"'{amount}' is not an amount")
    if not value.is_finite():
        raise ValueError(f"'{amount}' is not an amount")
    scaled = value.scaleb(exponent(currency))
    if scaled != scaled.to_integral_value():
        raise ValueError(
            f"{currency} has {exponent(currency)} decimal places, so "
            f"{amount} is more precise than it can hold")
    return int(scaled)


def from_minor(amount_minor: int, currency: str) -> str:
    """The inverse, for showing a figure back. A string, so nothing downstream
    turns it into a float and reintroduces the drift this avoids."""
    exp = exponent(currency)
    sign = "-" if int(amount_minor) < 0 else ""
    digits = str(abs(int(amount_minor))).rjust(exp + 1, "0")
    if exp == 0:
        return f"{sign}{digits}"
    return f"{sign}{digits[:-exp]}.{digits[-exp:]}"


# --- the switch ------------------------------------------------------------

def has_finance_data(db: Session, user: models.BatAccount) -> bool:
    return (db.query(models.FinanceAccount)
            .filter(models.FinanceAccount.owner_id == user.id).first() is not None)


def is_enabled(db: Session, user: models.BatAccount) -> bool:
    """Is the finance track active for this user?

    Tri-state rather than a boolean, and NULL means ON.

    It used to resolve NULL to "on if they already have finance data", a rule
    borrowed from a module that also had a settings toggle to turn it back on.
    This one did not. The result was a deadlock: no data meant no entry in the
    sidebar, no entry meant no way to reach the panel, and the panel was the
    only place an account could be created. The module was unreachable by
    anyone who had not already used it, which was nobody.

    So the default is on, and switching it off is an explicit choice made in
    the profile — where it can also be switched back.
    """
    explicit = getattr(user, "finance_enabled", None)
    if explicit is not None:
        return bool(explicit)
    return True


def alfred_sees_rows(user: models.BatAccount) -> bool:
    """Whether Alfred may read individual transactions, or only totals.

    The single source of truth, so the tool list, the refusal behind it and
    the settings screen cannot disagree. NULL means True: see migration 042
    for why this is the one default here taken from rule 3 rather than from
    the evidence.

    Turning it off genuinely costs something, and the settings copy says so —
    Alfred can no longer find a particular row, so corrections by message stop
    working and go back to being done in the app. That is a real trade and the
    person is the right one to make it.
    """
    value = getattr(user, "alfred_sees_rows", None)
    return True if value is None else bool(value)


def set_enabled(db: Session, user: models.BatAccount, enabled: bool) -> bool:
    """Record an explicit choice. Returns the new state. Destroys no data."""
    user.finance_enabled = bool(enabled)
    db.commit()
    db.refresh(user)
    return bool(user.finance_enabled)


def main_currency(user: models.BatAccount) -> Optional[str]:
    """The currency reports are converted into, or None if never chosen.

    Deliberately not defaulted: rule 1 says no currency is the house one, and
    guessing would silently mislabel every figure on the page.
    """
    value = (getattr(user, "main_currency", None) or "").strip().upper()
    return value or None


def period_start_day(user: models.BatAccount) -> int:
    """Which day of the month their budget month begins on. 1 unless set."""
    value = getattr(user, "period_start_day", None)
    if value is None:
        return 1
    return min(28, max(1, int(value)))


def period_window(user: models.BatAccount, year: int, month: int) -> tuple:
    """The budget month labelled (year, month), as a start and end date.

    With a start day of 1 this is the calendar month. With 25 — somebody paid
    on the 25th — "November" runs 25 October to 24 November: the month the
    salary actually governs, rather than the one the calendar prints. The
    frontend's `monthWindow` is the same rule, and the two must not drift.
    """
    day = period_start_day(user)
    if day <= 1:
        return date(year, month, 1), date(year, month, monthrange(year, month)[1])
    prev_year, prev_month = (year, month - 1) if month > 1 else (year - 1, 12)
    return (date(prev_year, prev_month, min(day, monthrange(prev_year, prev_month)[1])),
            date(year, month, min(day, monthrange(year, month)[1])) - timedelta(days=1))


# --- ownership -------------------------------------------------------------

def get_account(db: Session, user: models.BatAccount, account_id: int) -> Optional[models.FinanceAccount]:
    return (db.query(models.FinanceAccount)
            .filter(models.FinanceAccount.id == account_id,
                    models.FinanceAccount.owner_id == user.id).first())


def get_category(db: Session, user: models.BatAccount, category_id: int) -> Optional[models.FinanceCategory]:
    return (db.query(models.FinanceCategory)
            .filter(models.FinanceCategory.id == category_id,
                    models.FinanceCategory.owner_id == user.id).first())


def resolve_account(db: Session, user: models.BatAccount, value) -> Optional[int]:
    """Turn whatever the caller sent into one of this user's own account ids.

    The only thing standing between a transaction and somebody else's wallet.
    """
    if value is None or value == "":
        return None
    try:
        account_id = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"'{value}' is not an account")
    if get_account(db, user, account_id) is None:
        raise ValueError("No such account")
    return account_id


def resolve_category(db: Session, user: models.BatAccount, value) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        category_id = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"'{value}' is not a category")
    if get_category(db, user, category_id) is None:
        raise ValueError("No such category")
    return category_id


# --- the invariant ---------------------------------------------------------

def resolve_posting(db: Session, user: models.BatAccount, kind: str,
                    from_account=None, to_account=None, category=None) -> dict:
    """The single home of "what shape is a valid record of this kind".

    Returns the resolved `{from_account_id, to_account_id, category_id}`, or
    raises ValueError saying what is wrong in words a person can act on.

    Every writer goes through here — the REST router, Alfred's tools, the
    importer. Spread these checks across the three and the three will disagree,
    and a ledger that disagrees with itself is worse than no ledger at all.
    """
    if kind not in KINDS:
        raise ValueError(f"A record is income, expense or transfer — not '{kind}'")

    src = resolve_account(db, user, from_account)
    dst = resolve_account(db, user, to_account)
    cat = resolve_category(db, user, category)

    if kind == "expense":
        if src is None:
            raise ValueError("An expense has to come out of an account")
        if dst is not None:
            raise ValueError("An expense does not go into an account — that is a transfer")
        if cat is not None and get_category(db, user, cat).kind != "expense":
            raise ValueError("That category is for income, not spending")

    elif kind == "income":
        if dst is None:
            raise ValueError("Income has to land in an account")
        if src is not None:
            raise ValueError("Income does not come out of an account — that is a transfer")
        if cat is not None and get_category(db, user, cat).kind != "income":
            raise ValueError("That category is for spending, not income")

    else:  # transfer
        if src is None or dst is None:
            raise ValueError("A transfer needs both an account to leave and one to arrive in")
        if src == dst:
            raise ValueError("A transfer has to go somewhere else")
        if cat is not None:
            # Moving your own money between your own pockets is not spending.
            # Categorising it would double-count it in every report.
            raise ValueError("A transfer has no category — it is not spending")

    return {"from_account_id": src, "to_account_id": dst, "category_id": cat}


# --- writing ---------------------------------------------------------------

def _clean_name(name: Optional[str], what: str) -> str:
    name = (name or "").strip()
    if not name:
        raise ValueError(f"A{'n' if what[0] in 'aeiou' else ''} {what} needs a name")
    if len(name) > MAX_NAME:
        raise ValueError(f"A {what} name is at most {MAX_NAME} characters")
    return name


def create_account(db: Session, user: models.BatAccount, name: str, group: str,
                   currency: str, opening_balance_minor: int = 0,
                   settlement_day: Optional[int] = None) -> models.FinanceAccount:
    name = _clean_name(name, "account")
    if group not in GROUPS:
        raise ValueError(f"'{group}' is not an account group")
    currency = (currency or "").strip().upper()
    if len(currency) != 3:
        raise ValueError("A currency is a three-letter code, like UZS or USD")
    if settlement_day is not None and not (1 <= int(settlement_day) <= 28):
        raise ValueError("A settlement day is between 1 and 28")

    account = models.FinanceAccount(
        name=name, group=group, currency=currency,
        opening_balance_minor=int(opening_balance_minor or 0),
        settlement_day=int(settlement_day) if settlement_day is not None else None,
        owner_id=user.id,
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


def update_account(db: Session, user: models.BatAccount, account_id: int, *,
                   name=None, group=None, currency=None,
                   opening_balance_minor=None, settlement_day=...,
                   sort_order=None, archived=None) -> models.FinanceAccount:
    """Rename an account, re-file it, correct what it started with, put it away.

    A rename sweeps nothing: a transaction points at the account by id, so
    every past record already reads the new name the moment it changes. That
    is why the name is not copied onto the row.

    `settlement_day` defaults to a sentinel because None is a meaningful
    value for it — clearing the day on a card you settle by hand.

    The one field that is not freely editable is the currency, and the reason
    is that a transaction has no currency of its own: it is read from the
    account the money lands in. Changing it on an account with records would
    silently relabel every past amount — the same figures, a different
    currency — which is a lie no later correction can find. So it may only
    change while the account is still empty.
    """
    account = get_account(db, user, account_id)
    if account is None:
        raise ValueError("No such account")

    if name is not None:
        account.name = _clean_name(name, "account")

    if group is not None:
        if group not in GROUPS:
            raise ValueError(f"'{group}' is not an account group")
        account.group = group

    if currency is not None:
        currency = (currency or "").strip().upper()
        if len(currency) != 3:
            raise ValueError("A currency is a three-letter code, like UZS or USD")
        if currency != account.currency and account_usage(db, user, account_id):
            raise ValueError(
                "An account with records keeps its currency — every amount on "
                "it was recorded in that currency")
        account.currency = currency

    if opening_balance_minor is not None:
        account.opening_balance_minor = int(opening_balance_minor)

    if settlement_day is not ...:
        if settlement_day in (None, ""):
            account.settlement_day = None
        else:
            day = int(settlement_day)
            if not (1 <= day <= 28):
                raise ValueError("A settlement day is between 1 and 28")
            account.settlement_day = day

    # A settlement day on something that is not a card describes nothing, and
    # would keep producing a statement for an account that has none.
    if account.group != "card":
        account.settlement_day = None

    if sort_order is not None:
        account.sort_order = int(sort_order)
    if archived is not None:
        account.archived = bool(archived)

    db.commit()
    db.refresh(account)
    return account


def account_usage(db: Session, user: models.BatAccount, account_id: int) -> int:
    """How many records touch it, from either side."""
    return (db.query(models.FinanceTransaction)
            .filter(models.FinanceTransaction.owner_id == user.id,
                    or_(models.FinanceTransaction.from_account_id == account_id,
                        models.FinanceTransaction.to_account_id == account_id))
            .count())


def remove_account(db: Session, user: models.BatAccount, account_id: int) -> dict:
    """Delete it if nothing used it; put it away if something did.

    An account with records can never be deleted. Its rows would either vanish
    with it — taking real spending out of every total that came after — or be
    left pointing at nothing. Archiving keeps the history readable and takes
    the account out of the pickers, which is what "I don't use this any more"
    actually means. The caller is told which of the two happened, because one
    word that means two things is how people lose data.
    """
    account = get_account(db, user, account_id)
    if account is None:
        raise ValueError("No such account")

    used = account_usage(db, user, account_id)
    if used:
        update_account(db, user, account_id, archived=True)
        return {"outcome": "archived", "transactions": used, "name": account.name}

    name = account.name
    db.delete(account)
    db.commit()
    return {"outcome": "deleted", "transactions": 0, "name": name}


def last_settlement_date(day: int, today: date) -> date:
    """The most recent settlement that has already happened.

    Capped at 28 on the way in, so there is no month where the day does not
    exist and the statement silently skips February.
    """
    if today.day > day:
        return date(today.year, today.month, day)
    first = date(today.year, today.month, 1) - timedelta(days=1)
    return date(first.year, first.month, day)


def card_statement(db: Session, user: models.BatAccount, account_id: int) -> Optional[dict]:
    """What a card is billing you for, and what has piled up since.

    None unless it is a card with a settlement day — the figures mean nothing
    without one, and an invented day would produce a confident wrong number.

    `payable` is the billed figure less what has been paid off since, not the
    raw statement total: once you have paid, a screen still demanding the old
    amount is wrong in the direction that makes people pay twice. `since` is
    what has been spent after the statement closed, which is real money owed
    but not yet billed — the two must stay apart or a card looks overdue the
    day after you clear it.
    """
    account = get_account(db, user, account_id)
    if account is None:
        raise ValueError("No such account")
    if account.group != "card" or account.settlement_day is None:
        return None

    cut = last_settlement_date(int(account.settlement_day), timezones.local_today(user))
    billed = max(0, -account_balance_minor(db, user, account_id, as_of=cut))

    paid = spent = 0
    rows = (db.query(models.FinanceTransaction)
            .filter(models.FinanceTransaction.owner_id == user.id,
                    models.FinanceTransaction.occurred_on > cut,
                    or_(models.FinanceTransaction.from_account_id == account_id,
                        models.FinanceTransaction.to_account_id == account_id)).all())
    for txn in rows:
        # Money INTO the card pays the card down; money OUT of it is new
        # spending. Netting the two would let this month's groceries cancel
        # last month's bill and report both as settled.
        if txn.to_account_id == account_id:
            # Only what reached the card pays it down. A fee eaten on the way
            # never touched this balance, so counting it would report a bill
            # as cleared by money the card never saw.
            paid += int(txn.amount_minor) - int(txn.fee_minor or 0)
        if txn.from_account_id == account_id:
            spent += int(txn.amount_minor)

    return {
        "statement_on": cut,
        "payable_minor": max(0, billed - paid),
        "since_minor": spent,
    }


def create_category(db: Session, user: models.BatAccount, name: str, kind: str,
                    icon: Optional[str] = None, parent_id=None) -> models.FinanceCategory:
    name = _clean_name(name, "category")
    if kind not in ("income", "expense"):
        raise ValueError("A category is for income or for expense")

    parent = None
    if parent_id not in (None, ""):
        parent = get_category(db, user, int(parent_id))
        if parent is None:
            raise ValueError("No such category")
        if parent.kind != kind:
            raise ValueError("A subcategory sits under a parent of the same kind")
        if parent.parent_id is not None:
            # One level deep. A deeper tree is a filing problem wearing the
            # clothes of a feature, and it makes every report ambiguous.
            raise ValueError("Categories go one level deep")

    category = models.FinanceCategory(
        name=name, kind=kind, icon=(icon or None),
        parent_id=parent.id if parent else None, owner_id=user.id,
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


def create_transaction(db: Session, user: models.BatAccount, kind: str,
                       amount_minor: int, occurred_on: date,
                       from_account=None, to_account=None, category=None,
                       note: Optional[str] = None, description: Optional[str] = None,
                       rate_to_main: Optional[float] = None,
                       fee_minor: Optional[int] = None,
                       tag: Optional[str] = None) -> models.FinanceTransaction:
    """Record one movement. The only way a transaction is ever created."""
    amount_minor = int(amount_minor)
    if amount_minor <= 0:
        # Sign is carried by the kind, never by the amount. A negative expense
        # is a bug that reads as income in every total that sums the column.
        raise ValueError("An amount has to be more than nothing")

    placement = resolve_posting(db, user, kind, from_account, to_account, category)

    if fee_minor is not None:
        fee_minor = int(fee_minor)
        if fee_minor < 0:
            raise ValueError("A fee cannot be negative")
        if kind != "transfer":
            raise ValueError("Only a transfer carries a fee")
        if fee_minor >= amount_minor:
            # The fee comes out of the amount, so a fee that reaches it leaves
            # nothing at the far end — or, past it, makes the receiving account
            # pay to be paid. Neither is a transfer; that is an expense.
            raise ValueError(
                "A fee has to be less than the amount — nothing would arrive")

    # The currency comes from the account the money actually moved in — never
    # from the caller, who could otherwise label a UZS row as USD.
    anchor_id = placement["from_account_id"] or placement["to_account_id"]
    anchor = get_account(db, user, anchor_id)

    if kind == "transfer":
        other = get_account(db, user, placement["to_account_id"])
        if other.currency != anchor.currency:
            # One row carries one amount, so a transfer across currencies has
            # no honest answer here: the sum that leaves is not the sum that
            # arrives. Refusing is the only option that does not quietly
            # invent money at the far end. It needs its own rate field and a
            # second amount, which is a change to the row, not to this check.
            raise ValueError(
                f"A transfer between {anchor.currency} and {other.currency} "
                "is not something this can record yet — the amount that leaves "
                "is not the amount that arrives.")

    note = (note or "").strip() or None
    if note and len(note) > MAX_NOTE:
        raise ValueError(f"A note is at most {MAX_NOTE} characters")

    txn = models.FinanceTransaction(
        kind=kind,
        occurred_on=occurred_on,
        amount_minor=amount_minor,
        currency=anchor.currency,
        rate_to_main=float(rate_to_main) if rate_to_main is not None else 1.0,
        fee_minor=fee_minor,
        note=note,
        description=(description or "").strip() or None,
        tag=(tag or "").strip() or None,
        owner_id=user.id,
        **placement,
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return txn


_KEEP = ...   # "this field was not sent", which None does not mean


def update_transaction(db: Session, user: models.BatAccount, txn_id: int, *,
                       kind=_KEEP, amount_minor=_KEEP, occurred_on=_KEEP,
                       from_account=_KEEP, to_account=_KEEP, category=_KEEP,
                       note=_KEEP, description=_KEEP, tag=_KEEP,
                       fee_minor=_KEEP) -> models.FinanceTransaction:
    """Correct a record — any field of it, imported or typed.

    416 rows came in from an export and not one of them could be changed. The
    only edit the ledger offered was deletion, which is not an edit: it is
    throwing the record away and typing it again, and it loses the receipt
    attached to it on the way.

    Three things this has to get right, and they are why it is here and not
    four lines in the router.

    **It goes through `resolve_posting` like every other writer.** Turning an
    expense into a transfer rearranges which account fields may be set, and
    that invariant has exactly one home (rule 5). Half-applying it — moving
    the kind but leaving a stale `category_id` on a transfer — would produce
    a row no writer could have created.

    **The currency is re-derived from the account the money ends up moving
    in**, never carried over. Move a row from a som wallet to a dollar card
    and the old currency on it would relabel the amount by a factor of
    twelve thousand.

    **`import_key` is left alone.** A corrected imported row keeps its key, so
    re-importing the same file skips it instead of restoring the file's
    version. The person's correction beats the file — that is the only
    defensible order, and the opposite is a silent revert.

    Every field defaults to a sentinel, because `None` is a real value for
    the category, the note, the fee and both accounts.
    """
    txn = (db.query(models.FinanceTransaction)
           .filter(models.FinanceTransaction.id == txn_id,
                   models.FinanceTransaction.owner_id == user.id).first())
    if txn is None:
        raise ValueError("No such transaction")

    new_kind = txn.kind if kind is _KEEP else kind
    # The posting is resolved as a WHOLE, from the fields as they will be —
    # not patched field by field. Changing only the kind has to be judged
    # against the accounts the row already has.
    placement = resolve_posting(
        db, user, new_kind,
        txn.from_account_id if from_account is _KEEP else from_account,
        txn.to_account_id if to_account is _KEEP else to_account,
        txn.category_id if category is _KEEP else category)

    if amount_minor is not _KEEP:
        amount_minor = int(amount_minor)
        if amount_minor <= 0:
            raise ValueError("An amount has to be more than nothing")
        txn.amount_minor = amount_minor

    new_fee = txn.fee_minor if fee_minor is _KEEP else fee_minor
    if new_fee is not None:
        new_fee = int(new_fee)
        if new_fee < 0:
            raise ValueError("A fee cannot be negative")
    if new_kind != "transfer":
        # Not an error when the fee is simply along for the ride: an expense
        # that used to be a transfer drops the fee with the shape it belonged
        # to. Only a fee sent WITH a non-transfer is a mistake worth saying.
        if fee_minor is not _KEEP and new_fee:
            raise ValueError("Only a transfer carries a fee")
        new_fee = None
    if new_fee is not None and new_fee >= int(txn.amount_minor):
        # Judged against the pair as it will BE, not as it was: dropping the
        # amount under an untouched fee is the way this goes wrong in practice.
        raise ValueError(
            "A fee has to be less than the amount — nothing would arrive")
    txn.fee_minor = new_fee

    if occurred_on is not _KEEP:
        txn.occurred_on = occurred_on
    if note is not _KEEP:
        note = (note or "").strip() or None
        if note and len(note) > MAX_NOTE:
            raise ValueError(f"A note is at most {MAX_NOTE} characters")
        txn.note = note
    if description is not _KEEP:
        txn.description = (description or "").strip() or None
    if tag is not _KEEP:
        txn.tag = (tag or "").strip() or None

    txn.kind = new_kind
    txn.from_account_id = placement["from_account_id"]
    txn.to_account_id = placement["to_account_id"]
    txn.category_id = placement["category_id"]

    anchor = get_account(db, user, txn.from_account_id or txn.to_account_id)
    if new_kind == "transfer":
        other = get_account(db, user, txn.to_account_id)
        if other.currency != anchor.currency:
            raise ValueError(
                f"A transfer between {anchor.currency} and {other.currency} "
                "is not something this can record yet — the amount that leaves "
                "is not the amount that arrives.")
    txn.currency = anchor.currency

    db.commit()
    db.refresh(txn)
    return txn


def delete_transaction(db: Session, user: models.BatAccount, txn_id: int) -> bool:
    txn = (db.query(models.FinanceTransaction)
           .filter(models.FinanceTransaction.id == txn_id,
                   models.FinanceTransaction.owner_id == user.id).first())
    if txn is None:
        return False

    # Its receipts go too, through the attachment service rather than through
    # the database's own CASCADE. A CASCADE would drop the rows and leave the
    # files sitting in the object store for ever, unreferenced and unpayable
    # for — a leak nobody would ever notice. Imported here to keep the
    # attachment feature a leaf: finance does not otherwise know it exists.
    from services import attachment_service

    for row in attachment_service.for_transaction(db, user, txn.id):
        attachment_service.remove(db, user, row.id)

    db.delete(txn)
    db.commit()
    return True


# --- reading ---------------------------------------------------------------

def account_balance_minor(db: Session, user: models.BatAccount, account_id: int,
                          as_of: Optional[date] = None) -> int:
    """What is in this account, derived from the rows that put it there.

    Never stored. A stored balance is a second source of truth that drifts
    away from the transactions and cannot be argued with afterwards.

    `as_of` stops at the close of that day, which is what a card statement
    needs: the figure the statement was cut from, not the figure now.
    """
    account = get_account(db, user, account_id)
    if account is None:
        raise ValueError("No such account")

    total = int(account.opening_balance_minor or 0)
    q = (db.query(models.FinanceTransaction)
         .filter(models.FinanceTransaction.owner_id == user.id,
                 or_(models.FinanceTransaction.from_account_id == account_id,
                     models.FinanceTransaction.to_account_id == account_id)))
    if as_of is not None:
        q = q.filter(models.FinanceTransaction.occurred_on <= as_of)
    rows = q.all()
    for txn in rows:
        if txn.to_account_id == account_id:
            # The fee is taken out of the money in flight, so the far end
            # receives less than was sent. The amount is what left the sender's
            # hand, which is the one figure a person actually knows: you hand
            # 110 000 to the kiosk, 3 000 is taken, 107 000 lands.
            total += int(txn.amount_minor) - int(txn.fee_minor or 0)
        if txn.from_account_id == account_id:
            total -= int(txn.amount_minor)
    return total


def list_accounts(db: Session, user: models.BatAccount, include_archived: bool = False):
    q = (db.query(models.FinanceAccount)
         .filter(models.FinanceAccount.owner_id == user.id))
    if not include_archived:
        q = q.filter(models.FinanceAccount.archived.is_(False))
    return q.order_by(models.FinanceAccount.sort_order, models.FinanceAccount.id).all()


def list_categories(db: Session, user: models.BatAccount, kind: Optional[str] = None):
    q = (db.query(models.FinanceCategory)
         .filter(models.FinanceCategory.owner_id == user.id,
                 models.FinanceCategory.archived.is_(False)))
    if kind:
        q = q.filter(models.FinanceCategory.kind == kind)
    return q.order_by(models.FinanceCategory.sort_order, models.FinanceCategory.id).all()


def list_transactions(db: Session, user: models.BatAccount,
                      start: Optional[date] = None, end: Optional[date] = None,
                      limit: int = 200):
    q = (db.query(models.FinanceTransaction)
         .filter(models.FinanceTransaction.owner_id == user.id))
    if start is not None:
        q = q.filter(models.FinanceTransaction.occurred_on >= start)
    if end is not None:
        q = q.filter(models.FinanceTransaction.occurred_on <= end)
    return (q.order_by(models.FinanceTransaction.occurred_on.desc(),
                       models.FinanceTransaction.id.desc())
            .limit(limit).all())


def period_totals(db: Session, user: models.BatAccount,
                  start: date, end: date) -> dict:
    """Income, expense and the net for a window — the three figures in the header.

    Transfers are excluded from both sides deliberately. Moving your own money
    is not earning and not spending, and counting it would make a month in
    which you shuffled cash to a card look like a month of heavy spending.
    """
    income = expense = 0
    for txn in list_transactions(db, user, start, end, limit=100000):
        amount = int(round(int(txn.amount_minor) * float(txn.rate_to_main or 1.0)))
        if txn.kind == "income":
            income += amount
        elif txn.kind == "expense":
            expense += amount
    return {"income_minor": income, "expense_minor": expense,
            "net_minor": income - expense}


def _to_main(txn) -> int:
    """One row's amount in the owner's main currency, at the rate of the day."""
    return int(round(int(txn.amount_minor) * float(txn.rate_to_main or 1.0)))


# A row with no category. Not folded into a total anonymously: an unlabelled
# fifth of a month's spending is the most useful thing a report can tell you,
# and hiding it inside "other" is how a breakdown stops being believed.
UNCATEGORISED = "Uncategorised"


def category_report(db: Session, user: models.BatAccount,
                    start: date, end: date, kind: str = "expense") -> dict:
    """Where the money went, by category, with subcategories under each parent.

    One level deep, matching the category tree. A subcategory's amount is
    counted in its parent's total as well as its own — the parent line is the
    answer to "how much on food", and the children are the answer to "on what".
    Shares are of the window's own total for this kind, so they always sum to
    100% and never to a figure that argues with the header.
    """
    if kind not in ("income", "expense"):
        raise ValueError("A breakdown is of income or of expense")

    cats = {c.id: c for c in db.query(models.FinanceCategory)
            .filter(models.FinanceCategory.owner_id == user.id).all()}

    # id -> {amount, count}; None is the uncategorised bucket.
    leaves: dict = {}
    total = 0
    for txn in list_transactions(db, user, start, end, limit=100000):
        if txn.kind != kind:
            continue                      # transfers and the other side both out
        amount = _to_main(txn)
        total += amount
        bucket = leaves.setdefault(txn.category_id, {"amount": 0, "count": 0})
        bucket["amount"] += amount
        bucket["count"] += 1

    def share(amount: int) -> float:
        return round(amount * 100.0 / total, 1) if total else 0.0

    # Group the leaves under whichever category heads them.
    parents: dict = {}
    for cat_id, bucket in leaves.items():
        cat = cats.get(cat_id) if cat_id else None
        head_id = (cat.parent_id if cat and cat.parent_id else cat_id)
        head = parents.setdefault(head_id, {"amount": 0, "count": 0, "children": {}})
        head["amount"] += bucket["amount"]
        head["count"] += bucket["count"]
        if cat and cat.parent_id:
            head["children"][cat_id] = bucket
        elif cat_id is not None:
            # Spending filed on the parent itself, alongside its children.
            head["children"].setdefault(None, {"amount": 0, "count": 0})
            head["children"][None]["amount"] += bucket["amount"]
            head["children"][None]["count"] += bucket["count"]

    def line(cat_id, bucket, direct_of=None):
        cat = cats.get(cat_id) if cat_id else None
        if cat is not None:
            name, icon = cat.name, cat.shown_icon
        elif direct_of is not None:
            # The parent's own rows, shown beside its children so the numbers add up.
            name, icon = direct_of["name"], direct_of["icon"]
        else:
            name, icon = UNCATEGORISED, None
        return {"category_id": cat_id, "name": name, "icon": icon,
                "amount_minor": bucket["amount"], "count": bucket["count"],
                "share": share(bucket["amount"])}

    out = []
    for head_id, head in parents.items():
        row = line(head_id, head)
        row["children"] = sorted(
            (line(cid, b, direct_of=row) for cid, b in head["children"].items()),
            key=lambda r: -r["amount_minor"])
        # A single child that is just the parent's own rows says nothing.
        if len(row["children"]) == 1 and row["children"][0]["category_id"] is None:
            row["children"] = []
        out.append(row)

    out.sort(key=lambda r: (-r["amount_minor"], r["name"]))
    return {"kind": kind, "total_minor": total, "categories": out,
            "main_currency": main_currency(user)}


def monthly_series(db: Session, user: models.BatAccount,
                   end: date, months: int = 12) -> list:
    """Income, expense and net for each of the last `months` periods.

    The periods are the owner's own budget months — the window the header
    uses — so the strip and the header can never disagree about a month.
    """
    if months < 1:
        raise ValueError("A series covers at least one period")
    out = []
    year, month = end.year, end.month
    for _ in range(months):
        start, finish = period_window(user, year, month)
        totals = period_totals(db, user, start, finish)
        out.append({"year": year, "month": month, "start": start, "end": finish,
                    **totals})
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    out.reverse()
    return out


def update_category(db: Session, user: models.BatAccount, category_id: int, *,
                    name=None, icon=..., parent_id=..., sort_order=None,
                    archived=None) -> models.FinanceCategory:
    """Rename a category, change its emoji, move it, or put it away.

    A rename needs no sweep over the ledger: a transaction points at the
    category by id, so every past record already reads the new name. That is
    the whole reason the name is not copied onto the row.

    `icon` and `parent_id` default to a sentinel rather than None, because
    None is a meaningful value for both — clearing the emoji, and lifting a
    subcategory back up to the top level.
    """
    cat = get_category(db, user, category_id)
    if cat is None:
        raise ValueError("No such category")

    if name is not None:
        cat.name = _clean_name(name, "category")
    if icon is not ...:
        cat.icon = (str(icon).strip() or None) if icon is not None else None
    if sort_order is not None:
        cat.sort_order = int(sort_order)

    if parent_id is not ...:
        if parent_id in (None, ""):
            cat.parent_id = None
        else:
            parent = get_category(db, user, int(parent_id))
            if parent is None:
                raise ValueError("No such category")
            if parent.id == cat.id:
                raise ValueError("A category cannot sit under itself")
            if parent.kind != cat.kind:
                raise ValueError("A subcategory sits under a parent of the same kind")
            if parent.parent_id is not None:
                raise ValueError("Categories go one level deep")
            # The tree is one level, so a category with children cannot become
            # a child: it would take its own children to a second level.
            if db.query(models.FinanceCategory).filter(
                    models.FinanceCategory.parent_id == cat.id).count():
                raise ValueError("Move its subcategories out first")
            cat.parent_id = parent.id

    if archived is not None:
        cat.archived = bool(archived)
        # Putting a parent away takes its children with it, or they are left
        # on screen under a heading that is no longer there.
        if cat.parent_id is None:
            for kid in db.query(models.FinanceCategory).filter(
                    models.FinanceCategory.parent_id == cat.id).all():
                kid.archived = bool(archived)

    db.commit()
    db.refresh(cat)
    return cat


def category_usage(db: Session, user: models.BatAccount, category_id: int) -> int:
    """How many records are filed under it, its subcategories included.

    A parent's children hold records the parent does not, and putting the
    parent away takes them with it — so "is this in use" has to ask about the
    whole branch or it will offer to delete a heading with a year of
    spending underneath it.
    """
    ids = [category_id] + [c.id for c in db.query(models.FinanceCategory)
                           .filter(models.FinanceCategory.parent_id == category_id,
                                   models.FinanceCategory.owner_id == user.id).all()]
    return (db.query(models.FinanceTransaction)
            .filter(models.FinanceTransaction.owner_id == user.id,
                    models.FinanceTransaction.category_id.in_(ids)).count())


def remove_category(db: Session, user: models.BatAccount, category_id: int) -> dict:
    """Delete it if nothing used it; put it away if something did.

    "Delete" was a button that quietly meant archive. That is the right
    behaviour for a category with records — the row has to survive so every
    past record keeps reading its name, for ever, which is the owner's rule
    from 2026-12-03 and the reason the name is not copied onto each
    transaction. But it is the wrong behaviour for a typo nobody ever used,
    which then clutters the list until the end of time.

    So the two cases are separated and the caller is TOLD which happened,
    rather than being offered one word that means two things. Getting rid of
    a category that is in use is what `merge_categories` is for: move its
    records somewhere, and then it deletes for real.
    """
    cat = get_category(db, user, category_id)
    if cat is None:
        raise ValueError("No such category")

    used = category_usage(db, user, category_id)
    if used:
        update_category(db, user, category_id, archived=True)
        return {"outcome": "archived", "transactions": used, "name": cat.name}

    name = cat.name
    # Children go with it. They are unused too — the count above covered the
    # whole branch — and leaving them behind orphans them under a parent that
    # is no longer there.
    for kid in db.query(models.FinanceCategory).filter(
            models.FinanceCategory.parent_id == cat.id,
            models.FinanceCategory.owner_id == user.id).all():
        db.delete(kid)
    db.delete(cat)
    db.commit()
    return {"outcome": "deleted", "transactions": 0, "name": name}


def merge_categories(db: Session, user: models.BatAccount,
                     source_id: int, target_id: int) -> dict:
    """Move every record from one category to another, then delete the empty one.

    This is how a used category is actually got rid of, and the real data
    needs it: the imported set arrived with `Other` in both trees AND an
    `Unknown`, and nothing could tidy that. Archiving them only hides the
    mess; the records still read three different words for the same nothing.

    The records move rather than being re-labelled, because the name is never
    copied onto a row — it is read live through `category_id`. Repointing the
    id IS the rename, for every affected record at once.
    """
    if int(source_id) == int(target_id):
        raise ValueError("A category cannot be merged into itself")
    source = get_category(db, user, source_id)
    target = get_category(db, user, target_id)
    if source is None or target is None:
        raise ValueError("No such category")
    if source.kind != target.kind:
        # Spending and income are two separate trees, and folding a wage into
        # groceries would put it on the wrong side of every total.
        raise ValueError("A spending category and an income one cannot be merged")

    kids = (db.query(models.FinanceCategory)
            .filter(models.FinanceCategory.parent_id == source.id,
                    models.FinanceCategory.owner_id == user.id).all())
    if kids and target.parent_id is not None:
        # One level deep. The children would land at a second level under the
        # target's own parent, which no other path in this module allows.
        raise ValueError(
            f"'{source.name}' has subcategories, so it can only be merged "
            "into a top-level category")

    moved = (db.query(models.FinanceTransaction)
             .filter(models.FinanceTransaction.owner_id == user.id,
                     models.FinanceTransaction.category_id == source.id)
             .update({"category_id": target.id}, synchronize_session=False))
    for kid in kids:
        kid.parent_id = target.id
    # Flushed and re-read BEFORE the delete. `FinanceCategory.children` is a
    # delete-orphan cascade, and the source still holds the old collection in
    # memory — deleting it would take the children this line has just moved
    # out, which is how a merge silently ate two subcategories.
    db.flush()
    db.refresh(source)

    db.delete(source)
    db.commit()
    db.refresh(target)
    return {"moved": moved, "subcategories_moved": len(kids),
            "into": target.name, "from": source.name}


def archive_category(db: Session, user: models.BatAccount, category_id: int) -> bool:
    """What "delete" means for a category: it is put away, never removed.

    Every record filed under it keeps reading its name, for ever. Deleting the
    row would either take the records with it or blank what they say they were
    for, and a ledger that forgets what a past expense was for is not a
    ledger. The owner asked for exactly this.
    """
    cat = get_category(db, user, category_id)
    if cat is None:
        return False
    update_category(db, user, category_id, archived=True)
    return True


# --- saying a figure out loud ----------------------------------------------

def say_amount(amount_minor, currency: str) -> str:
    """The figure exactly as the app prints it, with its currency: "599 000,00 UZS".

    Alfred reads his numbers out of tool results, and the number he says has
    to be the number on the screen the person is looking at — same grouping,
    same decimal mark. `from_minor` stays the machine form ("599000.00");
    this is the one for human ears, and it mirrors the frontend's
    `formatMinor`, which the two must not drift apart from.

    The currency is part of the string rather than a neighbouring field
    because a bare integer in a tool result is exactly what got read aloud as
    a total once: 39 900 000 minor units offered as the month's spending when
    the real figure was 399 000,00. A number that cannot be separated from
    its unit cannot be quoted in the wrong one.
    """
    plain = from_minor(amount_minor, currency)
    sign, plain = ("-", plain[1:]) if plain.startswith("-") else ("", plain)
    major, _, minor = plain.partition(".")
    grouped = ""
    while len(major) > 3:
        grouped = " " + major[-3:] + grouped
        major = major[:-3]
    grouped = major + grouped
    text = f"{grouped},{minor}" if minor else grouped
    return f"{sign}{text} {currency}".strip()


def totals_by_currency(db: Session, user: models.BatAccount,
                       start: date, end: date) -> list:
    """Income, expense and net for the window, one line per currency, unconverted.

    `period_totals` sums everything through `rate_to_main`, which only means
    something once a main currency is chosen. Asked what a month cost with
    none set, the honest answer is not one mixed integer — it is a line per
    currency, each in units that exist. This is what a reader should be given
    in that case, instead of a figure carrying a note telling them not to
    quote it.
    """
    buckets: dict = {}
    for txn in list_transactions(db, user, start, end, limit=100000):
        if txn.kind not in ("income", "expense"):
            continue
        slot = buckets.setdefault(txn.currency, {"income_minor": 0, "expense_minor": 0})
        slot[f"{txn.kind}_minor"] += int(txn.amount_minor)
    out = []
    for currency in sorted(buckets):
        slot = buckets[currency]
        net = slot["income_minor"] - slot["expense_minor"]
        out.append({"currency": currency,
                    "income": say_amount(slot["income_minor"], currency),
                    "expense": say_amount(slot["expense_minor"], currency),
                    "net": say_amount(net, currency)})
    return out


def sole_currency(db: Session, user: models.BatAccount) -> Optional[str]:
    """The one currency all their accounts are in, or None if they differ.

    Someone with two UZS accounts and no main currency set has not got a
    mixed ledger — they have a currency they never had to name. Telling them
    their accounts "use different currencies" because a settings field is
    empty is simply untrue, and it was the excuse for refusing them a total.
    """
    found = {a.currency for a in list_accounts(db, user)}
    return found.pop() if len(found) == 1 else None


# --- a name, not a database id ---------------------------------------------

def _match_by_name(rows, value: str, what: str):
    """One of `rows` whose name the person plainly meant, or a refusal.

    Exact match first, then a unique prefix. Ambiguity is refused and never
    guessed: picking the wrong wallet or the wrong category is not something
    the person can see going wrong, and it is not recoverable from a chat.
    """
    wanted = value.strip().casefold()
    exact = [r for r in rows if r.name.casefold() == wanted]
    hits = exact or [r for r in rows if r.name.casefold().startswith(wanted)]
    if len(hits) == 1:
        return hits[0]
    names = ", ".join(r.name for r in rows) or "none"
    if len(hits) > 1:
        raise ValueError(
            f"'{value}' matches more than one {what} ({', '.join(h.name for h in hits)}). "
            f"Ask them which.")
    raise ValueError(f"No {what} called '{value}'. Theirs are: {names}")


def resolve_account_ref(db: Session, user: models.BatAccount, value) -> Optional[int]:
    """An account id, or the name a person actually says.

    Taking ids only pushed the ids into the conversation — "I have your
    account IDs ready: 1 for Cash and 2 for your Card" is a sentence no
    butler should ever have to say. Names are matched against this user's own
    accounts and nothing else, so the ownership guarantee `resolve_account`
    exists for is unchanged; this only widens what may be typed.
    """
    if value is None or value == "":
        return None
    try:
        return resolve_account(db, user, int(str(value).strip()))
    except (TypeError, ValueError):
        pass
    return _match_by_name(list_accounts(db, user), str(value), "account").id


def resolve_category_ref(db: Session, user: models.BatAccount, value,
                         kind: Optional[str] = None) -> Optional[int]:
    """A category id, or its name, within the right tree.

    `kind` matters: "Food" the expense and "Food" the income category are
    different rows, and a name resolved across both trees would file a wage
    under groceries.
    """
    if value is None or value == "":
        return None
    try:
        return resolve_category(db, user, int(str(value).strip()))
    except (TypeError, ValueError):
        pass
    return _match_by_name(list_categories(db, user, kind), str(value), "category").id


def category_tree(db: Session, user: models.BatAccount, kind: str) -> list:
    """Parents each carrying their own children — the only shape worth filing into.

    A flat list of every category is what a reader gets handed when the tree
    is thrown away, and a reader holding one cannot tell that Lunch belongs
    under Food, or that Clothes is a place to put clothes. Alfred, given the
    flat list, filed a coat under Food. The nesting is the information.
    """
    rows = list_categories(db, user, kind)
    children: dict = {}
    for row in rows:
        if row.parent_id is not None:
            children.setdefault(row.parent_id, []).append(row)
    return [{"id": r.id, "name": r.name, "icon": r.shown_icon,
             "children": [{"id": c.id, "name": c.name, "icon": c.shown_icon}
                          for c in children.get(r.id, [])]}
            for r in rows if r.parent_id is None]


def category_path(db: Session, user: models.BatAccount, category_id) -> Optional[str]:
    """"Shopping > Clothes" — what the record reads as, parent included.

    The confirmation Alfred gives has to name this. "Logged 200 000 for your
    clothes" hid the fact that it had gone under Food; "Food > Lunch" in the
    same sentence would have been visibly wrong the second it was said.
    """
    if category_id in (None, ""):
        return None
    cat = get_category(db, user, int(category_id))
    if cat is None:
        return None
    if cat.parent_id is None:
        return cat.name
    parent = get_category(db, user, cat.parent_id)
    return f"{parent.name} > {cat.name}" if parent else cat.name


def current_window(user: models.BatAccount, today: date) -> tuple:
    """The budget month `today` actually falls inside.

    Not `period_window(today.year, today.month)`: with a month that starts on
    the 25th, the 28th of December belongs to January's budget, and labelling
    it December would report it against a window it is not in.
    """
    year, month = today.year, today.month
    if 1 < period_start_day(user) <= today.day:
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return period_window(user, year, month)
