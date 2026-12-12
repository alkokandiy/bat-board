"""Reading a Money Manager export into the ledger.

The file is the Excel export from Money Manager's Summary tab. It is read with
the standard library — an .xlsx is a zip of XML — so this adds no dependency
for a feature most users will run once.

Three things about that format are not guesses; they were established by
reading a real export and checking the totals it produces against the figures
Money Manager itself displayed, month by month:

1. **Blank cells are absent from the XML.** A row with no subcategory simply
   has no cell for that column, so reading cells in order shifts every later
   value one place left. Everything here is indexed by column reference.

2. **A transfer is exported as TWO rows** — a `Transfer-Out` from one account
   and a `Transfer-In` to the other, same instant, same amount, each naming
   the other account in the Category column. Imported naively that is two
   transactions and a ledger with money invented in it. They are paired here
   into one, which is what the ledger means by a transfer.

3. **The last column repeats the header "Accounts" but holds the amount.**
   Treating a header name as a promise about its contents would put an amount
   where an account goes. The counterpart account comes from the Category
   column, which is where the format actually puts it.
"""

import hashlib
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

import models
from services import finance_service

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

# Column positions are read from the header row rather than assumed, because
# a future version of the app could add a column; the names are what is fixed.
_PERIOD = "Period"
_ACCOUNT = "Accounts"
_CATEGORY = "Category"
_SUBCATEGORY = "Subcategory"
_NOTE = "Note"
# Carried through rather than dropped: it was the one field of the old
# record this importer still lost, which made a re-import lossy.
_TAG = "Tag"
_KIND = "Income/Expense"
_AMOUNT = "Amount"
_CURRENCY = "Currency"

_KINDS = {"Exp.": "expense", "Income": "income",
          "Transfer-Out": "transfer_out", "Transfer-In": "transfer_in"}

MAX_ROWS = 20000


class ImportError_(ValueError):
    """A file that cannot be read at all, as opposed to rows that cannot."""


def _tag(name: str) -> str:
    return "{%s}%s" % (_MAIN, name)


def _column_number(ref: str) -> int:
    """'AB12' -> 28. Spreadsheet columns are base-26 with no zero."""
    letters = re.match(r"([A-Z]+)", ref or "")
    if not letters:
        raise ImportError_("That spreadsheet has a cell with no position.")
    n = 0
    for ch in letters.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n


def _excel_datetime(value: str) -> datetime:
    """Excel's serial day number to a datetime.

    The epoch is 1899-12-30, not 1900-01-01: Excel believes 1900 was a leap
    year, and the two errors cancel for every date anyone will import.
    """
    return datetime(1899, 12, 30) + timedelta(days=float(value))


def read_rows(blob: bytes) -> list:
    """Every data row as {header name: value}. Blank cells are simply absent."""
    try:
        with zipfile.ZipFile(__import__("io").BytesIO(blob)) as z:
            names = set(z.namelist())
            shared = []
            if "xl/sharedStrings.xml" in names:
                root = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in root.findall(_tag("si")):
                    shared.append("".join(t.text or "" for t in si.iter(_tag("t"))))

            sheet = next((n for n in sorted(names)
                          if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), None)
            if sheet is None:
                raise ImportError_("That file has no sheets in it.")
            root = ET.fromstring(z.read(sheet))
    except zipfile.BadZipFile:
        raise ImportError_("That is not an Excel file.")
    except ET.ParseError:
        raise ImportError_("That spreadsheet is damaged and cannot be read.")

    raw = []
    for row in root.iter(_tag("row")):
        cells = {}
        for c in row.iter(_tag("c")):
            v = c.find(_tag("v"))
            value = v.text if v is not None else None
            if c.get("t") == "s" and value is not None:
                try:
                    value = shared[int(value)]
                except (ValueError, IndexError):
                    value = None
            cells[_column_number(c.get("r"))] = value
        raw.append(cells)

    if not raw:
        raise ImportError_("That spreadsheet is empty.")
    if len(raw) - 1 > MAX_ROWS:
        raise ImportError_(f"That is more than {MAX_ROWS:,} rows.")

    header = {num: (text or "").strip() for num, text in raw[0].items()}
    if _KIND not in header.values() or _PERIOD not in header.values():
        raise ImportError_(
            "That does not look like a Money Manager export — it has no "
            "'Period' and 'Income/Expense' columns.")

    # The export repeats the name "Accounts" on the last column, where it
    # actually holds the amount. First occurrence wins, so the real account
    # column is the one used and the impostor is ignored.
    position = {}
    for num in sorted(header):
        position.setdefault(header[num], num)

    rows = []
    for cells in raw[1:]:
        rows.append({name: cells.get(num) for name, num in position.items()})
    return rows


