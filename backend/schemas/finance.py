"""Pydantic contracts for the finance API (input/output shapes only).

Amounts cross the wire as integer minor units under `*_minor` names, so there
is no point at which a float could round somebody's money. Formatting into
"UZS 9 876 543,21" is the browser's job, from the currency and its exponent.
"""

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class AccountCreate(BaseModel):
    name: str
    group: str = "cash"
    currency: str
    opening_balance_minor: int = 0
    settlement_day: Optional[int] = None


class AccountUpdate(BaseModel):
    """Every field optional: a PATCH that omits one leaves it alone.

    `settlement_day` carries its own flag because None is a real value for it
    — clearing the day on a card — and JSON cannot tell "set this to null"
    apart from "I did not mention it".
    """

    name: Optional[str] = None
    group: Optional[str] = None
    currency: Optional[str] = None
    opening_balance_minor: Optional[int] = None
    settlement_day: Optional[int] = None
    clear_settlement_day: bool = False
    sort_order: Optional[int] = None
    archived: Optional[bool] = None


class CardStatement(BaseModel):
    statement_on: date
    # What the statement billed, less anything paid off since.
    payable_minor: int
    # Spent after the statement closed: owed, but not yet billed.
    since_minor: int


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    group: str
    currency: str
    opening_balance_minor: int
    settlement_day: Optional[int]
    archived: bool
    # Derived from the transactions every time, never stored.
    balance_minor: int
    # Cards with a settlement day only; None for everything else.
    statement: Optional[CardStatement] = None
    # How many records touch it. What makes the difference between a delete
    # and an archive legible BEFORE the button is pressed.
    transaction_count: int = 0


class CategoryCreate(BaseModel):
    name: str
    kind: str
    icon: Optional[str] = None
    parent_id: Optional[int] = None


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: str
    # `icon` is what they chose, or nothing. `shown_icon` is what to draw.
    icon: Optional[str]
    shown_icon: str
    parent_id: Optional[int]


class TransactionCreate(BaseModel):
    kind: str
    amount_minor: int
    occurred_on: date
    from_account_id: Optional[int] = None
    to_account_id: Optional[int] = None
    category_id: Optional[int] = None
    note: Optional[str] = None
    description: Optional[str] = None
    tag: Optional[str] = None
    rate_to_main: Optional[float] = None
    fee_minor: Optional[int] = None


class TransactionUpdate(BaseModel):
    """A correction. Every field optional, and an explicit null is meaningful
    for most of them — clearing a category, a note, a fee, or the far side of
    a record that is ceasing to be a transfer. The router therefore sends on
    only the fields actually set, and the service tells "not sent" from
    "sent as null" by a sentinel rather than by None.
    """

    kind: Optional[str] = None
    amount_minor: Optional[int] = None
    occurred_on: Optional[date] = None
    from_account_id: Optional[int] = None
    to_account_id: Optional[int] = None
    category_id: Optional[int] = None
    note: Optional[str] = None
    description: Optional[str] = None
    tag: Optional[str] = None
    fee_minor: Optional[int] = None


class CategoryMerge(BaseModel):
    """Which category this one's records should be moved into."""

    into_id: int


class CategoryRemoved(BaseModel):
    """What actually happened, in a word the interface can show.

    "Delete" used to be one button that quietly meant archive. A category
    with records is put away so every record keeps reading its name; an
    unused one is genuinely deleted. The caller is told which, rather than
    being left to guess what the word meant this time.
    """

    outcome: str          # archived | deleted
    transactions: int
    name: str


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    occurred_on: date
    amount_minor: int
    currency: str
    rate_to_main: float
    fee_minor: Optional[int]
    from_account_id: Optional[int]
    to_account_id: Optional[int]
    category_id: Optional[int]
    note: Optional[str]
    description: Optional[str]
    tag: Optional[str] = None
    created_at: datetime
    # Resolved names, so the list does not need a second round trip to render.
    from_account_name: Optional[str] = None
    to_account_name: Optional[str] = None
    category_name: Optional[str] = None
    category_icon: Optional[str] = None
    parent_category_name: Optional[str] = None
    # How many receipts hang off this row. A count, not the attachments
    # themselves: the list only needs to know whether to show the paperclip,
    # and sending every attachment for a month of rows to decide that would
    # be a lot of payload for one icon.
    attachment_count: int = 0


