"""Accounts you can correct: rename, re-file, put away — and a card's statement.

The rules this file is here to hold:

  * a rename reaches every past record, because records point at the id;
  * an account with records can never be deleted, only archived;
  * the currency is frozen once anything is recorded on it, because a
    transaction has no currency of its own and changing it would relabel
    history in silence;
  * a card's payable figure is the billed amount less what has been paid, and
    spending since the statement is counted separately.
"""

from datetime import date, timedelta

import pytest


def _account(client, h, name, group="cash", currency="UZS", **extra):
    body = {"name": name, "group": group, "currency": currency}
    body.update(extra)
    r = client.post("/api/finance/accounts", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _category(client, h, name="Food", kind="expense"):
    return client.post("/api/finance/categories", headers=h,
                       json={"name": name, "kind": kind}).json()


def _expense(client, h, account_id, category_id, amount, day):
    return client.post("/api/finance/transactions", headers=h, json={
        "kind": "expense", "amount_minor": amount, "occurred_on": day,
        "from_account_id": account_id, "category_id": category_id})


def _ledger(client, h, start="2026-01-01", end="2027-12-31"):
    r = client.get(f"/api/finance/ledger?start={start}&end={end}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["transactions"]


def _patch(client, h, account_id, **body):
    return client.patch(f"/api/finance/accounts/{account_id}", headers=h, json=body)


class TestRenaming:
    def test_a_rename_reaches_every_past_record(self, client, auth_headers):
        h = auth_headers("acct_rename")
        card = _account(client, h, "Card", group="card")
        food = _category(client, h)
        _expense(client, h, card["id"], food["id"], 600000, "2026-12-01")

        r = _patch(client, h, card["id"], name="Humo")
        assert r.status_code == 200, r.text
        assert r.json()["name"] == "Humo"

        # The record was never given a copy of the name, so it already reads
        # the new one. This is the whole reason a rename needs no sweep.
        rows = _ledger(client, h)
        assert rows[0]["from_account_name"] == "Humo"

    def test_a_blank_name_is_refused(self, client, auth_headers):
        h = auth_headers("acct_blank")
        a = _account(client, h, "Cash")
        assert _patch(client, h, a["id"], name="   ").status_code == 400

    def test_another_persons_account_is_not_found(self, client, auth_headers):
        mine = auth_headers("acct_mine")
        theirs = auth_headers("acct_theirs")
        a = _account(client, theirs, "Theirs")
        assert _patch(client, mine, a["id"], name="Stolen").status_code == 400
        assert client.delete(f"/api/finance/accounts/{a['id']}",
                             headers=mine).status_code == 400


class TestTheCurrencyIsFrozenOnceUsed:
    def test_an_empty_account_may_change_currency(self, client, auth_headers):
        h = auth_headers("acct_cur1")
        a = _account(client, h, "Wallet")
        r = _patch(client, h, a["id"], currency="usd")
        assert r.status_code == 200
        assert r.json()["currency"] == "USD"

    def test_an_account_with_records_may_not(self, client, auth_headers):
        h = auth_headers("acct_cur2")
        a = _account(client, h, "Wallet")
        food = _category(client, h)
        _expense(client, h, a["id"], food["id"], 1000, "2026-12-01")
        r = _patch(client, h, a["id"], currency="USD")
        assert r.status_code == 400
        assert "currency" in r.json()["detail"].lower()

    def test_restating_the_same_currency_is_not_a_change(self, client, auth_headers):
        h = auth_headers("acct_cur3")
        a = _account(client, h, "Wallet")
        food = _category(client, h)
        _expense(client, h, a["id"], food["id"], 1000, "2026-12-01")
        # A form that posts every field must not be refused for sending the
        # value back unchanged.
        assert _patch(client, h, a["id"], name="Purse", currency="UZS").status_code == 200


class TestRemoving:
    def test_an_unused_account_is_deleted(self, client, auth_headers):
        h = auth_headers("acct_del")
        a = _account(client, h, "Typo")
        r = client.delete(f"/api/finance/accounts/{a['id']}", headers=h)
        assert r.status_code == 200
        assert r.json()["outcome"] == "deleted"
        assert all(x["id"] != a["id"] for x in
                   client.get("/api/finance/accounts", headers=h).json())

    def test_an_account_with_records_is_archived_not_deleted(self, client, auth_headers):
        h = auth_headers("acct_arch")
        a = _account(client, h, "Old card", group="card")
        food = _category(client, h)
        _expense(client, h, a["id"], food["id"], 500000, "2026-12-01")

        r = client.delete(f"/api/finance/accounts/{a['id']}", headers=h)
        assert r.status_code == 200
        assert r.json() == {"outcome": "archived", "transactions": 1, "name": "Old card"}

        # Gone from the pickers, still there for the history.
        assert all(x["id"] != a["id"] for x in
                   client.get("/api/finance/accounts", headers=h).json())
        kept = client.get("/api/finance/accounts?include_archived=true", headers=h).json()
        assert any(x["id"] == a["id"] for x in kept)

        # And the spending it holds did not disappear from the ledger.
        rows = _ledger(client, h)
        assert rows[0]["amount_minor"] == 500000

    def test_the_count_is_visible_before_the_button_is_pressed(self, client, auth_headers):
        h = auth_headers("acct_count")
        a = _account(client, h, "Cash")
        food = _category(client, h)
        for day in ("2026-12-01", "2026-12-02"):
            _expense(client, h, a["id"], food["id"], 1000, day)
        got = client.get("/api/finance/accounts", headers=h).json()[0]
        assert got["transaction_count"] == 2


class TestGroups:
    def test_re_filing_moves_it_between_assets_and_liabilities(self, client, auth_headers):
        h = auth_headers("acct_group")
        a = _account(client, h, "Humo", group="cash")
        r = _patch(client, h, a["id"], group="card")
        assert r.status_code == 200
        assert r.json()["group"] == "card"

    def test_an_unknown_group_is_refused(self, client, auth_headers):
        h = auth_headers("acct_group2")
        a = _account(client, h, "Humo")
        assert _patch(client, h, a["id"], group="crypto").status_code == 400

    def test_leaving_card_drops_the_settlement_day(self, client, auth_headers):
        h = auth_headers("acct_group3")
        a = _account(client, h, "Humo", group="card", settlement_day=25)
        assert a["settlement_day"] == 25
        r = _patch(client, h, a["id"], group="bank")
        # A settlement day on an account that is not a card describes nothing
        # and would keep producing a statement for something that has none.
        assert r.json()["settlement_day"] is None
        assert r.json()["statement"] is None


class TestTheSettlementDay:
    def test_it_is_set_and_cleared(self, client, auth_headers):
        h = auth_headers("acct_day")
        a = _account(client, h, "Humo", group="card")
        assert _patch(client, h, a["id"], settlement_day=25).json()["settlement_day"] == 25
        # Omitting it leaves it alone; the flag is what clears it.
        assert _patch(client, h, a["id"], name="Humo card").json()["settlement_day"] == 25
        assert _patch(client, h, a["id"],
                      clear_settlement_day=True).json()["settlement_day"] is None

    def test_a_day_past_28_is_refused(self, client, auth_headers):
        h = auth_headers("acct_day2")
        a = _account(client, h, "Humo", group="card")
        # 29, 30 and 31 do not exist in every month, and a statement that
        # silently skips February is worse than no statement.
        assert _patch(client, h, a["id"], settlement_day=31).status_code == 400


class TestTheCardStatement:
    def test_there_is_none_without_a_day(self, client, auth_headers):
        h = auth_headers("card_none")
        a = _account(client, h, "Humo", group="card")
        assert client.get("/api/finance/accounts", headers=h).json()[0]["statement"] is None

    def test_cash_never_has_one(self, client, auth_headers):
        h = auth_headers("card_cash")
        _account(client, h, "Cash", group="cash")
        assert client.get("/api/finance/accounts", headers=h).json()[0]["statement"] is None

    def test_billed_before_the_cut_is_payable_and_after_it_is_not(self, client, auth_headers):
        h = auth_headers("card_cut")
        today = date.today()
        # A settlement day that has definitely passed this month, so the cut
        # lands in this month and the test does not depend on the date.
        day = max(1, min(28, today.day - 2))
        if today.day <= 3:
            pytest.skip("too early in the month for a passed settlement")
        card = _account(client, h, "Humo", group="card", settlement_day=day)
        food = _category(client, h)
        cut = date(today.year, today.month, day)

        _expense(client, h, card["id"], food["id"], 600000, str(cut - timedelta(days=1)))
        _expense(client, h, card["id"], food["id"], 150000, str(cut + timedelta(days=1)))

        st = client.get("/api/finance/accounts", headers=h).json()[0]["statement"]
        assert st["statement_on"] == str(cut)
        assert st["payable_minor"] == 600000
        assert st["since_minor"] == 150000

    def test_paying_the_card_reduces_what_is_payable(self, client, auth_headers):
        h = auth_headers("card_pay")
        today = date.today()
        if today.day <= 3:
            pytest.skip("too early in the month for a passed settlement")
        day = max(1, min(28, today.day - 2))
        cash = _account(client, h, "Cash", group="cash")
        card = _account(client, h, "Humo", group="card", settlement_day=day)
        food = _category(client, h)
        cut = date(today.year, today.month, day)

        _expense(client, h, card["id"], food["id"], 600000, str(cut - timedelta(days=1)))
        client.post("/api/finance/transactions", headers=h, json={
            "kind": "transfer", "amount_minor": 400000,
            "occurred_on": str(cut + timedelta(days=1)),
            "from_account_id": cash["id"], "to_account_id": card["id"]})

        card_now = [a for a in client.get("/api/finance/accounts", headers=h).json()
                    if a["id"] == card["id"]][0]
        # A screen still demanding the full bill after you have paid most of
        # it is wrong in the direction that makes people pay twice.
        assert card_now["statement"]["payable_minor"] == 200000
        # And the payment is not mistaken for spending.
        assert card_now["statement"]["since_minor"] == 0

    def test_only_what_reached_the_card_pays_it_down(self, client, auth_headers):
        """A fee eaten in transit never touched the card, so it clears nothing.

        Pay 400 000 toward a 600 000 bill through a kiosk that takes 5 000 and
        395 000 lands. Counting the full 400 000 would report the bill as more
        cleared than it is, by money the card never saw."""
        h = auth_headers("card_pay_fee")
        today = date.today()
        if today.day <= 3:
            pytest.skip("too early in the month for a passed settlement")
        day = max(1, min(28, today.day - 2))
        cash = _account(client, h, "Cash", group="cash")
        card = _account(client, h, "Humo", group="card", settlement_day=day)
        food = _category(client, h)
        cut = date(today.year, today.month, day)

        _expense(client, h, card["id"], food["id"], 600000, str(cut - timedelta(days=1)))
        client.post("/api/finance/transactions", headers=h, json={
            "kind": "transfer", "amount_minor": 400000, "fee_minor": 5000,
            "occurred_on": str(cut + timedelta(days=1)),
            "from_account_id": cash["id"], "to_account_id": card["id"]})

        card_now = [a for a in client.get("/api/finance/accounts", headers=h).json()
                    if a["id"] == card["id"]][0]
        assert card_now["statement"]["payable_minor"] == 205000
        assert card_now["statement"]["since_minor"] == 0

    def test_moving_money_off_the_card_owes_only_what_left_it(self, client, auth_headers):
        """The card is the sending side, so the fee is not its cost to carry.

        Draw 100 000 off the card through a kiosk taking 2 000 and 98 000
        reaches the cash. The card is owed 100 000 — the 2 000 was lost from
        the money in flight, not charged to the card a second time."""
        h = auth_headers("card_out_fee")
        today = date.today()
        if today.day <= 3:
            pytest.skip("too early in the month for a passed settlement")
        day = max(1, min(28, today.day - 2))
        cash = _account(client, h, "Cash", group="cash")
        card = _account(client, h, "Humo", group="card", settlement_day=day)
        cut = date(today.year, today.month, day)

        client.post("/api/finance/transactions", headers=h, json={
            "kind": "transfer", "amount_minor": 100000, "fee_minor": 2000,
            "occurred_on": str(cut + timedelta(days=1)),
            "from_account_id": card["id"], "to_account_id": cash["id"]})

        accounts = {a["id"]: a for a in
                    client.get("/api/finance/accounts", headers=h).json()}
        assert accounts[card["id"]]["statement"]["since_minor"] == 100000
        assert accounts[card["id"]]["balance_minor"] == -100000
        assert accounts[cash["id"]]["balance_minor"] == 98000

    def test_spending_since_does_not_cancel_the_bill(self, client, auth_headers):
        h = auth_headers("card_net")
        today = date.today()
        if today.day <= 3:
            pytest.skip("too early in the month for a passed settlement")
        day = max(1, min(28, today.day - 2))
        card = _account(client, h, "Humo", group="card", settlement_day=day)
        food = _category(client, h)
        cut = date(today.year, today.month, day)
        _expense(client, h, card["id"], food["id"], 600000, str(cut - timedelta(days=1)))
        _expense(client, h, card["id"], food["id"], 100000, str(cut + timedelta(days=1)))

        st = client.get("/api/finance/accounts", headers=h).json()[0]["statement"]
        # Netting the two would let this month's groceries cancel last
        # month's bill and report both as settled.
        assert (st["payable_minor"], st["since_minor"]) == (600000, 100000)


class TestTheCutDate:
    @pytest.mark.parametrize("today,day,expected", [
        # The day has passed this month.
        (date(2026, 12, 17), 5, date(2026, 12, 5)),
        # It has not: the last one was in the month before.
        (date(2026, 12, 17), 25, date(2026, 11, 25)),
        # Today IS the day: the statement cuts at its close, so the one that
        # has already happened is last month's.
        (date(2026, 12, 25), 25, date(2026, 11, 25)),
        # Across a year boundary.
        (date(2027, 1, 3), 25, date(2026, 12, 25)),
        # February, which is why the day is capped at 28.
        (date(2026, 3, 1), 28, date(2026, 2, 28)),
    ])
    def test_the_last_settlement_that_has_happened(self, today, day, expected):
        from services import finance_service
        assert finance_service.last_settlement_date(day, today) == expected
