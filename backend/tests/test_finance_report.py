"""Where the money went: the breakdown, the drill-down and the trend.

The bar here is that the report never argues with the ledger. A share that
does not sum, a subcategory counted twice, or spending quietly folded into an
anonymous "other" are each worse than no report at all — they teach the person
to disbelieve a number that is in fact correct.

Figures throughout are invented. No real ledger belongs in this repository.
"""

from datetime import date


def _setup(client, h):
    cash = client.post("/api/finance/accounts", headers=h, json={
        "name": "Cash", "group": "cash", "currency": "UZS"}).json()
    food = client.post("/api/finance/categories", headers=h, json={
        "name": "Food", "kind": "expense", "icon": "🍜"}).json()
    lunch = client.post("/api/finance/categories", headers=h, json={
        "name": "Lunch", "kind": "expense", "parent_id": food["id"]}).json()
    dinner = client.post("/api/finance/categories", headers=h, json={
        "name": "Dinner", "kind": "expense", "parent_id": food["id"]}).json()
    tech = client.post("/api/finance/categories", headers=h, json={
        "name": "Tech", "kind": "expense", "icon": "💻"}).json()
    salary = client.post("/api/finance/categories", headers=h, json={
        "name": "Salary", "kind": "income"}).json()
    return cash, food, lunch, dinner, tech, salary


def _spend(client, h, account, category, amount, day="2026-11-18"):
    r = client.post("/api/finance/transactions", headers=h, json={
        "kind": "expense", "amount_minor": amount, "occurred_on": day,
        "from_account_id": account, "category_id": category})
    assert r.status_code == 201, r.text
    return r.json()


def _earn(client, h, account, category, amount, day="2026-11-05"):
    r = client.post("/api/finance/transactions", headers=h, json={
        "kind": "income", "amount_minor": amount, "occurred_on": day,
        "to_account_id": account, "category_id": category})
    assert r.status_code == 201, r.text
    return r.json()


