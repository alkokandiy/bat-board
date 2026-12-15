"""Photograph a receipt, and the row exists only once the person says so.

An agent that writes money rows off a photograph is the riskiest thing in
this project, and every test here exists because of one asymmetry: a wrong
row is worse than no row. A missing receipt is a gap somebody notices. A
confidently wrong total is invisible, and every figure after it is wrong
with no sign of why.

So the tests are mostly about refusing: refusing to post without a yes,
refusing to invent a total it could not read, refusing to act on a picture
it was not handed.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

import models
from database import SessionLocal
from services import alfred_agent, alfred_tools, finance_service, receipt_service

_n = [9400000]

PHOTO = [{"data": b"\xff\xd8\xff\xe0 not really a jpeg", "mime_type": "image/jpeg"}]


def _mk_user(**kw):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"receipt{_n[0]}", hashed_password="x",
                              timezone="UTC", finance_enabled=True,
                              main_currency="UZS", points=0, **kw)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _accounts(db, uid, *names):
    user = db.get(models.BatAccount, uid)
    return [finance_service.create_account(db, user, n, "cash", "UZS")
            for n in (names or ("Cash",))]


def _read(db, uid, images=PHOTO, **args):
    return alfred_tools.execute_tool(
        db, db.get(models.BatAccount, uid), "read_receipt", args,
        inbound_images=images)


def _pending(db, uid):
    return (db.query(models.BatPendingAlfredAction)
            .filter(models.BatPendingAlfredAction.owner_id == uid).first())


def _ledger(db, uid):
    user = db.get(models.BatAccount, uid)
    return finance_service.list_transactions(
        db, user, date.today() - timedelta(days=60), date.today() + timedelta(days=1))


# --- it proposes, it never posts -------------------------------------------


class TestNothingIsWrittenWithoutAYes:
    def test_a_reading_stages_a_proposal_and_writes_no_row(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="120000", note="Pharmacy")
            assert out["status"] == "proposed"
            assert _ledger(db, uid) == []
            assert _pending(db, uid) is not None
        finally:
            db.close()

    def test_the_question_says_the_figure_the_way_the_app_prints_it(self):
        """He was once told "39,900,000" for a screen reading 399 000,00. The
        confirmation is the one sentence he decides on; it cannot be in a
        different language from the ledger behind it."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="120000", note="Pharmacy")
            assert "120 000,00 UZS" in out["confirmation"]
            assert "12000000" not in out["confirmation"]
            assert "Cash" in out["confirmation"]
            assert "Pharmacy" in out["confirmation"]
        finally:
            db.close()

    def test_yes_writes_exactly_what_was_offered(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            cash = _accounts(db, uid)[0]
            _read(db, uid, kind="expense", amount="120000", note="Pharmacy",
                  when="2026-12-02")
            row = _pending(db, uid)
            alfred_agent._execute_pending(db, user, row)

            rows = _ledger(db, uid)
            assert len(rows) == 1
            assert rows[0].amount_minor == 12000000
            assert rows[0].kind == "expense"
            assert rows[0].from_account_id == cash.id
            assert rows[0].occurred_on.isoformat() == "2026-12-02"
            assert _pending(db, uid) is None
        finally:
            db.close()

    def test_a_second_photograph_replaces_the_first_proposal(self):
        """One pending action per person. Two half-answered questions is how
        a YES lands on the one they were not looking at."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            _read(db, uid, kind="expense", amount="120000", note="Pharmacy")
            _read(db, uid, kind="expense", amount="8000", note="Bus")
            assert "8 000,00 UZS" in _pending(db, uid).confirmation_message
            assert db.query(models.BatPendingAlfredAction).filter(
                models.BatPendingAlfredAction.owner_id == uid).count() == 1
        finally:
            db.close()


# --- it refuses rather than guesses ----------------------------------------


class TestItNamesWhatItCouldNotRead:
    def test_an_unreadable_total_produces_no_proposal_at_all(self):
        """The one failure worth being loud about. Everything else can be
        asked about around a known total; without the total there is nothing
        to ask about — and a guessed one poisons every figure after it."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="120000",
                        could_not_read=["amount"])
            assert "error" in out
            assert "guessing" in out["error"]
            assert _pending(db, uid) is None
            assert _ledger(db, uid) == []
        finally:
            db.close()

    def test_an_unreadable_date_is_declared_not_smoothed_over(self):
        """Today is then a guess, and a person told so checks it. One not
        told assumes the date came off the paper."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="120000",
                        could_not_read=["date"])
            assert "could not read the date" in out["confirmation"]
            assert out["uncertain"] == ["date"]
        finally:
            db.close()

    def test_several_unreadable_fields_read_as_a_sentence(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="120000",
                        could_not_read=["date", "merchant"])
            assert "the date and merchant" in out["confirmation"]
        finally:
            db.close()

    def test_a_clean_reading_claims_no_uncertainty(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="120000")
            assert "could not read" not in out["confirmation"]
            assert out["uncertain"] == []
        finally:
            db.close()


# --- it obeys the ledger's own rules ---------------------------------------


class TestTheSameInvariantAsATypedRow:
    def test_a_receipt_is_never_a_transfer(self):
        """A receipt records a dealing with somebody else; a transfer is the
        person's own money arriving somewhere else of theirs. Allowing it
        would let an unreadable payee become a movement between their own
        accounts, which balances to nothing and hides the spend.

        Given BOTH ends, so the ledger itself would happily accept this row.
        The only thing refusing it is the rule that a receipt is not a
        transfer — which is the thing under test."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid, "Cash", "Card")
            out = _read(db, uid, kind="transfer", amount="120000",
                        from_account="Cash", to_account="Card")
            assert "error" in out
            assert _pending(db, uid) is None
            assert _ledger(db, uid) == []
        finally:
            db.close()

    def test_an_expense_may_not_also_name_where_it_landed(self):
        """Only `resolve_posting` catches this one. An expense with a
        destination is a row no writer could have produced, and the shape of
        a record is decided in exactly one place for every writer — a typed
        one, an imported one, and now a photographed one."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid, "Cash", "Card")
            out = _read(db, uid, kind="expense", amount="120000",
                        from_account="Cash", to_account="Card")
            assert "error" in out
            assert _pending(db, uid) is None
        finally:
            db.close()

    def test_a_category_from_the_wrong_tree_is_refused_before_the_question(self):
        """Checked BEFORE they are asked. A proposal the ledger would refuse
        means saying yes to something that then fails, and the failure
        arrives detached from the decision that caused it."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            _accounts(db, uid)
            finance_service.create_category(db, user, "Salary", "income", "💼")
            out = _read(db, uid, kind="expense", amount="120000", category="Salary")
            assert "error" in out
            assert _pending(db, uid) is None
        finally:
            db.close()

    def test_a_negative_total_is_refused(self):
        """Sign is carried by the kind. A negative expense reads as income in
        every total that sums the column."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="-120000")
            assert "error" in out
            assert _pending(db, uid) is None
        finally:
            db.close()

    def test_the_amount_is_read_in_the_accounts_own_currency(self):
        """"45000" needs to know how many minor digits the currency has.
        Guessing is how a ledger ends up out by a factor of a hundred."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            finance_service.create_account(db, user, "Yen", "cash", "JPY")
            out = _read(db, uid, kind="expense", amount="1200", from_account="Yen")
            assert "1 200 JPY" in out["confirmation"]
        finally:
            db.close()

    def test_one_wallet_is_not_a_question(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid, "Cash")
            assert _read(db, uid, kind="expense", amount="8000")["status"] == "proposed"
        finally:
            db.close()

    def test_two_wallets_and_no_hint_is_a_question(self):
        """It asks rather than picking. Which account a receipt was paid from
        is not visible on most receipts, and choosing the wrong one moves
        money out of an account that still has it."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid, "Cash", "Card")
            out = _read(db, uid, kind="expense", amount="8000")
            assert "error" in out
            assert "Cash" in out["error"] and "Card" in out["error"]
            assert _pending(db, uid) is None
        finally:
            db.close()


# --- the photograph itself --------------------------------------------------


class TestThePicture:
    def test_it_will_not_act_without_one(self):
        """The tool reads what the turn carried. A model that could name
        which picture to file could file one it was never handed — and a
        receipt can carry a card number, a name and a signature."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, images=None, kind="expense", amount="120000")
            assert "error" in out
            assert _pending(db, uid) is None
        finally:
            db.close()

    def test_a_missing_object_store_does_not_stop_the_reading(self):
        """The receipt is the evidence, the row is the point. Refusing to log
        a spend because a bucket is unconfigured is the tail wagging the dog.
        (No store is configured in tests, so this is the live path.)"""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="120000")
            assert out["status"] == "proposed"
            user = db.get(models.BatAccount, uid)
            alfred_agent._execute_pending(db, user, _pending(db, uid))
            assert len(_ledger(db, uid)) == 1
        finally:
            db.close()


