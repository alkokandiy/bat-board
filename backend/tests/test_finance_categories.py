"""Shaping the category tree: renaming, moving, putting away, and the starter set.

The rule the owner set, and the one most of these defend: **a record keeps
the name of its category for ever.** Renaming reaches every past record;
deleting never removes the name from one. A ledger that forgets what a past
expense was for is not a ledger.

Figures here are invented. No real ledger belongs in this repository.
"""


def _cat(client, h, name, kind="expense", **extra):
    body = {"name": name, "kind": kind}
    body.update(extra)
    r = client.post("/api/finance/categories", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _account(client, h):
    return client.post("/api/finance/accounts", headers=h, json={
        "name": "Cash", "group": "cash", "currency": "UZS"}).json()


def _spend(client, h, account_id, category_id, amount=1000):
    r = client.post("/api/finance/transactions", headers=h, json={
        "kind": "expense", "amount_minor": amount, "occurred_on": "2026-11-18",
        "from_account_id": account_id, "category_id": category_id})
    assert r.status_code == 201, r.text
    return r.json()


def _ledger(client, h):
    return client.get("/api/finance/ledger?start=2026-11-01&end=2026-11-30",
                      headers=h).json()["transactions"]


class TestRenaming:
    def test_a_rename_reaches_every_past_record(self, client, auth_headers):
        """Eram to Eramm: the records already said Eram, and now they say Eramm.
        Nothing is swept, because a record points at the category by id."""
        h = auth_headers("cat_rename")
        acc = _account(client, h)
        cat = _cat(client, h, "Eram")
        _spend(client, h, acc["id"], cat["id"])
        assert _ledger(client, h)[0]["category_name"] == "Eram"

        r = client.patch(f"/api/finance/categories/{cat['id']}", headers=h,
                         json={"name": "Eramm"})
        assert r.status_code == 200 and r.json()["name"] == "Eramm"
        assert _ledger(client, h)[0]["category_name"] == "Eramm"

    def test_a_subcategory_rename_reaches_its_records_too(self, client, auth_headers):
        h = auth_headers("cat_rename_sub")
        acc = _account(client, h)
        food = _cat(client, h, "Food")
        lunch = _cat(client, h, "Lunch", parent_id=food["id"])
        _spend(client, h, acc["id"], lunch["id"])

        client.patch(f"/api/finance/categories/{lunch['id']}", headers=h,
                     json={"name": "Midday"})
        row = _ledger(client, h)[0]
        assert row["category_name"] == "Midday"
        assert row["parent_category_name"] == "Food"

    def test_an_empty_name_is_refused_rather_than_saved(self, client, auth_headers):
        h = auth_headers("cat_blank")
        cat = _cat(client, h, "Food")
        r = client.patch(f"/api/finance/categories/{cat['id']}", headers=h,
                         json={"name": "   "})
        assert r.status_code == 400
        assert client.get("/api/finance/categories", headers=h).json()[0]["name"] == "Food"


class TestTheEmoji:
    def test_an_emoji_can_be_set_and_changed(self, client, auth_headers):
        h = auth_headers("cat_icon")
        cat = _cat(client, h, "Food", icon="🍜")
        r = client.patch(f"/api/finance/categories/{cat['id']}", headers=h,
                         json={"icon": "🍛"})
        assert r.json()["icon"] == "🍛"

    def test_an_emoji_can_be_cleared(self, client, auth_headers):
        """Explicit null means remove it, which is why the field is not simply
        skipped when it arrives as None."""
        h = auth_headers("cat_icon_clear")
        cat = _cat(client, h, "Food", icon="🍜")
        r = client.patch(f"/api/finance/categories/{cat['id']}", headers=h,
                         json={"icon": None})
        assert r.json()["icon"] is None

    def test_leaving_the_emoji_out_does_not_wipe_it(self, client, auth_headers):
        h = auth_headers("cat_icon_keep")
        cat = _cat(client, h, "Food", icon="🍜")
        r = client.patch(f"/api/finance/categories/{cat['id']}", headers=h,
                         json={"name": "Meals"})
        assert r.json()["icon"] == "🍜"


class TestMoving:
    def test_a_top_level_category_can_become_a_subcategory(self, client, auth_headers):
        h = auth_headers("cat_move_in")
        food = _cat(client, h, "Food")
        coffee = _cat(client, h, "Coffee")
        r = client.patch(f"/api/finance/categories/{coffee['id']}", headers=h,
                         json={"parent_id": food["id"]})
        assert r.status_code == 200 and r.json()["parent_id"] == food["id"]

    def test_a_subcategory_can_be_lifted_back_up(self, client, auth_headers):
        h = auth_headers("cat_move_out")
        food = _cat(client, h, "Food")
        lunch = _cat(client, h, "Lunch", parent_id=food["id"])
        r = client.patch(f"/api/finance/categories/{lunch['id']}", headers=h,
                         json={"parent_id": None})
        assert r.status_code == 200 and r.json()["parent_id"] is None

    def test_a_category_cannot_be_put_under_itself(self, client, auth_headers):
        h = auth_headers("cat_self")
        food = _cat(client, h, "Food")
        r = client.patch(f"/api/finance/categories/{food['id']}", headers=h,
                         json={"parent_id": food["id"]})
        assert r.status_code == 400

    def test_a_parent_with_children_cannot_become_a_child(self, client, auth_headers):
        """It would take its own children to a second level, and the tree is one."""
        h = auth_headers("cat_depth")
        food = _cat(client, h, "Food")
        _cat(client, h, "Lunch", parent_id=food["id"])
        shopping = _cat(client, h, "Shopping")
        r = client.patch(f"/api/finance/categories/{food['id']}", headers=h,
                         json={"parent_id": shopping["id"]})
        assert r.status_code == 400
        assert "subcategories out first" in r.json()["detail"]

    def test_it_cannot_be_moved_under_a_subcategory(self, client, auth_headers):
        h = auth_headers("cat_deep2")
        food = _cat(client, h, "Food")
        lunch = _cat(client, h, "Lunch", parent_id=food["id"])
        coffee = _cat(client, h, "Coffee")
        r = client.patch(f"/api/finance/categories/{coffee['id']}", headers=h,
                         json={"parent_id": lunch["id"]})
        assert r.status_code == 400

    def test_income_and_expense_trees_do_not_mix(self, client, auth_headers):
        h = auth_headers("cat_kind")
        salary = _cat(client, h, "Salary", kind="income")
        food = _cat(client, h, "Food")
        r = client.patch(f"/api/finance/categories/{food['id']}", headers=h,
                         json={"parent_id": salary["id"]})
        assert r.status_code == 400


class TestPuttingOneAway:
    def test_an_unused_one_is_genuinely_deleted(self, client, auth_headers):
        """A typo nobody ever filed anything under should not clutter the
        list until the end of time. Nothing points at it, so nothing loses a
        name when it goes."""
        h = auth_headers("cat_del")
        cat = _cat(client, h, "Eram")
        r = client.delete(f"/api/finance/categories/{cat['id']}", headers=h)
        assert r.status_code == 200
        assert r.json()["outcome"] == "deleted"

        names = [c["name"] for c in
                 client.get("/api/finance/categories", headers=h).json()]
        assert "Eram" not in names
        # Really gone, not hidden: it cannot be brought back.
        assert client.patch(f"/api/finance/categories/{cat['id']}", headers=h,
                            json={"archived": False}).status_code == 400

    def test_one_in_use_is_put_away_and_says_so(self, client, auth_headers):
        """The other half of the same button. One word that quietly means two
        things is how somebody ends up believing a category with a year of
        spending under it has been removed."""
        h = auth_headers("cat_del_used")
        acc = _account(client, h)
        cat = _cat(client, h, "Eram")
        _spend(client, h, acc["id"], cat["id"])

        r = client.delete(f"/api/finance/categories/{cat['id']}", headers=h)
        assert r.status_code == 200
        assert r.json() == {"outcome": "archived", "transactions": 1, "name": "Eram"}
        assert "Eram" not in [c["name"] for c in
                              client.get("/api/finance/categories", headers=h).json()]

    def test_a_record_keeps_the_name_after_the_category_is_deleted(self, client, auth_headers):
        """The owner's rule, stated plainly: records hold their category name
        no matter what. Removing the row would blank what a past expense was
        for, and that is not recoverable from anywhere."""
        h = auth_headers("cat_del_keep")
        acc = _account(client, h)
        cat = _cat(client, h, "Eram", icon="💎")
        _spend(client, h, acc["id"], cat["id"])
        client.delete(f"/api/finance/categories/{cat['id']}", headers=h)

        row = _ledger(client, h)[0]
        assert row["category_name"] == "Eram"
        assert row["category_icon"] == "💎"

    def test_a_deleted_category_still_appears_in_the_report(self, client, auth_headers):
        h = auth_headers("cat_del_report")
        acc = _account(client, h)
        cat = _cat(client, h, "Eram")
        _spend(client, h, acc["id"], cat["id"], 5000)
        client.delete(f"/api/finance/categories/{cat['id']}", headers=h)

        out = client.get("/api/finance/report?start=2026-11-01&end=2026-11-30",
                         headers=h).json()["expense"]
        assert [c["name"] for c in out["categories"]] == ["Eram"]
        assert out["total_minor"] == 5000

    def test_putting_a_parent_away_takes_its_children(self, client, auth_headers):
        """Otherwise they sit on screen under a heading that is no longer there."""
        h = auth_headers("cat_del_kids")
        food = _cat(client, h, "Food")
        _cat(client, h, "Lunch", parent_id=food["id"])
        client.delete(f"/api/finance/categories/{food['id']}", headers=h)
        names = [c["name"] for c in
                 client.get("/api/finance/categories", headers=h).json()]
        assert names == []

    def test_one_can_be_brought_back(self, client, auth_headers):
        h = auth_headers("cat_unarchive")
        acc = _account(client, h)
        cat = _cat(client, h, "Food")
        # In use, so putting it away archives rather than deletes — which is
        # the only case where bringing it back means anything.
        _spend(client, h, acc["id"], cat["id"])
        client.delete(f"/api/finance/categories/{cat['id']}", headers=h)
        r = client.patch(f"/api/finance/categories/{cat['id']}", headers=h,
                         json={"archived": False})
        assert r.status_code == 200
        assert [c["name"] for c in
                client.get("/api/finance/categories", headers=h).json()] == ["Food"]

    def test_deleting_one_that_is_not_there_is_a_404(self, client, auth_headers):
        h = auth_headers("cat_del_404")
        assert client.delete("/api/finance/categories/987654", headers=h).status_code == 404


class TestTheStarterSet:
    def test_it_plants_a_usable_tree(self, client, auth_headers):
        h = auth_headers("cat_seed")
        r = client.post("/api/finance/categories/defaults", headers=h)
        assert r.status_code == 200
        cats = r.json()
        names = {c["name"] for c in cats}
        # The complaint that prompted this: a meal had nowhere to go.
        assert {"Breakfast", "Lunch", "Dinner"} <= names
        assert {"Food", "Transport", "Home", "Salary"} <= names

    def test_every_line_has_an_emoji(self, client, auth_headers):
        h = auth_headers("cat_seed_icons")
        cats = client.post("/api/finance/categories/defaults", headers=h).json()
        assert all(c["icon"] for c in cats)

    def test_the_tree_is_one_level_deep(self, client, auth_headers):
        h = auth_headers("cat_seed_depth")
        cats = client.post("/api/finance/categories/defaults", headers=h).json()
        by_id = {c["id"]: c for c in cats}
        for c in cats:
            if c["parent_id"]:
                assert by_id[c["parent_id"]]["parent_id"] is None

    def test_a_subcategory_matches_its_parents_kind(self, client, auth_headers):
        h = auth_headers("cat_seed_kind")
        cats = client.post("/api/finance/categories/defaults", headers=h).json()
        by_id = {c["id"]: c for c in cats}
        for c in cats:
            if c["parent_id"]:
                assert c["kind"] == by_id[c["parent_id"]]["kind"]

    def test_planting_twice_adds_nothing(self, client, auth_headers):
        h = auth_headers("cat_seed_twice")
        first = client.post("/api/finance/categories/defaults", headers=h).json()
        second = client.post("/api/finance/categories/defaults", headers=h).json()
        assert len(first) == len(second)

    def test_it_fills_the_gaps_beside_what_an_import_brought(self, client, auth_headers):
        """Someone arriving from another app has a Food already. They should
        end up with one Food that has meals under it, not two Foods."""
        h = auth_headers("cat_seed_merge")
        mine = _cat(client, h, "food", icon="🥘")
        cats = client.post("/api/finance/categories/defaults", headers=h).json()
        foods = [c for c in cats if c["name"].lower() == "food"]
        assert len(foods) == 1
        assert foods[0]["id"] == mine["id"]
        assert foods[0]["icon"] == "🥘"          # theirs is not overwritten
        lunch = next(c for c in cats if c["name"] == "Lunch")
        assert lunch["parent_id"] == mine["id"]

    def test_it_does_not_disturb_what_is_already_recorded(self, client, auth_headers):
        h = auth_headers("cat_seed_safe")
        acc = _account(client, h)
        cat = _cat(client, h, "Eram")
        _spend(client, h, acc["id"], cat["id"], 7700)
        client.post("/api/finance/categories/defaults", headers=h)
        row = _ledger(client, h)[0]
        assert row["category_name"] == "Eram" and row["amount_minor"] == 7700


class TestOwnership:
    def test_one_person_cannot_rename_anothers_category(self, client, auth_headers):
        h1, h2 = auth_headers("cat_own1"), auth_headers("cat_own2")
        cat = _cat(client, h1, "Food")
        r = client.patch(f"/api/finance/categories/{cat['id']}", headers=h2,
                         json={"name": "Stolen"})
        assert r.status_code == 400
        assert client.get("/api/finance/categories", headers=h1).json()[0]["name"] == "Food"

    def test_one_person_cannot_delete_anothers_category(self, client, auth_headers):
        h1, h2 = auth_headers("cat_own3"), auth_headers("cat_own4")
        cat = _cat(client, h1, "Food")
        assert client.delete(f"/api/finance/categories/{cat['id']}",
                             headers=h2).status_code == 404
        assert client.get("/api/finance/categories", headers=h1).json()[0]["name"] == "Food"

    def test_a_category_cannot_be_moved_under_another_persons(self, client, auth_headers):
        h1, h2 = auth_headers("cat_own5"), auth_headers("cat_own6")
        theirs = _cat(client, h1, "Food")
        mine = _cat(client, h2, "Coffee")
        r = client.patch(f"/api/finance/categories/{mine['id']}", headers=h2,
                         json={"parent_id": theirs["id"]})
        assert r.status_code == 400
