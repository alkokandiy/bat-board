"""Finance REST endpoints. Thin handlers only — the ledger lives in services.

Every write goes through `finance_service`, which is also what Alfred's tools
will call. The web API and Alfred must never be two implementations of the same
rule, because the day they disagree is the day a balance stops being arguable.
"""

from datetime import date
from typing import List, Optional

import csv
import io as _io

from fastapi import (APIRouter, Depends, File, HTTPException, Query, Request,
                     UploadFile, status)
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

import models
from dependencies import get_current_active_user, get_db, limiter
from schemas.finance import (AccountCreate, AccountResponse, AccountUpdate, CategoryCreate,
                             CategoryMerge, CategoryRemoved, CategoryReport,
                             CategoryResponse, CategoryUpdate,
                             FinanceReport, GoalCreate, GoalResponse, GoalUpdate,
                             FinanceSettings, FinanceSettingsUpdate,
                             LedgerResponse, PeriodTotals, TransactionCreate,
                             TransactionResponse, TransactionUpdate)
from services import (attachment_service, finance_defaults, finance_import,
                      finance_service, goal_service)
from services.timezones import local_today

router = APIRouter(prefix="/api/finance", tags=["finance"])


def _account_response(db: Session, user: models.BatAccount,
                      account: models.FinanceAccount) -> AccountResponse:
    return AccountResponse(
        id=account.id, name=account.name, group=account.group,
        currency=account.currency,
        opening_balance_minor=account.opening_balance_minor,
        settlement_day=account.settlement_day, archived=account.archived,
        balance_minor=finance_service.account_balance_minor(db, user, account.id),
        statement=finance_service.card_statement(db, user, account.id),
        transaction_count=finance_service.account_usage(db, user, account.id),
    )


def _txn_response(db: Session, user: models.BatAccount,
                  txn: models.FinanceTransaction,
                  attachment_count: int = 0) -> TransactionResponse:
    src = finance_service.get_account(db, user, txn.from_account_id) if txn.from_account_id else None
    dst = finance_service.get_account(db, user, txn.to_account_id) if txn.to_account_id else None
    cat = finance_service.get_category(db, user, txn.category_id) if txn.category_id else None
    parent = finance_service.get_category(db, user, cat.parent_id) if cat and cat.parent_id else None
    return TransactionResponse(
        id=txn.id, kind=txn.kind, occurred_on=txn.occurred_on,
        amount_minor=txn.amount_minor, currency=txn.currency,
        rate_to_main=txn.rate_to_main, fee_minor=txn.fee_minor,
        from_account_id=txn.from_account_id, to_account_id=txn.to_account_id,
        category_id=txn.category_id, note=txn.note, description=txn.description,
        tag=txn.tag, created_at=txn.created_at,
        from_account_name=src.name if src else None,
        to_account_name=dst.name if dst else None,
        category_name=cat.name if cat else None,
        category_icon=(cat.icon if cat else None) or (parent.icon if parent else None),
        parent_category_name=parent.name if parent else None,
        attachment_count=attachment_count,
    )


# --- settings --------------------------------------------------------------