def split_icon(label: str) -> tuple:
    """'💎ERAM' -> ('💎', 'ERAM'). 'Other' -> (None, 'Other').

    Money Manager puts the emoji inside the category name; this app keeps it
    in its own field. Everything before the first ASCII letter or digit is the
    icon, which keeps multi-codepoint emoji (skin tones, joiners) whole rather
    than slicing them by character count and producing a broken glyph.
    """
    label = (label or "").strip()
    match = re.search(r"[A-Za-z0-9]", label)
    if not match:
        return None, label
    # A label starting with a letter slices at 0, giving an empty icon and the
    # whole label as the name — which is the right answer, so it needs no
    # special case.
    icon = label[:match.start()].strip()
    name = label[match.start():].strip()
    return (icon or None), (name or label)


def _row_key(row: dict, when: datetime, nth: int) -> str:
    """Identity for a row that has no id of its own.

    `nth` counts how many identical rows have already been seen in this file,
    so two genuinely identical purchases in the same second both import, while
    importing the same file twice adds nothing.
    """
    parts = [when.isoformat(), str(row.get(_KIND)), str(row.get(_AMOUNT)),
             str(row.get(_ACCOUNT)), str(row.get(_CATEGORY)),
             str(row.get(_SUBCATEGORY)), str(row.get(_NOTE)), str(nth)]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]


def _amount_minor(value, currency: str) -> int:
    """Major units in the file to minor units in the ledger."""
    from decimal import Decimal, InvalidOperation
    try:
        # Decimal, not float: the file holds text, and "0.1" through a float
        # is not 0.1. The ledger's whole premise is that this never happens.
        amount = Decimal(str(value).strip().replace(",", "").replace(" ", ""))
    except (InvalidOperation, AttributeError, TypeError):
        raise ValueError("the amount could not be read")
    minor = amount.scaleb(finance_service.exponent(currency))
    if minor != minor.to_integral_value():
        minor = minor.quantize(Decimal(1))
    return int(minor)