class PeriodTotals(BaseModel):
    income_minor: int
    expense_minor: int
    net_minor: int


class LedgerResponse(BaseModel):
    """Everything the transactions screen needs for one window, in one call."""

    start: date
    end: date
    main_currency: Optional[str]
    totals: PeriodTotals
    transactions: List[TransactionResponse]


class FinanceSettings(BaseModel):
    finance_enabled: bool
    main_currency: Optional[str]
    period_start_day: int
    alfred_sees_rows: bool


class FinanceSettingsUpdate(BaseModel):
    finance_enabled: Optional[bool] = None
    main_currency: Optional[str] = None
    period_start_day: Optional[int] = None
    alfred_sees_rows: Optional[bool] = None


class GoalMoney(BaseModel):
    """Every amount both ways: the string to read, the integer to compute on."""
    said: str
    minor: int


class GoalAccountRef(BaseModel):
    id: int
    name: str


class GoalPace(BaseModel):
    """How fast it is actually going, when that can be said honestly.

    `basis` is "history" when there are enough complete months to read,
    "thin" when there are not, and "other_currency" when the goal is not in
    their main one — a som surplus becoming dollars depends on a rate the
    ledger does not know.
    """
    basis: str
    periods: Optional[int] = None
    needs_periods: Optional[int] = None
    main_currency: Optional[str] = None
    monthly_surplus: Optional[GoalMoney] = None
    months_to_target: Optional[int] = None
    projected_date: Optional[str] = None
    reason: Optional[str] = None


class GoalVerdict(BaseModel):
    """What a chosen date demands, and how often they have managed it.

    `cleared_in` out of `out_of` is the half worth having: a figure nobody
    has ever reached is a different answer from one they clear most months,
    and the required amount alone cannot tell them which they are looking at.
    """
    months_left: int
    required_monthly: GoalMoney
    overdue: bool
    cleared_in: Optional[int] = None
    out_of: Optional[int] = None


class GoalResponse(BaseModel):
    id: int
    name: str
    currency: str
    target: GoalMoney
    saved: GoalMoney
    remaining: GoalMoney
    progress: float
    reached: bool
    target_date: Optional[str] = None
    accounts: List[GoalAccountRef] = []
    archived: bool = False
    pace: Optional[GoalPace] = None
    verdict: Optional[GoalVerdict] = None


class GoalCreate(BaseModel):
    name: str
    target_minor: int
    currency: str
    target_date: Optional[date] = None
    account_ids: List[int] = []


class GoalUpdate(BaseModel):
    """Every field optional. The currency is absent on purpose — it is fixed
    when the goal is made, because changing it would leave the attached
    accounts measuring a target in units they are not in."""
    name: Optional[str] = None
    target_minor: Optional[int] = None
    target_date: Optional[date] = None
    clear_target_date: bool = False
    account_ids: Optional[List[int]] = None
    archived: Optional[bool] = None


class CategoryShare(BaseModel):
    """One line of a breakdown. `share` is a percentage of the window's total."""

    category_id: Optional[int] = None
    name: str
    icon: Optional[str] = None
    amount_minor: int
    count: int
    share: float


class CategoryLine(CategoryShare):
    children: List[CategoryShare] = []


class CategoryReport(BaseModel):
    kind: str
    total_minor: int
    main_currency: Optional[str] = None
    categories: List[CategoryLine] = []


class MonthPoint(BaseModel):
    year: int
    month: int
    start: date
    end: date
    income_minor: int
    expense_minor: int
    net_minor: int


class FinanceReport(BaseModel):
    start: date
    end: date
    main_currency: Optional[str] = None
    expense: CategoryReport
    income: CategoryReport
    months: List[MonthPoint] = []


class CategoryUpdate(BaseModel):
    """Every field optional. `icon` and `parent_id` accept an explicit null —
    clearing the emoji, and lifting a subcategory back to the top level — so
    the router tells "not sent" from "sent as null" by the fields actually set.
    """

    name: Optional[str] = None
    icon: Optional[str] = None
    parent_id: Optional[int] = None
    sort_order: Optional[int] = None
    archived: Optional[bool] = None