# --- where it sits among the other tools ------------------------------------


class TestItsPlaceInTheRegistry:
    def test_it_is_not_in_the_destructive_set(self):
        """It shares the gate with the deletions but is not one of them. The
        destructive set carries extra machinery — an expected_title interlock
        — that is meaningless for a row which does not exist yet."""
        assert "read_receipt" not in [t["name"] for t in alfred_tools.DESTRUCTIVE_TOOLS]
        assert "read_receipt" in [t["name"] for t in alfred_tools.WRITE_TOOLS]

    def test_it_is_off_when_the_finance_track_is_off(self):
        """Rule 5: off must mean off everywhere."""
        assert "read_receipt" in alfred_tools.FINANCE_TOOL_NAMES


class TestWhatTheyAreToldBeforeTheFirstOne:
    """A cheque can carry a card number, a name and a signature, and reading
    one sends it to an LLM provider that may be a third party under the
    person's own key."""

    def test_the_first_receipt_says_where_the_picture_goes(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            out = _read(db, uid, kind="expense", amount="120000")
            assert out["notice"]
            assert "card number" in out["confirmation"]
            assert "provider" in out["confirmation"]
            # Ahead of the question, not after it: by the time they are
            # deciding about the figure, the picture has already gone.
            assert (out["confirmation"].index("provider")
                    < out["confirmation"].index("Shall I"))
        finally:
            db.close()

    def test_it_is_said_once_and_then_never_again(self):
        """A warning repeated on every receipt is read by nobody past the
        third one, and then it is decoration rather than a disclosure."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            _read(db, uid, kind="expense", amount="120000")
            second = _read(db, uid, kind="expense", amount="8000")
            assert second["notice"] is None
            assert "card number" not in second["confirmation"]
        finally:
            db.close()

    def test_it_survives_the_turn_it_was_said_in(self):
        """Marked on the account, not in memory: the next receipt is a
        different process on a different worker."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            _read(db, uid, kind="expense", amount="120000")
        finally:
            db.close()
        db = SessionLocal()
        try:
            assert db.get(models.BatAccount, uid).receipt_notice_at is not None
        finally:
            db.close()

    def test_a_refused_reading_does_not_burn_the_notice(self):
        """Nothing was sent anywhere they were not told about — the tool
        refused before any picture reached a provider — so the disclosure
        has not been made and must still be made next time."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            _read(db, uid, kind="transfer", amount="120000")
            assert db.get(models.BatAccount, uid).receipt_notice_at is None
            out = _read(db, uid, kind="expense", amount="120000")
            assert out["notice"]
        finally:
            db.close()


class TestTheYesActuallyReachesIt:
    """The gate used to recognise only `delete_*`, so a YES to a receipt fell
    straight through to the model: the proposal sat there, nothing was
    written, and Alfred was free to improvise a reply about a row that did
    not exist. The gate is the whole safety argument for this feature, so it
    has to be the thing that answers."""

    def test_yes_is_handled_by_the_gate_and_never_by_the_model(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            _accounts(db, uid)
            _read(db, uid, kind="expense", amount="120000", note="Pharmacy")
            status, reply = alfred_agent.check_pending_action(db, user, "yes")
            assert status == "handled"
            assert "120 000,00 UZS" in reply
            assert len(_ledger(db, uid)) == 1
        finally:
            db.close()

    def test_anything_else_cancels_it_and_writes_nothing(self):
        """Silence is not consent, and neither is a change of subject."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            _accounts(db, uid)
            _read(db, uid, kind="expense", amount="120000")
            status, _ = alfred_agent.check_pending_action(
                db, user, "actually it was 90 000")
            assert status == "fallthrough"
            assert _ledger(db, uid) == []
            assert _pending(db, uid) is None
        finally:
            db.close()

    def test_a_proposal_does_not_stand_indefinitely(self):
        """Half an hour: long enough to put the phone down and find the
        actual receipt, short enough that a stray "yes" tomorrow cannot land
        on a figure nobody remembers being shown."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            _accounts(db, uid)
            _read(db, uid, kind="expense", amount="120000")
            expires = _pending(db, uid).expires_at
            if expires.tzinfo is not None:
                expires = expires.replace(tzinfo=None)
            left = expires - datetime.now(timezone.utc).replace(tzinfo=None)
            assert timedelta(minutes=1) < left <= timedelta(hours=1)
        finally:
            db.close()

    def test_an_expired_proposal_cannot_be_accepted(self):
        """A yes tomorrow morning must not land on something half-remembered
        from last night."""
        uid = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            _accounts(db, uid)
            _read(db, uid, kind="expense", amount="120000")
            row = _pending(db, uid)
            row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) \
                - timedelta(minutes=1)
            db.commit()
            status, _ = alfred_agent.check_pending_action(db, user, "yes")
            assert status != "handled"
            assert _ledger(db, uid) == []
        finally:
            db.close()


class TestThePhotographEndsUpOnTheRow:
    """The whole point of reading it was that the picture stays beside the
    record. These go through `confirm` directly: no object store is
    configured in tests, so the attachment row is made by hand — which is
    also the only way to hand `confirm` somebody else's id and watch it
    refuse."""

    def _orphan(self, db, owner_id):
        row = models.Attachment(
            object_key=f"receipts/{owner_id}/test", content_type="image/jpeg",
            size_bytes=12, owner_id=owner_id, transaction_id=None)
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    def _args(self, db, uid, attachment_id):
        cash = _accounts(db, uid)[0]
        return {"kind": "expense", "amount_minor": 12000000,
                "occurred_on": date.today().isoformat(),
                "note": "Pharmacy", "attachment_id": attachment_id,
                "from_account_id": cash.id, "to_account_id": None,
                "category_id": None}

    def test_it_is_bound_to_the_row_the_yes_created(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            shot = self._orphan(db, uid)
            txn = receipt_service.confirm(db, user, self._args(db, uid, shot.id))
            db.refresh(shot)
            assert shot.transaction_id == txn.id
        finally:
            db.close()

    def test_it_will_not_staple_somebody_elses_photograph_to_this_ledger(self):
        """A stale pending row naming another person's attachment would
        otherwise disclose their picture into this person's records — and
        the id alone cannot tell the difference."""
        mine = _mk_user()
        theirs = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, mine)
            not_mine = self._orphan(db, theirs)
            txn = receipt_service.confirm(db, user, self._args(db, mine, not_mine.id))
            db.refresh(not_mine)
            assert not_mine.transaction_id is None
            # The row is still written: the record is the point, and losing
            # the spend because of a bad attachment id would be worse.
            assert txn.amount_minor == 12000000
        finally:
            db.close()

    def test_a_row_with_no_photograph_is_still_written(self):
        uid = _mk_user()
        db = SessionLocal()
        try:
            user = db.get(models.BatAccount, uid)
            txn = receipt_service.confirm(db, user, self._args(db, uid, None))
            assert txn.id is not None
        finally:
            db.close()
