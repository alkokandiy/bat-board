"""Phase 40 — everything recorded can be corrected.

416 rows came in from an export and not one of them could be changed. Nor
could a category be merged with another. The only edit the ledger offered
was deletion, which is not an edit: it throws the record away, takes the
receipt photo with it, and loses the import key — so the next import of the
same file quietly puts the old version back.

The rule that shapes most of this is the owner's, from 2026-12-03: **a
record keeps the name of its category for ever.** It is why a used category
is archived rather than deleted, and why merging moves the records' pointer
rather than copying a name onto each one.

Figures here are invented. No real ledger belongs in this repository.
"""


def _acc(client, h, name="Cash", currency="UZS", group="cash"):
    r = client.post("/api/finance/accounts", headers=h, json={
        "name": name, "group": group, "currency": currency})
    assert r.status_code == 201, r.text
    return r.json()


def _cat(client, h, name, kind="expense", **extra):
    body = {"name": name, "kind": kind}
    body.update(extra)
    r = client.post("/api/finance/categories", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _txn(client, h, **body):
    body.setdefault("kind", "expense")
    body.setdefault("amount_minor", 600000)
    body.setdefault("occurred_on", "2026-12-05")
    r = client.post("/api/finance/transactions", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _patch(client, h, txn_id, **body):
    return client.patch(f"/api/finance/transactions/{txn_id}", headers=h, json=body)


def _ledger(client, h):
    return client.get("/api/finance/ledger?start=2026-12-01&end=2026-12-31",
                      headers=h).json()["transactions"]


# --- the correction he actually needed -------------------------------------


class TestCorrectingARecord:
    def test_the_clothes_can_be_moved_out_of_food(self, client, auth_headers):
        """The one from the screenshots. Logged as clothes, filed under Food,
        and nothing could move it."""
        h = auth_headers("fix_cat")
        acc = _acc(client, h)
        food = _cat(client, h, "Food")
        clothes = _cat(client, h, "Clothes")
        txn = _txn(client, h, from_account_id=acc["id"], category_id=food["id"],
                   note="shapka va sharif")

        r = _patch(client, h, txn["id"], category_id=clothes["id"])
        assert r.status_code == 200
        assert r.json()["category_name"] == "Clothes"

    def test_a_mistyped_amount_can_be_put_right(self, client, auth_headers):
        h = auth_headers("fix_amount")
        acc = _acc(client, h)
        txn = _txn(client, h, from_account_id=acc["id"], amount_minor=600000)
        r = _patch(client, h, txn["id"], amount_minor=800000)
        assert r.status_code == 200 and r.json()["amount_minor"] == 800000

    def test_a_date_a_day_out_can_be_moved(self, client, auth_headers):
        h = auth_headers("fix_date")
        acc = _acc(client, h)
        txn = _txn(client, h, from_account_id=acc["id"])
        assert _patch(client, h, txn["id"],
                      occurred_on="2026-12-04").json()["occurred_on"] == "2026-12-04"

    def test_what_is_not_sent_is_not_touched(self, client, auth_headers):
        """A correction is a patch, not a retype. Everything the person did
        not mention has to survive it untouched."""
        h = auth_headers("fix_partial")
        acc = _acc(client, h)
        cat = _cat(client, h, "Food")
        txn = _txn(client, h, from_account_id=acc["id"], category_id=cat["id"],
                   note="Lunch", description="at the canteen")

        after = _patch(client, h, txn["id"], amount_minor=700000).json()
        assert after["note"] == "Lunch"
        assert after["description"] == "at the canteen"
        assert after["category_id"] == cat["id"]
        assert after["occurred_on"] == "2026-12-05"

    def test_a_category_can_be_cleared_outright(self, client, auth_headers):
        """An explicit null means something here, and has to be told apart
        from a field that was simply not sent."""
        h = auth_headers("fix_clear")
        acc = _acc(client, h)
        cat = _cat(client, h, "Food")
        txn = _txn(client, h, from_account_id=acc["id"], category_id=cat["id"])
        assert _patch(client, h, txn["id"],
                      category_id=None).json()["category_id"] is None


class TestTheInvariantHolds:
    def test_turning_an_expense_into_a_transfer_rearranges_it_properly(self, client, auth_headers):
        """Paying a card off is a transfer, not an expense. The change moves
        the account fields AND drops the category, because `resolve_posting`
        judges the row as a whole rather than field by field."""
        h = auth_headers("fix_kind")
        cash = _acc(client, h)
        card = _acc(client, h, "Humo", group="card")
        cat = _cat(client, h, "Food")
        txn = _txn(client, h, from_account_id=cash["id"], category_id=cat["id"])

        r = _patch(client, h, txn["id"], kind="transfer",
                   to_account_id=card["id"], category_id=None)
        assert r.status_code == 200, r.text
        after = r.json()
        assert after["kind"] == "transfer"
        assert after["from_account_id"] == cash["id"]
        assert after["to_account_id"] == card["id"]
        assert after["category_id"] is None

    def test_a_half_applied_change_is_refused_rather_than_stored(self, client, auth_headers):
        """A transfer with a category is a shape no writer could create, so
        no editor may leave one behind either."""
        h = auth_headers("fix_bad_shape")
        cash = _acc(client, h)
        card = _acc(client, h, "Humo", group="card")
        cat = _cat(client, h, "Food")
        txn = _txn(client, h, from_account_id=cash["id"], category_id=cat["id"])

        r = _patch(client, h, txn["id"], kind="transfer", to_account_id=card["id"])
        assert r.status_code == 400
        assert "category" in r.json()["detail"]
        assert _ledger(client, h)[0]["kind"] == "expense", "the row was left alone"

    def test_an_income_category_cannot_be_put_on_an_expense(self, client, auth_headers):
        h = auth_headers("fix_wrong_tree")
        acc = _acc(client, h)
        wage = _cat(client, h, "Salary", kind="income")
        txn = _txn(client, h, from_account_id=acc["id"])
        assert _patch(client, h, txn["id"], category_id=wage["id"]).status_code == 400

    def test_a_negative_amount_is_refused(self, client, auth_headers):
        """Sign is carried by the kind. A negative expense reads as income in
        every total that sums the column."""
        h = auth_headers("fix_negative")
        acc = _acc(client, h)
        txn = _txn(client, h, from_account_id=acc["id"])
        assert _patch(client, h, txn["id"], amount_minor=-500).status_code == 400
        assert _patch(client, h, txn["id"], amount_minor=0).status_code == 400

    def test_moving_a_record_to_another_currency_relabels_the_amount(self, client, auth_headers):
        """The currency comes from the account the money ends up moving in,
        never from the row it used to be on. Carrying the old one over would
        relabel a som figure as dollars."""
        h = auth_headers("fix_currency")
        som = _acc(client, h)
        usd = _acc(client, h, "Payoneer", currency="USD")
        txn = _txn(client, h, from_account_id=som["id"])
        assert txn["currency"] == "UZS"
        assert _patch(client, h, txn["id"],
                      from_account_id=usd["id"]).json()["currency"] == "USD"

    def test_another_persons_record_cannot_be_corrected(self, client, auth_headers):
        mine = auth_headers("fix_mine")
        theirs = auth_headers("fix_theirs")
        acc = _acc(client, theirs)
        txn = _txn(client, theirs, from_account_id=acc["id"])
        assert _patch(client, mine, txn["id"], amount_minor=1).status_code == 400


class TestAnImportedRowIsNotASecondClass:
    def test_a_corrected_import_keeps_its_key_so_the_file_cannot_undo_it(self, client, auth_headers):
        """The silent revert this exists to prevent: correct an imported row,
        import the same file again, and get the file's version back. The
        person's correction beats the file — that is the only defensible
        order, and it holds because the key is left alone."""
        from database import SessionLocal
        import models
        from services import finance_service

        h = auth_headers("fix_import")
        acc = _acc(client, h)
        txn = _txn(client, h, from_account_id=acc["id"], note="Bus")

        db = SessionLocal()
        try:
            row = db.get(models.FinanceTransaction, txn["id"])
            row.import_key = "a-key-from-the-file"
            db.commit()
            user = db.get(models.BatAccount, row.owner_id)

            finance_service.update_transaction(
                db, user, row.id, amount_minor=800000, note="Bus, corrected")
            db.refresh(row)
            assert row.import_key == "a-key-from-the-file"
            assert row.amount_minor == 800000
        finally:
            db.close()


class TestTheTag:
    def test_a_tag_can_be_recorded_and_corrected(self, client, auth_headers):
        """Money Manager exports one and the importer used to drop it, which
        made a re-import lossy in a way nothing else was."""
        h = auth_headers("fix_tag")
        acc = _acc(client, h)
        txn = _txn(client, h, from_account_id=acc["id"], tag="work")
        assert txn["tag"] == "work"
        assert _patch(client, h, txn["id"], tag="personal").json()["tag"] == "personal"
        assert _patch(client, h, txn["id"], tag="").json()["tag"] is None


class TestWhatCountsAsUsed:
    def test_a_parent_is_in_use_when_its_CHILDREN_hold_the_records(self, client, auth_headers):
        """Food itself may have nothing filed directly under it while Lunch
        has a year of it. Putting the parent away takes the children with it,
        so asking only about the parent would offer to delete a heading with
        all of that underneath — and every one of those records would lose
        the name it reads."""
        h = auth_headers("used_via_kids")
        acc = _acc(client, h)
        food = _cat(client, h, "Food")
        lunch = _cat(client, h, "Lunch", parent_id=food["id"])
        _txn(client, h, from_account_id=acc["id"], category_id=lunch["id"])

        r = client.delete(f"/api/finance/categories/{food['id']}", headers=h)
        assert r.json() == {"outcome": "archived", "transactions": 1, "name": "Food"}

        # Still there, still readable by the record that points at it.
        assert _ledger(client, h)[0]["category_name"] == "Lunch"
        assert _ledger(client, h)[0]["parent_category_name"] == "Food"

    def test_an_empty_branch_goes_altogether(self, client, auth_headers):
        """Children go with it. They are unused too, and leaving them behind
        orphans them under a parent that is no longer there."""
        h = auth_headers("unused_branch")
        food = _cat(client, h, "Food")
        _cat(client, h, "Lunch", parent_id=food["id"])
        r = client.delete(f"/api/finance/categories/{food['id']}", headers=h)
        assert r.json()["outcome"] == "deleted"
        assert client.get("/api/finance/categories", headers=h).json() == []


# --- merging, which is how a used category is actually got rid of ----------


class TestMerging:
    def _merge(self, client, h, source, target):
        return client.post(f"/api/finance/categories/{source}/merge",
                           headers=h, json={"into_id": target})

    def test_the_records_move_and_the_empty_one_goes(self, client, auth_headers):
        """The import arrived with Other in both trees and an Unknown besides.
        Archiving only hides that; the records still read three words for the
        same nothing."""
        h = auth_headers("merge_basic")
        acc = _acc(client, h)
        unknown = _cat(client, h, "Unknown")
        other = _cat(client, h, "Other")
        _txn(client, h, from_account_id=acc["id"], category_id=unknown["id"])

        r = self._merge(client, h, unknown["id"], other["id"])
        assert r.status_code == 200, r.text
        assert _ledger(client, h)[0]["category_name"] == "Other"
        names = [c["name"] for c in
                 client.get("/api/finance/categories", headers=h).json()]
        assert names == ["Other"]

    def test_merging_is_what_lets_a_used_category_be_got_rid_of(self, client, auth_headers):
        """Deleting one in use archives it, on purpose. Emptying it first is
        the honest route to actually removing it."""
        h = auth_headers("merge_then_delete")
        acc = _acc(client, h)
        unknown = _cat(client, h, "Unknown")
        other = _cat(client, h, "Other")
        _txn(client, h, from_account_id=acc["id"], category_id=unknown["id"])

        assert client.delete(f"/api/finance/categories/{unknown['id']}",
                             headers=h).json()["outcome"] == "archived"
        client.patch(f"/api/finance/categories/{unknown['id']}", headers=h,
                     json={"archived": False})
        self._merge(client, h, unknown["id"], other["id"])
        assert client.get(f"/api/finance/categories", headers=h).json()[0]["name"] == "Other"

    def test_subcategories_come_with_it(self, client, auth_headers):
        h = auth_headers("merge_kids")
        food = _cat(client, h, "Food")
        _cat(client, h, "Lunch", parent_id=food["id"])
        meals = _cat(client, h, "Meals")

        assert self._merge(client, h, food["id"], meals["id"]).status_code == 200
        rows = client.get("/api/finance/categories", headers=h).json()
        lunch = next(c for c in rows if c["name"] == "Lunch")
        assert lunch["parent_id"] == meals["id"]

    def test_a_parent_with_children_cannot_be_folded_under_a_subcategory(self, client, auth_headers):
        """One level deep. The children would land at a second level."""
        h = auth_headers("merge_depth")
        food = _cat(client, h, "Food")
        _cat(client, h, "Lunch", parent_id=food["id"])
        shopping = _cat(client, h, "Shopping")
        clothes = _cat(client, h, "Clothes", parent_id=shopping["id"])

        r = self._merge(client, h, food["id"], clothes["id"])
        assert r.status_code == 400
        assert "top-level" in r.json()["detail"]

    def test_income_and_spending_are_not_merged_into_each_other(self, client, auth_headers):
        """Two separate trees. Folding a wage into groceries would put it on
        the wrong side of every total."""
        h = auth_headers("merge_trees")
        food = _cat(client, h, "Food")
        wage = _cat(client, h, "Salary", kind="income")
        assert self._merge(client, h, wage["id"], food["id"]).status_code == 400

    def test_a_category_is_not_merged_into_itself(self, client, auth_headers):
        h = auth_headers("merge_self")
        food = _cat(client, h, "Food")
        assert self._merge(client, h, food["id"], food["id"]).status_code == 400

    def test_another_persons_category_is_not_a_merge_target(self, client, auth_headers):
        mine = auth_headers("merge_mine")
        theirs = auth_headers("merge_theirs")
        ours = _cat(client, mine, "Food")
        hidden = _cat(client, theirs, "Vault")
        assert self._merge(client, mine, ours["id"], hidden["id"]).status_code == 400
