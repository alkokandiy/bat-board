"""Reading a Money Manager export into the ledger.

The fixtures here are built as real .xlsx bytes rather than mocked, because
every interesting bug in this importer lives in the file format rather than in
the mapping: absent cells, a repeated header name, and a transfer written as
two rows. A mocked reader would test none of it.

The shape mirrors a genuine export — the same twelve columns in the same
order, including the final column that repeats the header "Accounts" while
holding the amount.
"""

import io
import zipfile
from datetime import datetime

import pytest

import models
from database import SessionLocal
from services import finance_import, finance_service

HEADERS = ["Period", "Accounts", "Category", "Subcategory", "Note", "UZS",
           "Income/Expense", "Tag", "Description", "Amount", "Currency", "Accounts"]


def _serial(when: datetime) -> str:
    return repr((when - datetime(1899, 12, 30)).total_seconds() / 86400.0)


def _col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _xlsx(rows: list) -> bytes:
    """Build a real .xlsx. Cells that are None are OMITTED, exactly as the
    genuine export omits blanks — which is the trap this importer exists to
    survive."""
    shared, index = [], {}

    def sid(text):
        if text not in index:
            index[text] = len(shared)
            shared.append(text)
        return index[text]

    xml_rows = []
    for r, row in enumerate([HEADERS] + rows, start=1):
        cells = []
        for c, value in enumerate(row, start=1):
            if value is None:
                continue                      # absent, not empty
            ref = f"{_col(c)}{r}"
            if isinstance(value, str) and not value.replace(".", "", 1).isdigit():
                cells.append(f'<c r="{ref}" t="s"><v>{sid(value)}</v></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')

    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = f'<?xml version="1.0"?><worksheet {ns}><sheetData>{"".join(xml_rows)}</sheetData></worksheet>'
    strings = ('<?xml version="1.0"?><sst %s count="%d" uniqueCount="%d">%s</sst>'
               % (ns, len(shared), len(shared),
                  "".join(f"<si><t>{s}</t></si>" for s in shared)))
    workbook = f'<?xml version="1.0"?><workbook {ns}><sheets><sheet name="Sheet1" sheetId="1"/></sheets></workbook>'

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/sharedStrings.xml", strings)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def _row(when, account, category, kind, amount, sub=None, note=None):
    """One export row, with the gaps a real one has."""
    return [_serial(when), account, category, sub, note, amount,
            kind, None, None, amount, "UZS", amount]


_n = [771000]


def _user(tz="Asia/Tashkent"):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"imp{_n[0]}", hashed_password="x", timezone=tz)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _import(uid, blob):
    db = SessionLocal()
    try:
        return finance_import.run(db, db.get(models.BatAccount, uid), blob)
    finally:
        db.close()


def _rows(uid):
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        return finance_service.list_transactions(db, user, limit=1000)
    finally:
        db.close()


WHEN = datetime(2026, 11, 18, 13, 22, 44)


# --- the format's three traps ----------------------------------------------