def plan(db: Session, user: models.BatAccount, blob: bytes) -> dict:
    """What this file WOULD do, without writing anything.

    Always run before committing, and shown to the person: an importer that
    writes first and reports afterwards gives nobody the chance to say no.
    """
    rows = read_rows(blob)

    accounts = {}      # name -> rows touching it
    categories = {}    # (kind, name) -> set of subcategory names
    counts = defaultdict(int)
    problems = []
    seen = defaultdict(int)
    keys = []
    dates = []

    pending_out = {}   # (instant, amount) -> row, waiting for its Transfer-In

    for number, row in enumerate(rows, start=2):
        kind_raw = (row.get(_KIND) or "").strip()
        kind = _KINDS.get(kind_raw)
        if kind is None:
            problems.append(f"row {number}: '{kind_raw}' is not a kind of record")
            continue

        try:
            when = _excel_datetime(row.get(_PERIOD))
        except (TypeError, ValueError):
            problems.append(f"row {number}: the date could not be read")
            continue

        currency = (row.get(_CURRENCY) or "").strip().upper() or None
        if not currency:
            problems.append(f"row {number}: no currency")
            continue
        try:
            _amount_minor(row.get(_AMOUNT), currency)
        except ValueError as exc:
            problems.append(f"row {number}: {exc}")
            continue

        account = (row.get(_ACCOUNT) or "").strip()
        if not account:
            problems.append(f"row {number}: no account")
            continue
        accounts.setdefault(account, 0)
        accounts[account] += 1
        dates.append(when)

        if kind in ("transfer_out", "transfer_in"):
            other = (row.get(_CATEGORY) or "").strip()
            if other:
                accounts.setdefault(other, 0)
            # Only the OUT side becomes a transaction; the IN side is the same
            # movement seen from the other end.
            if kind == "transfer_out":
                pending_out[(when, row.get(_AMOUNT), account, other)] = row
                counts["transfer"] += 1
                k = _row_key(row, when, seen[(when, row.get(_AMOUNT), "transfer")])
                seen[(when, row.get(_AMOUNT), "transfer")] += 1
                keys.append(k)
            continue

        label = (row.get(_CATEGORY) or "").strip()
        if label:
            key = ("income" if kind == "income" else "expense", label)
            categories.setdefault(key, set())
            sub = (row.get(_SUBCATEGORY) or "").strip()
            if sub:
                categories[key].add(sub)
        counts[kind] += 1
        bucket = (when, row.get(_AMOUNT), kind)
        k = _row_key(row, when, seen[bucket])
        seen[bucket] += 1
        keys.append(k)

    # Which of these are already here, so a second run reports "nothing new"
    # rather than silently doing nothing and looking broken.
    existing = set()
    if keys:
        for chunk in range(0, len(keys), 500):
            part = keys[chunk:chunk + 500]
            existing.update(
                k for (k,) in db.query(models.FinanceTransaction.import_key)
                .filter(models.FinanceTransaction.owner_id == user.id,
                        models.FinanceTransaction.import_key.in_(part)).all())

    have_accounts = {a.name.lower() for a in finance_service.list_accounts(db, user, True)}
    have_categories = {(c.kind, c.name.lower())
                       for c in finance_service.list_categories(db, user)}

    return {
        "rows": len(rows),
        "income": counts["income"],
        "expense": counts["expense"],
        "transfers": counts["transfer"],
        "already_imported": len(existing),
        "to_import": len(keys) - len(existing),
        "first_date": min(dates).date().isoformat() if dates else None,
        "last_date": max(dates).date().isoformat() if dates else None,
        "accounts_to_create": sorted(a for a in accounts if a.lower() not in have_accounts),
        "accounts_existing": sorted(a for a in accounts if a.lower() in have_accounts),
        "categories_to_create": sorted(
            f"{kind}: {name}" for (kind, name) in categories
            if (kind, split_icon(name)[1].lower()) not in have_categories),
        "subcategories": sum(len(v) for v in categories.values()),
        "problems": problems[:50],
        "problem_count": len(problems),
    }


