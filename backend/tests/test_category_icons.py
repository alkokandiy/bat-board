"""Every category is drawn with something, and what they chose is what is drawn."""
import pytest

from services.category_icons import FALLBACK, guess


@pytest.mark.parametrize("name,icon", [
    ("Food", "🍜"), ("lunch", "🍛"), (" Transport ", "🚕"),   # the starter set's own
    ("Restaurant", "🍽️"), ("Bus to work", "🚌"),            # words people use
    ("Care", None), ("Busy", None), ("Eram", None), ("", None), (None, None),
])
def test_a_name_is_read_by_whole_words(name, icon):
    assert guess(name) == icon


def _make(client, h, name, **kw):
    return client.post("/api/finance/categories", headers=h,
                       json={"name": name, "kind": "expense", **kw}).json()


def test_theirs_then_the_name_then_the_parent_then_a_tag(client, auth_headers):
    h = auth_headers("icons_order")
    parent = _make(client, h, "Zarafshan", icon="💎")
    assert _make(client, h, "Food", icon="🥘")["shown_icon"] == "🥘"
    assert _make(client, h, "Taxi", parent_id=parent["id"])["shown_icon"] == "🚖"
    assert _make(client, h, "Qwerty", parent_id=parent["id"])["shown_icon"] == "💎"
    assert _make(client, h, "Asdf")["shown_icon"] == FALLBACK


def test_showing_one_does_not_store_one(client, auth_headers):
    """Or taking an emoji off would put a different one on for good."""
    h = auth_headers("icons_stored")
    made = _make(client, h, "Restaurant")
    assert (made["icon"], made["shown_icon"]) == (None, "🍽️")
    again = client.get("/api/finance/categories", headers=h).json()
    assert next(c for c in again if c["id"] == made["id"])["icon"] is None


def test_the_report_has_one_on_every_line(client, auth_headers):
    h = auth_headers("icons_report")
    cash = client.post("/api/finance/accounts", headers=h, json={
        "name": "Cash", "group": "cash", "currency": "UZS"}).json()
    parent = _make(client, h, "Restaurant")
    kid = _make(client, h, "Qwerty", parent_id=parent["id"])
    for cat in (parent["id"], kid["id"]):
        r = client.post("/api/finance/transactions", headers=h, json={
            "kind": "expense", "amount_minor": 1000, "occurred_on": "2026-11-05",
            "from_account_id": cash["id"], "category_id": cat})
        assert r.status_code == 201, r.text
    r = client.get("/api/finance/report?start=2026-11-01&end=2026-11-30", headers=h).json()
    top = r["expense"]["categories"][0]
    assert [top["icon"]] + [k["icon"] for k in top["children"]] == ["🍽️"] * 3