def _report(client, h, start="2026-11-01", end="2026-11-30", months=3):
    r = client.get(f"/api/finance/report?start={start}&end={end}&months={months}",
                   headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _line(report, name):
    return next(c for c in report["categories"] if c["name"] == name)


class TestTheBreakdown:
    def test_it_ranks_categories_by_what_was_spent(self, client, auth_headers):
        h = auth_headers("rep_rank")
        cash, food, _, _, tech, _ = _setup(client, h)
        _spend(client, h, cash["id"], tech["id"], 1000)
        _spend(client, h, cash["id"], food["id"], 3000)
        out = _report(client, h)["expense"]
        assert [c["name"] for c in out["categories"]] == ["Food", "Tech"]

    def test_the_shares_sum_to_the_whole(self, client, auth_headers):
        """A breakdown whose percentages do not add up is not believed again."""
        h = auth_headers("rep_share")
        cash, food, _, _, tech, _ = _setup(client, h)
        _spend(client, h, cash["id"], food["id"], 7500)
        _spend(client, h, cash["id"], tech["id"], 2500)
        out = _report(client, h)["expense"]
        assert out["total_minor"] == 10000
        assert _line(out, "Food")["share"] == 75.0
        assert _line(out, "Tech")["share"] == 25.0
        assert round(sum(c["share"] for c in out["categories"]), 1) == 100.0

    def test_a_share_that_does_not_divide_evenly_is_still_exact(self, client, auth_headers):
        """A third is 33.3% of the window's own total, not of some neighbouring
        figure. The whole point of the percentage is that it is checkable."""
        h = auth_headers("rep_third")
        cash, food, _, _, tech, _ = _setup(client, h)
        _spend(client, h, cash["id"], food["id"], 200)
        _spend(client, h, cash["id"], tech["id"], 100)
        out = _report(client, h)["expense"]
        assert out["total_minor"] == 300
        assert _line(out, "Food")["share"] == 66.7
        assert _line(out, "Tech")["share"] == 33.3

    def test_the_total_reconciles_with_the_header(self, client, auth_headers):
        """The report and the ledger's three figures are the same spending."""
        h = auth_headers("rep_recon")
        cash, food, lunch, _, tech, _ = _setup(client, h)
        _spend(client, h, cash["id"], lunch["id"], 1200)
        _spend(client, h, cash["id"], tech["id"], 4400)
        _spend(client, h, cash["id"], None, 900)
        ledger = client.get("/api/finance/ledger?start=2026-11-01&end=2026-11-30",
                            headers=h).json()
        out = _report(client, h)["expense"]
        assert out["total_minor"] == ledger["totals"]["expense_minor"] == 6500

    def test_a_transfer_is_in_no_breakdown(self, client, auth_headers):
        h = auth_headers("rep_xfer")
        cash, food, _, _, _, _ = _setup(client, h)
        card = client.post("/api/finance/accounts", headers=h, json={
            "name": "Card", "group": "card", "currency": "UZS"}).json()
        _spend(client, h, cash["id"], food["id"], 1000)
        client.post("/api/finance/transactions", headers=h, json={
            "kind": "transfer", "amount_minor": 50000, "occurred_on": "2026-11-18",
            "from_account_id": cash["id"], "to_account_id": card["id"]})
        out = _report(client, h)["expense"]
        assert out["total_minor"] == 1000

    def test_income_is_broken_down_separately_from_expense(self, client, auth_headers):
        h = auth_headers("rep_both")
        cash, food, _, _, _, salary = _setup(client, h)
        _spend(client, h, cash["id"], food["id"], 2000)
        _earn(client, h, cash["id"], salary["id"], 90000)
        out = _report(client, h)
        assert out["expense"]["total_minor"] == 2000
        assert out["income"]["total_minor"] == 90000
        assert [c["name"] for c in out["income"]["categories"]] == ["Salary"]

    def test_only_the_window_counts(self, client, auth_headers):
        h = auth_headers("rep_window")
        cash, food, _, _, _, _ = _setup(client, h)
        _spend(client, h, cash["id"], food["id"], 1000, day="2026-11-18")
        _spend(client, h, cash["id"], food["id"], 9999, day="2026-10-18")
        out = _report(client, h)["expense"]
        assert out["total_minor"] == 1000

    def test_an_empty_window_reports_zero_rather_than_failing(self, client, auth_headers):
        h = auth_headers("rep_empty")
        _setup(client, h)
        out = _report(client, h)["expense"]
        assert out["total_minor"] == 0 and out["categories"] == []


class TestUnlabelledSpending:
    def test_spending_with_no_category_is_named_not_hidden(self, client, auth_headers):
        """Folding it anonymously into a total is how a breakdown starts lying."""
        h = auth_headers("rep_uncat")
        cash, food, _, _, _, _ = _setup(client, h)
        _spend(client, h, cash["id"], food["id"], 6000)
        _spend(client, h, cash["id"], None, 4000)
        out = _report(client, h)["expense"]
        row = _line(out, "Uncategorised")
        assert row["category_id"] is None
        assert row["amount_minor"] == 4000 and row["share"] == 40.0


class TestTheDrillDown:
    def test_a_parent_carries_its_subcategories_total(self, client, auth_headers):
        h = auth_headers("rep_parent")
        cash, food, lunch, dinner, _, _ = _setup(client, h)
        _spend(client, h, cash["id"], lunch["id"], 1500)
        _spend(client, h, cash["id"], dinner["id"], 2500)
        out = _report(client, h)["expense"]
        row = _line(out, "Food")
        assert row["amount_minor"] == 4000
        assert row["count"] == 2
        assert [c["name"] for c in row["children"]] == ["Dinner", "Lunch"]
        assert [c["amount_minor"] for c in row["children"]] == [2500, 1500]

    def test_a_subcategory_is_not_a_top_level_line_of_its_own(self, client, auth_headers):
        """Counted once in the parent and once beside it would double the month."""
        h = auth_headers("rep_nodupe")
        cash, _, lunch, _, _, _ = _setup(client, h)
        _spend(client, h, cash["id"], lunch["id"], 3000)
        out = _report(client, h)["expense"]
        assert [c["name"] for c in out["categories"]] == ["Food"]
        assert out["total_minor"] == 3000
        assert sum(c["amount_minor"] for c in out["categories"]) == 3000

    def test_the_parents_own_rows_appear_beside_its_children(self, client, auth_headers):
        """Otherwise the children do not add up to the parent and nobody knows why."""
        h = auth_headers("rep_direct")
        cash, food, lunch, _, _, _ = _setup(client, h)
        _spend(client, h, cash["id"], food["id"], 1000)
        _spend(client, h, cash["id"], lunch["id"], 3000)
        row = _line(_report(client, h)["expense"], "Food")
        assert row["amount_minor"] == 4000
        kids = {c["name"]: c["amount_minor"] for c in row["children"]}
        assert kids == {"Lunch": 3000, "Food": 1000}
        assert sum(kids.values()) == row["amount_minor"]

    def test_a_category_with_no_subcategories_lists_none(self, client, auth_headers):
        h = auth_headers("rep_nokids")
        cash, _, _, _, tech, _ = _setup(client, h)
        _spend(client, h, cash["id"], tech["id"], 1000)
        assert _line(_report(client, h)["expense"], "Tech")["children"] == []


class TestTheTrend:
    def test_it_returns_one_point_per_period_oldest_first(self, client, auth_headers):
        h = auth_headers("rep_trend")
        _setup(client, h)
        months = _report(client, h, months=3)["months"]
        assert len(months) == 3
        assert [(m["year"], m["month"]) for m in months] == [
            (2026, 9), (2026, 10), (2026, 11)]

    def test_each_point_agrees_with_that_months_ledger(self, client, auth_headers):
        h = auth_headers("rep_trendfig")
        cash, food, _, _, _, salary = _setup(client, h)
        _spend(client, h, cash["id"], food["id"], 2000, day="2026-10-10")
        _earn(client, h, cash["id"], salary["id"], 5000, day="2026-11-05")
        months = {m["month"]: m for m in _report(client, h, months=3)["months"]}
        assert months[10]["expense_minor"] == 2000 and months[10]["income_minor"] == 0
        assert months[11]["income_minor"] == 5000 and months[11]["net_minor"] == 5000
        assert months[9]["net_minor"] == 0

    def test_it_crosses_a_year_boundary(self, client, auth_headers):
        h = auth_headers("rep_year")
        _setup(client, h)
        months = _report(client, h, start="2026-01-01", end="2026-01-31",
                         months=3)["months"]
        assert [(m["year"], m["month"]) for m in months] == [
            (2025, 11), (2025, 12), (2026, 1)]

    def test_a_payday_month_runs_from_payday(self, client, auth_headers):
        """The strip and the header use one window, or a month means two things."""
        h = auth_headers("rep_payday")
        client.put("/api/finance/settings", headers=h, json={"period_start_day": 25})
        _setup(client, h)
        months = {m["month"]: m for m in _report(client, h, months=2)["months"]}
        assert months[11]["start"] == "2026-10-25"
        assert months[11]["end"] == "2026-11-24"


class TestOwnership:
    def test_a_report_never_sees_another_persons_spending(self, client, auth_headers):
        h1, h2 = auth_headers("rep_own1"), auth_headers("rep_own2")
        cash, food, _, _, _, _ = _setup(client, h1)
        _spend(client, h1, cash["id"], food["id"], 8800)
        _setup(client, h2)
        assert _report(client, h2)["expense"]["total_minor"] == 0

    def test_a_backwards_window_is_refused(self, client, auth_headers):
        h = auth_headers("rep_back")
        r = client.get("/api/finance/report?start=2026-11-30&end=2026-11-01",
                       headers=h)
        assert r.status_code == 400


class TestTheTwoDefinitionsOfAMonth:
    """`period_window` here and `monthWindow` in the browser are one rule.

    If they drift, the trend strip and the header disagree about which rows a
    month contains, and the report starts contradicting the screen it is on.
    These cases are the ones pinned in `frontend/src/__tests__/money.test.js`.
    """

    def _window(self, start_day, year, month):
        import sys
        sys.path.insert(0, "backend") if "backend" not in sys.path else None
        from services import finance_service

        class _User:
            period_start_day = start_day

        return finance_service.period_window(_User(), year, month)

    def test_a_start_day_of_one_is_the_calendar_month(self):
        assert self._window(1, 2026, 11) == (date(2026, 11, 1), date(2026, 11, 30))

    def test_it_runs_from_payday_to_the_day_before_the_next(self):
        assert self._window(25, 2026, 11) == (date(2026, 10, 25), date(2026, 11, 24))

    def test_it_crosses_a_year_boundary(self):
        assert self._window(25, 2026, 1) == (date(2025, 12, 25), date(2026, 1, 24))

    def test_february_does_not_overflow(self):
        """A start day the month does not have would be an invalid date."""
        assert self._window(28, 2026, 3) == (date(2026, 2, 28), date(2026, 3, 27))