class TestTheFileFormat:
    def test_an_absent_cell_does_not_shift_the_columns(self):
        """The row with no subcategory is the one that breaks a positional
        reader: every later value slides one place left, so the amount lands
        in Currency and the kind lands in Amount."""
        uid = _user()
        blob = _xlsx([
            _row(WHEN, "Cash", "ERAM", "Exp.", "212121"),                    # no sub
            _row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop"),       # has one
        ])
        _import(uid, blob)

        amounts = sorted(t.amount_minor for t in _rows(uid))
        assert amounts == [21212100, 33300000]
        assert all(t.currency == "UZS" for t in _rows(uid))

    def test_a_transfer_is_one_transaction_not_two(self):
        """The export writes a transfer twice — out of one account and into
        the other. Importing both would invent money that never existed."""
        uid = _user()
        blob = _xlsx([
            _row(WHEN, "Cash", "Card", "Transfer-Out", "444000"),
            _row(WHEN, "Card", "Cash", "Transfer-In", "444000"),
        ])
        summary = _import(uid, blob)

        rows = _rows(uid)
        assert len(rows) == 1, [t.kind for t in rows]
        assert rows[0].kind == "transfer"
        assert rows[0].amount_minor == 44400000
        assert summary["created"] == 1
        # The IN half must be RECOGNISED and skipped, not attempted and
        # rejected. Without this the row count is right by accident — the
        # ledger's own invariant refuses the bad half — and a change that
        # starts importing both looks like a silent failure instead of a
        # doubled ledger.
        assert summary["failed"] == 0, summary["problems"]

    def test_a_transfer_moves_between_the_two_named_accounts(self):
        uid = _user()
        _import(uid, _xlsx([
            _row(WHEN, "Cash", "Card", "Transfer-Out", "444000"),
            _row(WHEN, "Card", "Cash", "Transfer-In", "444000"),
        ]))
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            names = {a.id: a.name for a in finance_service.list_accounts(db, user, True)}
            txn = finance_service.list_transactions(db, user)[0]
            assert names[txn.from_account_id] == "Cash"
            assert names[txn.to_account_id] == "Card"
        finally:
            db.close()

    def test_the_repeated_accounts_header_is_not_mistaken_for_an_account(self):
        """The last column repeats the header "Accounts" and holds the amount.
        Trusting the name would file every row against an account called
        "212121"."""
        uid = _user()
        _import(uid, _xlsx([_row(WHEN, "Cash", "ERAM", "Exp.", "212121")]))
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            names = {a.name for a in finance_service.list_accounts(db, user, True)}
            assert names == {"Cash"}
        finally:
            db.close()


# --- importing twice -------------------------------------------------------

