"""Turning a photograph of a receipt into a row the person approved.

This is the riskiest thing Alfred does, and the whole design follows from
one fact: **the figure was guessed from a picture.** Every other tool acts
on something the person typed or something already in the database. This
one acts on an inference, and a wrong row in a ledger is worse than no row
— every total after it is wrong and nobody knows why.

So three rules, and nothing here may be relaxed without breaking them:

1. **It proposes, it never posts.** The row is staged behind the same
   confirmation gate that guards deletions, for a different reason. The
   gate exists for deletes because they cannot be undone; it exists here
   because only the person can say the number is right.
2. **It refuses rather than guesses.** If the amount could not be read, no
   proposal is made at all — a question goes back instead. A confidently
   wrong total is the one outcome worse than failing to read the receipt.
3. **It goes through `resolve_posting` like everything else.** Rule 5. An
   inferred row obeys the same invariant as a typed one, and it is checked
   BEFORE the person is asked, so a YES can never meet an impossible row.

The photograph is stored the moment it is read, unattached, and bound to
the transaction when the proposal is accepted. Storing it afterwards would
mean re-fetching bytes that only existed in one message.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import structlog
from sqlalchemy.orm import Session

import models
from services import attachment_service, finance_service
from services.timezones import local_today

logger = structlog.get_logger()

RECEIPT_ACTION = "receipt_row"

# How long a proposal stands. Long enough to put the phone down and look at
# the actual receipt; short enough that a YES tomorrow morning cannot land
# on something half-remembered from last night.
PROPOSAL_TTL = timedelta(minutes=30)

# The fields a reading can admit defeat on. `amount` is deliberately in the
# list and deliberately fatal: naming it is how the model says "I could not
# read the total", which must produce a question, never a number.
READABLE_FIELDS = ("amount", "date", "merchant", "category", "account")

# Said once, in the place where the receipt is actually handed over. A
# cheque can carry a card number, a name, an address and a signature, and
# reading one means sending the picture to an LLM provider which — under
# the person's own key — may be a third party they have never considered in
# connection with their shopping. Buried in a settings page it would not be
# a disclosure at all; repeated on every receipt it would be read by nobody
# past the third one.
FIRST_RECEIPT_NOTICE = (
    "Before I read this, sir — a receipt goes to your AI provider as a "
    "picture, and a receipt can carry a card number, a name or a signature. "
    "I keep it beside the record afterwards. I shan't mention it again.")


class ReceiptError(ValueError):
    """The reading cannot become a proposal, with the reason for the person."""


def _unreadable(values) -> List[str]:
    if not values:
        return []
    if isinstance(values, str):
        values = [values]
    return [str(v).strip().lower() for v in values if str(v).strip()]


def stage_image(db: Session, user: models.BatAccount, *, data: bytes,
                content_type: str) -> Optional[int]:
    """Keep the photograph now, bind it to a row later.

    Returns the attachment id, or None when there is no object store — a
    missing store must not stop the reading. The receipt is the evidence,
    but the row is the point, and refusing to log a spend because a bucket
    is unconfigured would be the tail wagging the dog.
    """
    try:
        row = attachment_service.attach(
            db, user, data=data, content_type=content_type,
            original_name=None, transaction_id=None,
            caption="Read by Alfred")
        return row.id
    except Exception as exc:  # noqa: BLE001 — never fatal to the reading
        logger.warning("receipt_image_not_stored",
                       user_id=user.id, error_type=type(exc).__name__)
        return None


def _say(amount_minor: int, currency: str) -> str:
    return finance_service.say_amount(amount_minor, currency)


def propose(db: Session, user: models.BatAccount, *,
            kind: str,
            amount_minor: Optional[int],
            occurred_on: Optional[str] = None,
            from_account: Any = None,
            to_account: Any = None,
            category: Any = None,
            note: Optional[str] = None,
            could_not_read: Optional[List[str]] = None,
            attachment_id: Optional[int] = None) -> Dict[str, Any]:
    """Stage a row read off a photograph. Writes nothing to the ledger."""
    missing = _unreadable(could_not_read)

    # The one unreadable field that ends the attempt. Everything else can be
    # asked about around a known total; without the total there is nothing
    # to ask about.
    if "amount" in missing or amount_minor is None:
        raise ReceiptError(
            "The total could not be read, so there is nothing to propose. "
            "Ask them for the amount instead of guessing one.")
    if amount_minor <= 0:
        raise ReceiptError("An amount has to be more than nothing")

    if kind not in ("expense", "income"):
        # A transfer has no receipt: a receipt records a dealing with someone
        # else, and a transfer is money of yours arriving somewhere else of
        # yours. Allowing it here would invite the model to turn an
        # unreadable payee into a movement between the person's own accounts.
        raise ReceiptError("A receipt is an expense or an income, not a transfer")

    # Their own today, never a naive one: a receipt photographed at eleven at
    # night east of UTC belongs to the day they are living in.
    day = (date.fromisoformat(occurred_on) if occurred_on
           else local_today(user))

    from_id = finance_service.resolve_account_ref(db, user, from_account)
    to_id = finance_service.resolve_account_ref(db, user, to_account)

    # One wallet is not a choice — the same rule the typed path uses.
    accounts = finance_service.list_accounts(db, user)
    if len(accounts) == 1:
        if kind == "expense" and from_id is None:
            from_id = accounts[0].id
        elif kind == "income" and to_id is None:
            to_id = accounts[0].id

    category_id = finance_service.resolve_category_ref(db, user, category, kind)

    # Checked BEFORE the person is asked. A proposal the ledger would refuse
    # is worse than no proposal: they say yes to something that then fails,
    # and the failure arrives detached from the decision that caused it.
    placement = finance_service.resolve_posting(
        db, user, kind, from_id, to_id, category_id)

    anchor_id = (placement.get("to_account_id") if kind == "income"
                 else placement.get("from_account_id"))
    anchor = finance_service.get_account(db, user, anchor_id) if anchor_id else None
    if anchor is None:
        raise ReceiptError(
            "There is no account to put this against. Ask them which one.")

    args = {
        "kind": kind,
        "amount_minor": int(amount_minor),
        "occurred_on": day.isoformat(),
        "note": (note or "").strip() or None,
        "attachment_id": attachment_id,
        **placement,
    }

    message = _confirmation_message(
        db, user, args, currency=anchor.currency, anchor=anchor,
        unreadable=[f for f in missing if f != "amount"])

    # Before the proposal, not after it: by the time they are deciding about
    # the figure, the picture has already gone.
    notice = None
    if user.receipt_notice_at is None:
        notice = FIRST_RECEIPT_NOTICE
        message = f"{notice}\n\n{message}"
        user.receipt_notice_at = datetime.now(timezone.utc).replace(tzinfo=None)

    db.query(models.BatPendingAlfredAction).filter(
        models.BatPendingAlfredAction.owner_id == user.id).delete()
    db.add(models.BatPendingAlfredAction(
        owner_id=user.id,
        action_type=RECEIPT_ACTION,
        action_args=json.dumps(args),
        confirmation_message=message,
        expires_at=(datetime.now(timezone.utc) + PROPOSAL_TTL).replace(tzinfo=None),
    ))
    db.commit()

    return {"status": "proposed", "confirmation": message,
            "said": _say(args["amount_minor"], anchor.currency),
            "notice": notice,
            "uncertain": [f for f in missing if f != "amount"]}


def _confirmation_message(db: Session, user: models.BatAccount, args: dict, *,
                          currency: str, anchor: models.FinanceAccount,
                          unreadable: List[str]) -> str:
    """Exactly what YES will write, in the words the app would print."""
    said = _say(args["amount_minor"], currency)
    where = ("out of" if args["kind"] == "expense" else "into")
    path = finance_service.category_path(db, user, args.get("category_id"))
    parts = [f"{said} {where} {anchor.name}"]
    if path:
        parts.append(f"as {path}")
    if args.get("note"):
        parts.append(f"for {args['note']}")
    line = ", ".join(parts)

    message = f"Shall I put down {line}, dated {args['occurred_on']}?"
    if unreadable:
        # Named, not smoothed over. A person who knows the date was a guess
        # checks the date; one who is not told assumes it was read.
        message += ("\nI could not read the "
                    + _list_words(sorted(unreadable))
                    + " — that part is my own reckoning.")
    return message + "\nReply YES to confirm."


def _list_words(words: List[str]) -> str:
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + f" and {words[-1]}"


def confirm(db: Session, user: models.BatAccount, args: dict) -> models.FinanceTransaction:
    """Write the approved row, and bind the photograph to it."""
    txn = finance_service.create_transaction(
        db, user,
        str(args.get("kind")),
        int(args.get("amount_minor", 0)),
        date.fromisoformat(str(args.get("occurred_on"))),
        from_account=args.get("from_account_id"),
        to_account=args.get("to_account_id"),
        category=args.get("category_id"),
        note=args.get("note"),
    )

    attachment_id = args.get("attachment_id")
    if attachment_id:
        # Bound through the owner check, not by id alone: a stale pending
        # row naming somebody else's attachment must not staple their
        # photograph to this person's ledger.
        row = attachment_service.get(db, user, int(attachment_id))
        if row is not None and row.transaction_id is None:
            row.transaction_id = txn.id
            db.commit()
    return txn