@router.get("/settings", response_model=FinanceSettings)
def get_settings(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    return FinanceSettings(
        finance_enabled=finance_service.is_enabled(db, current_user),
        main_currency=finance_service.main_currency(current_user),
        period_start_day=finance_service.period_start_day(current_user),
        alfred_sees_rows=finance_service.alfred_sees_rows(current_user),
    )


@router.put("/settings", response_model=FinanceSettings)
@limiter.limit("30/minute")
def update_settings(
    request: Request,
    payload: FinanceSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if payload.finance_enabled is not None:
        current_user.finance_enabled = bool(payload.finance_enabled)
    if payload.main_currency is not None:
        code = payload.main_currency.strip().upper()
        if len(code) != 3:
            raise HTTPException(status_code=400, detail="A currency is a three-letter code")
        current_user.main_currency = code
    if payload.period_start_day is not None:
        if not (1 <= payload.period_start_day <= 28):
            raise HTTPException(status_code=400, detail="A start day is between 1 and 28")
        current_user.period_start_day = payload.period_start_day
    if payload.alfred_sees_rows is not None:
        current_user.alfred_sees_rows = bool(payload.alfred_sees_rows)
    db.commit()
    db.refresh(current_user)
    return get_settings(db=db, current_user=current_user)


# --- goals -----------------------------------------------------------------
# Thin, like every other router here: all the arithmetic is in goal_service,
# so Alfred and the web answer from the same code and cannot disagree about
# how far along somebody is.

@router.get("/goals", response_model=List[GoalResponse])
def list_goals(
    include_archived: bool = False,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    return goal_service.all_progress(db, current_user, local_today(current_user),
                                     include_archived)


@router.post("/goals", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("30/minute")
def create_goal(
    request: Request,
    payload: GoalCreate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        goal = goal_service.create_goal(
            db, current_user, payload.name, payload.target_minor,
            payload.currency, payload.target_date, payload.account_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return goal_service.progress(db, current_user, goal, local_today(current_user))


@router.patch("/goals/{goal_id}", response_model=GoalResponse)
@limiter.limit("60/minute")
def update_goal(
    request: Request,
    goal_id: int,
    payload: GoalUpdate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    fields = payload.model_dump(exclude_unset=True)
    kwargs = {k: v for k, v in fields.items()
              if k not in ("target_date", "clear_target_date")}
    # The flag is what keeps "leave the date alone" apart from "take it off",
    # which JSON cannot express with null alone.
    if payload.clear_target_date:
        kwargs["target_date"] = None
    elif "target_date" in fields:
        kwargs["target_date"] = payload.target_date
    try:
        goal = goal_service.update_goal(db, current_user, goal_id, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return goal_service.progress(db, current_user, goal, local_today(current_user))


@router.delete("/goals/{goal_id}")
@limiter.limit("30/minute")
def delete_goal(
    request: Request,
    goal_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if not goal_service.delete_goal(db, current_user, goal_id):
        raise HTTPException(status_code=404, detail="No such goal")
    # Said plainly in the response, because "deleted" next to a pile of money
    # is a sentence worth being unambiguous about.
    return {"deleted": True, "money_moved": False}


# --- accounts --------------------------------------------------------------

@router.get("/accounts", response_model=List[AccountResponse])
def list_accounts(
    include_archived: bool = False,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    return [_account_response(db, current_user, a)
            for a in finance_service.list_accounts(db, current_user, include_archived)]


@router.post("/accounts", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("30/minute")
def create_account(
    request: Request,
    payload: AccountCreate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        account = finance_service.create_account(
            db, current_user, payload.name, payload.group, payload.currency,
            payload.opening_balance_minor, payload.settlement_day)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _account_response(db, current_user, account)


@router.patch("/accounts/{account_id}", response_model=AccountResponse)
@limiter.limit("60/minute")
def update_account(
    request: Request,
    account_id: int,
    payload: AccountUpdate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    fields = payload.model_dump(exclude_unset=True)
    kwargs = {k: v for k, v in fields.items()
              if k not in ("settlement_day", "clear_settlement_day")}
    # The sentinel is what keeps "leave the day alone" apart from "clear it".
    if payload.clear_settlement_day:
        kwargs["settlement_day"] = None
    elif "settlement_day" in fields:
        kwargs["settlement_day"] = payload.settlement_day
    try:
        account = finance_service.update_account(db, current_user, account_id, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _account_response(db, current_user, account)


@router.delete("/accounts/{account_id}")
@limiter.limit("30/minute")
def remove_account(
    request: Request,
    account_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        return finance_service.remove_account(db, current_user, account_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# --- categories ------------------------------------------------------------

@router.get("/categories", response_model=List[CategoryResponse])
def list_categories(
    kind: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    return finance_service.list_categories(db, current_user, kind)


@router.post("/categories", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("60/minute")
def create_category(
    request: Request,
    payload: CategoryCreate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        return finance_service.create_category(
            db, current_user, payload.name, payload.kind, payload.icon, payload.parent_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.patch("/categories/{category_id}", response_model=CategoryResponse)
@limiter.limit("120/minute")
def update_category(
    request: Request,
    category_id: int,
    payload: CategoryUpdate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Rename it, re-emoji it, move it, or put it away.

    A rename reaches every past record for free: a transaction points at the
    category by id, so nothing has to be swept.
    """
    sent = payload.model_dump(exclude_unset=True)
    try:
        return finance_service.update_category(
            db, current_user, category_id,
            name=sent.get("name"),
            icon=sent["icon"] if "icon" in sent else ...,
            parent_id=sent["parent_id"] if "parent_id" in sent else ...,
            sort_order=sent.get("sort_order"),
            archived=sent.get("archived"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/categories/{category_id}", response_model=CategoryRemoved)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Deletes it if nothing used it; puts it away if something did.

    It returns WHICH, because one button that quietly means two things is
    how somebody ends up believing a category with a year of spending under
    it has been removed.
    """
    try:
        return finance_service.remove_category(db, current_user, category_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/categories/{category_id}/merge", response_model=CategoryResponse)
@limiter.limit("30/minute")
def merge_category(
    request: Request,
    category_id: int,
    payload: CategoryMerge,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Move every record into another category, then delete the empty one.

    The real data needs this: the import arrived with `Other` in both trees
    and an `Unknown` besides, and archiving them only hides the mess.
    """
    try:
        finance_service.merge_categories(db, current_user, category_id,
                                         payload.into_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return finance_service.get_category(db, current_user, payload.into_id)


@router.post("/categories/defaults", response_model=List[CategoryResponse])
@limiter.limit("6/minute")
def plant_default_categories(
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Add whatever of the starter set is missing. Never duplicates."""
    finance_defaults.plant(db, current_user, finance_service)
    return finance_service.list_categories(db, current_user)


# --- transactions ----------------------------------------------------------

@router.get("/ledger", response_model=LedgerResponse)
def ledger(
    start: date = Query(...),
    end: date = Query(...),
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """One window's transactions and its three header figures, in one call."""
    if end < start:
        raise HTTPException(status_code=400, detail="The window ends before it starts")
    rows = finance_service.list_transactions(db, current_user, start, end, limit=2000)
    # One query for the whole month's receipts. Asking per row would be
    # hundreds of queries to draw one screen.
    receipts = attachment_service.for_transactions(
        db, current_user, [t.id for t in rows])
    return LedgerResponse(
        start=start, end=end,
        main_currency=finance_service.main_currency(current_user),
        totals=PeriodTotals(**finance_service.period_totals(db, current_user, start, end)),
        transactions=[_txn_response(db, current_user, t, len(receipts.get(t.id, [])))
                      for t in rows],
    )


@router.get("/report", response_model=FinanceReport)
def report(
    start: date = Query(...),
    end: date = Query(...),
    months: int = Query(12, ge=1, le=36),
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Where the money went: both breakdowns and the trend, in one call.

    Both kinds come back together because the view toggles between them and a
    second round trip to answer "and the income?" is a spinner for nothing.
    """
    if end < start:
        raise HTTPException(status_code=400, detail="The window ends before it starts")
    return FinanceReport(
        start=start, end=end,
        main_currency=finance_service.main_currency(current_user),
        expense=CategoryReport(**finance_service.category_report(
            db, current_user, start, end, "expense")),
        income=CategoryReport(**finance_service.category_report(
            db, current_user, start, end, "income")),
        months=finance_service.monthly_series(db, current_user, end, months),
    )


@router.post("/transactions", response_model=TransactionResponse,
             status_code=status.HTTP_201_CREATED)
@limiter.limit("120/minute")
def create_transaction(
    request: Request,
    payload: TransactionCreate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        txn = finance_service.create_transaction(
            db, current_user, payload.kind, payload.amount_minor, payload.occurred_on,
            payload.from_account_id, payload.to_account_id, payload.category_id,
            payload.note, payload.description, payload.rate_to_main,
            payload.fee_minor, payload.tag)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _txn_response(db, current_user, txn)


@router.patch("/transactions/{txn_id}", response_model=TransactionResponse)
@limiter.limit("120/minute")
def update_transaction(
    request: Request,
    txn_id: int,
    payload: TransactionUpdate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Correct any field of a record — imported or typed, no second class.

    Only the fields actually sent are passed on. An explicit null is a real
    instruction here (clear the category, drop the note), which is why this
    cannot read the payload with `.get()` and defaults.
    """
    sent = payload.model_dump(exclude_unset=True)
    pick = lambda key: sent[key] if key in sent else ...
    try:
        txn = finance_service.update_transaction(
            db, current_user, txn_id,
            kind=pick("kind"), amount_minor=pick("amount_minor"),
            occurred_on=pick("occurred_on"),
            from_account=pick("from_account_id"), to_account=pick("to_account_id"),
            category=pick("category_id"), note=pick("note"),
            description=pick("description"), tag=pick("tag"),
            fee_minor=pick("fee_minor"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _txn_response(db, current_user, txn)


@router.delete("/transactions/{txn_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute")
def delete_transaction(
    request: Request,
    txn_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if not finance_service.delete_transaction(db, current_user, txn_id):
        raise HTTPException(status_code=404, detail="No such transaction")
    return None


# --- import and export -----------------------------------------------------

# A ledger is somebody's own record. Getting it out again is a feature, not a
# courtesy, and getting it in must never be a one-way door — hence the dry run.
MAX_UPLOAD_BYTES = 8 * 1024 * 1024


async def _read_upload(file: UploadFile) -> bytes:
    blob = await file.read()
    if not blob:
        raise HTTPException(status_code=400, detail="That file is empty")
    if len(blob) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="That file is too large")
    return blob


@router.post("/import/preview")
@limiter.limit("10/minute")
async def preview_import(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """What this file would do. Writes nothing."""
    blob = await _read_upload(file)
    try:
        return finance_import.plan(db, current_user, blob)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/import")
@limiter.limit("5/minute")
async def run_import(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Import for real. Running it twice with the same file adds nothing."""
    blob = await _read_upload(file)
    try:
        return finance_import.run(db, current_user, blob)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/export.csv")
def export_csv(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """The whole ledger, in a format anything can read.

    Amounts are written in major units with the currency beside them, because
    this file is for people and other programs, not for re-entry into the
    minor-unit arithmetic the ledger uses internally.
    """
    from decimal import Decimal

    accounts = {a.id: a.name for a in finance_service.list_accounts(db, current_user, True)}
    categories = {c.id: c for c in finance_service.list_categories(db, current_user)}

    buffer = _io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Date", "Kind", "Amount", "Currency", "From", "To",
                     "Category", "Subcategory", "Note", "Description"])
    for txn in finance_service.list_transactions(db, current_user, limit=100000):
        category = categories.get(txn.category_id)
        parent = categories.get(category.parent_id) if category and category.parent_id else None
        amount = Decimal(txn.amount_minor).scaleb(-finance_service.exponent(txn.currency))
        writer.writerow([
            txn.occurred_on.isoformat(), txn.kind, f"{amount:f}", txn.currency,
            accounts.get(txn.from_account_id, ""), accounts.get(txn.to_account_id, ""),
            (parent or category).name if category else "",
            category.name if parent else "",
            txn.note or "", txn.description or "",
        ])

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="bat-board-ledger.csv"'})