class TestRunningItTwice:
    def test_the_same_file_twice_adds_nothing(self):
        uid = _user()
        blob = _xlsx([
            _row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop"),
            _row(WHEN, "Cash", "Parents", "Income", "777000"),
        ])
        first = _import(uid, blob)
        second = _import(uid, blob)

        assert first["created"] == 2
        assert second["created"] == 0
        assert second["skipped_existing"] == 2
        assert len(_rows(uid)) == 2

    def test_two_genuinely_identical_rows_both_import(self):
        """Buying the same thing twice in the same second is unusual and real.
        Deduplicating on content alone would silently drop the second."""
        uid = _user()
        blob = _xlsx([
            _row(WHEN, "Cash", "Food", "Exp.", "6000", sub="Shop", note="Orbit"),
            _row(WHEN, "Cash", "Food", "Exp.", "6000", sub="Shop", note="Orbit"),
        ])
        assert _import(uid, blob)["created"] == 2
        assert len(_rows(uid)) == 2

        # ...and re-importing still adds nothing.
        assert _import(uid, blob)["created"] == 0
        assert len(_rows(uid)) == 2

    def test_a_second_file_with_new_rows_adds_only_those(self):
        uid = _user()
        first = _xlsx([_row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop")])
        _import(uid, first)
        second = _xlsx([
            _row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop"),
            _row(datetime(2026, 11, 19, 9, 0), "Cash", "Food", "Exp.", "4000", sub="Shop"),
        ])
        summary = _import(uid, second)
        assert summary["created"] == 1
        assert summary["skipped_existing"] == 1
        assert len(_rows(uid)) == 2


# --- what it builds --------------------------------------------------------

class TestAccountsAndCategories:
    def test_the_emoji_becomes_the_icon_and_the_rest_the_name(self):
        uid = _user()
        _import(uid, _xlsx([
            _row(WHEN, "Cash", "💎ERAM", "Exp.", "212121"),
            _row(WHEN, "Cash", "👬🏻 Social Life", "Exp.", "100000", sub="Friend"),
        ]))
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            by_name = {c.name: c for c in finance_service.list_categories(db, user)}
            assert by_name["ERAM"].icon == "💎"
            # A skin-tone modifier is two codepoints; slicing by count breaks it.
            assert by_name["Social Life"].icon == "👬🏻"
            assert by_name["Friend"].parent_id == by_name["Social Life"].id
        finally:
            db.close()

    def test_income_and_expense_categories_of_the_same_name_stay_apart(self):
        """The real export has 'Other' on both sides. One shared row would
        make every report ambiguous."""
        uid = _user()
        _import(uid, _xlsx([
            _row(WHEN, "Cash", "Other", "Exp.", "212121"),
            _row(WHEN, "Cash", "Other", "Income", "9000"),
        ]))
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            others = [c for c in finance_service.list_categories(db, user) if c.name == "Other"]
            assert sorted(c.kind for c in others) == ["expense", "income"]
        finally:
            db.close()

    def test_a_card_is_recognised_as_a_card_not_as_cash(self):
        """The group is the difference between money held and money owed."""
        uid = _user()
        _import(uid, _xlsx([
            _row(WHEN, "Cash", "ERAM", "Exp.", "212121"),
            _row(WHEN, "Card", "ERAM", "Exp.", "6000"),
        ]))
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            groups = {a.name: a.group for a in finance_service.list_accounts(db, user, True)}
            assert groups == {"Cash": "cash", "Card": "card"}
        finally:
            db.close()

    def test_an_existing_account_is_reused_rather_than_duplicated(self):
        uid = _user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            finance_service.create_account(db, user, "Cash", "cash", "UZS")
        finally:
            db.close()

        _import(uid, _xlsx([_row(WHEN, "Cash", "ERAM", "Exp.", "212121")]))
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            assert len(finance_service.list_accounts(db, user, True)) == 1
        finally:
            db.close()


# --- the dry run -----------------------------------------------------------

class TestThePreview:
    def test_it_writes_nothing(self):
        uid = _user()
        blob = _xlsx([
            _row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop"),
            _row(WHEN, "Cash", "Card", "Transfer-Out", "444000"),
            _row(WHEN, "Card", "Cash", "Transfer-In", "444000"),
        ])
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            out = finance_import.plan(db, user, blob)
        finally:
            db.close()

        assert out["expense"] == 1
        assert out["transfers"] == 1          # the pair counted once
        assert out["to_import"] == 2
        assert sorted(out["accounts_to_create"]) == ["Card", "Cash"]
        assert _rows(uid) == []

    def test_it_says_what_is_already_there(self):
        uid = _user()
        blob = _xlsx([_row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop")])
        _import(uid, blob)

        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            out = finance_import.plan(db, user, blob)
        finally:
            db.close()
        assert out["already_imported"] == 1
        assert out["to_import"] == 0

    def test_it_reports_the_span_of_the_file(self):
        uid = _user()
        blob = _xlsx([
            _row(datetime(2026, 6, 20, 10, 0), "Cash", "Food", "Exp.", "1000"),
            _row(datetime(2026, 11, 29, 13, 0), "Cash", "Food", "Exp.", "2000"),
        ])
        db = SessionLocal()
        try:
            out = finance_import.plan(db, db.get(models.BatAccount, uid), blob)
        finally:
            db.close()
        assert out["first_date"] == "2026-06-20"
        assert out["last_date"] == "2026-11-29"


# --- refusing what it cannot read ------------------------------------------

class TestBadInput:
    def test_something_that_is_not_a_spreadsheet(self):
        uid = _user()
        db = SessionLocal()
        try:
            with pytest.raises(ValueError) as exc:
                finance_import.plan(db, db.get(models.BatAccount, uid), b"not a zip at all")
            assert "not an Excel file" in str(exc.value)
        finally:
            db.close()

    def test_a_spreadsheet_that_is_not_this_export(self):
        """A real .xlsx with the wrong columns — a shopping list, a payslip.
        It must say what is wrong, not fail somewhere deep in the mapping."""
        uid = _user()
        global HEADERS
        original = HEADERS
        try:
            HEADERS = ["Name", "Quantity", "Price"]
            blob = _xlsx([["Bread", "2", "9000"]])
        finally:
            HEADERS = original
        db = SessionLocal()
        try:
            with pytest.raises(ValueError) as exc:
                finance_import.plan(db, db.get(models.BatAccount, uid), blob)
            assert "Money Manager" in str(exc.value)
        finally:
            db.close()

    def test_one_unreadable_row_does_not_stop_the_rest(self):
        """A file is worth importing even when a row in it is not."""
        uid = _user()
        good = _row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop")
        bad = _row(WHEN, "Cash", "Food", "Exp.", "not-a-number", sub="Shop")
        summary = _import(uid, _xlsx([good, bad]))

        assert summary["created"] == 1
        assert summary["failed"] == 1
        assert summary["problems"]
        assert len(_rows(uid)) == 1


# --- the rules that hold for every writer ----------------------------------

class TestItObeysTheLedgersRules:
    def test_an_import_pays_no_bat_points(self):
        uid = _user()
        db = SessionLocal()
        try:
            before = db.get(models.BatAccount, uid).points
        finally:
            db.close()

        _import(uid, _xlsx([
            _row(WHEN, "Cash", "Parents", "Income", "777000"),
            _row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop"),
        ]))

        db = SessionLocal()
        try:
            assert db.get(models.BatAccount, uid).points == before
        finally:
            db.close()

    def test_one_persons_import_cannot_be_seen_by_another(self):
        mine, theirs = _user(), _user()
        _import(mine, _xlsx([_row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop")]))
        assert len(_rows(mine)) == 1
        assert _rows(theirs) == []

    def test_importing_the_same_file_as_two_people_gives_each_their_own(self):
        """Keys are unique per owner, not globally: two people shopping at the
        same price on the same day is a coincidence, not a duplicate."""
        blob = _xlsx([_row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop")])
        a, b = _user(), _user()
        assert _import(a, blob)["created"] == 1
        assert _import(b, blob)["created"] == 1

    def test_the_totals_match_the_file(self):
        uid = _user()
        _import(uid, _xlsx([
            _row(WHEN, "Cash", "Parents", "Income", "777000"),
            _row(WHEN, "Cash", "Food", "Exp.", "333000", sub="Shop"),
            _row(WHEN, "Cash", "Food", "Exp.", "888000", sub="Shop"),
            # A transfer must count as neither.
            _row(WHEN, "Cash", "Card", "Transfer-Out", "444000"),
            _row(WHEN, "Card", "Cash", "Transfer-In", "444000"),
        ]))
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            totals = finance_service.period_totals(
                db, user, WHEN.date(), WHEN.date())
        finally:
            db.close()
        assert totals["income_minor"] == 77700000
        assert totals["expense_minor"] == 122100000


# --- the web surface -------------------------------------------------------

class TestTheEndpoints:
    def test_preview_then_import_then_export(self, client, auth_headers):
        h = auth_headers("imp_web")
        blob = _xlsx([
            _row(WHEN, "Cash", "🍜 Food", "Exp.", "333000", sub="Shop", note="Orbit"),
            _row(WHEN, "Cash", "Card", "Transfer-Out", "444000"),
            _row(WHEN, "Card", "Cash", "Transfer-In", "444000"),
        ])
        f = ("export.xlsx", blob,
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        preview = client.post("/api/finance/import/preview", headers=h, files={"file": f})
        assert preview.status_code == 200, preview.text
        assert preview.json()["to_import"] == 2

        done = client.post("/api/finance/import", headers=h, files={"file": f})
        assert done.status_code == 200, done.text
        assert done.json()["created"] == 2

        csv_out = client.get("/api/finance/export.csv", headers=h)
        assert csv_out.status_code == 200
        body = csv_out.text
        assert "Orbit" in body
        assert "120.00" in body or "333000" in body
        assert "transfer" in body

    def test_a_rubbish_upload_is_refused_with_a_reason(self, client, auth_headers):
        h = auth_headers("imp_web_bad")
        f = ("notes.txt", b"hello", "text/plain")
        r = client.post("/api/finance/import/preview", headers=h, files={"file": f})
        assert r.status_code == 400
        assert "Excel" in r.json()["detail"]

    def test_the_export_shows_only_your_own_ledger(self, client, auth_headers):
        mine = auth_headers("imp_mine")
        theirs = auth_headers("imp_theirs")
        f = ("e.xlsx", _xlsx([_row(WHEN, "Cash", "Food", "Exp.", "99999", note="SECRET")]),
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        client.post("/api/finance/import", headers=theirs, files={"file": f})

        body = client.get("/api/finance/export.csv", headers=mine).text
        assert "SECRET" not in body