def run(db: Session, user: models.BatAccount, blob: bytes,
        currency: Optional[str] = None) -> dict:
    """Import for real. Idempotent: the same file twice adds nothing.

    Accounts and categories named in the file are created as needed. Every
    transaction goes through `finance_service.create_transaction`, so the
    posting invariant holds for imported rows exactly as for typed ones —
    there is no second, looser path into the ledger.
    """
    rows = read_rows(blob)
    summary = {"created": 0, "skipped_existing": 0, "failed": 0,
               "accounts_created": 0, "categories_created": 0, "problems": []}

    account_ids = {a.name.lower(): a.id
                   for a in finance_service.list_accounts(db, user, True)}
    category_ids = {}
    for c in finance_service.list_categories(db, user):
        category_ids[(c.kind, c.name.lower(), c.parent_id)] = c.id

    def account_for(name: str, currency_code: str) -> int:
        key = name.lower()
        if key not in account_ids:
            # A card is the one group worth inferring: it is the difference
            # between money held and money owed, and getting it wrong makes
            # net worth cheerfully untrue.
            group = "card" if "card" in key else "cash" if "cash" in key else "bank"
            account = finance_service.create_account(
                db, user, name=name, group=group, currency=currency_code)
            account_ids[key] = account.id
            summary["accounts_created"] += 1
        return account_ids[key]

    def category_for(kind: str, label: str, sub: Optional[str]) -> Optional[int]:
        if not label:
            return None
        icon, name = split_icon(label)
        parent_key = (kind, name.lower(), None)
        if parent_key not in category_ids:
            parent = finance_service.create_category(db, user, name=name,
                                                     kind=kind, icon=icon)
            category_ids[parent_key] = parent.id
            summary["categories_created"] += 1
        parent_id = category_ids[parent_key]
        if not sub:
            return parent_id
        child_key = (kind, sub.lower(), parent_id)
        if child_key not in category_ids:
            child = finance_service.create_category(db, user, name=sub, kind=kind,
                                                    parent_id=parent_id)
            category_ids[child_key] = child.id
            summary["categories_created"] += 1
        return category_ids[child_key]

    existing_keys = {
        k for (k,) in db.query(models.FinanceTransaction.import_key)
        .filter(models.FinanceTransaction.owner_id == user.id,
                models.FinanceTransaction.import_key.isnot(None)).all()}

    seen = defaultdict(int)

    for number, row in enumerate(rows, start=2):
        kind_raw = (row.get(_KIND) or "").strip()
        kind = _KINDS.get(kind_raw)
        # The IN half of a transfer is the same movement as its OUT half seen
        # from the other end. Importing both would invent money.
        if kind is None or kind == "transfer_in":
            continue

        try:
            when = _excel_datetime(row.get(_PERIOD))
            code = (row.get(_CURRENCY) or currency or "").strip().upper()
            if len(code) != 3:
                raise ValueError("no currency")
            amount = _amount_minor(row.get(_AMOUNT), code)
            account = (row.get(_ACCOUNT) or "").strip()
            if not account:
                raise ValueError("no account")
        except (TypeError, ValueError) as exc:
            summary["failed"] += 1
            summary["problems"].append(f"row {number}: {exc}")
            continue

        bucket = (when, row.get(_AMOUNT),
                  "transfer" if kind == "transfer_out" else kind)
        key = _row_key(row, when, seen[bucket])
        seen[bucket] += 1
        if key in existing_keys:
            summary["skipped_existing"] += 1
            continue

        try:
            src_id = account_for(account, code)
            if kind == "transfer_out":
                other = (row.get(_CATEGORY) or "").strip()
                if not other:
                    raise ValueError("a transfer with no other side")
                txn = finance_service.create_transaction(
                    db, user, "transfer", amount, when.date(),
                    from_account=src_id, to_account=account_for(other, code),
                    note=(row.get(_NOTE) or None),
                    tag=(row.get(_TAG) or None))
            else:
                category_id = category_for(
                    kind, (row.get(_CATEGORY) or "").strip(),
                    (row.get(_SUBCATEGORY) or "").strip() or None)
                txn = finance_service.create_transaction(
                    db, user, kind, amount, when.date(),
                    from_account=src_id if kind == "expense" else None,
                    to_account=src_id if kind == "income" else None,
                    category=category_id,
                    note=(row.get(_NOTE) or None),
                    description=(row.get("Description") or None),
                    tag=(row.get(_TAG) or None))
        except ValueError as exc:
            summary["failed"] += 1
            summary["problems"].append(f"row {number}: {exc}")
            continue

        txn.import_key = key
        db.commit()
        existing_keys.add(key)
        summary["created"] += 1

    summary["problems"] = summary["problems"][:50]
    return summary
