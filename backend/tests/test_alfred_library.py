"""Alfred and the library: he reads both ends of the pair, and is gated on deletes.

The rules here:

  * a habit read on its own says what it is working through, so he never has
    to be asked twice;
  * every figure he is handed is derived at the moment he asks — he is never
    given a stored total he could repeat after it stopped being true;
  * a length that is unknown reaches him as null, not as a guess;
  * deleting a material goes through the confirmation gate, like every other
    delete, and the title guard catches a mix-up between two shelves.
"""

import models
from database import SessionLocal
from services import library_service
from services.alfred_tools import (DESTRUCTIVE_TOOL_NAMES, TOOL_NAMES,
                                   _describe_tool_target, execute_tool)


def _db():
    return SessionLocal()


def _exec(username, tool, args):
    db = _db()
    try:
        user = db.query(models.BatAccount).filter_by(username=username).first()
        return execute_tool(db, user, tool, args)
    finally:
        db.close()


def _setup(client, h, *, total=320, goal=4, unit="pages", link=True):
    m = client.post("/api/library/materials", headers=h, json={
        "title": "Nightfall", "unit": unit, "total": total, "kind": "book"}).json()
    hb = client.post("/api/habits", headers=h, json={
        "name": "Read", "frequency": "daily", "goal": goal, "unit": unit}).json()
    if link:
        r = client.put(f"/api/library/materials/{m['id']}/habit",
                       headers=h, json={"habit_id": hb["id"]})
        assert r.status_code == 200, r.text
    return m, hb


def test_he_can_read_the_library(client, auth_headers):
    h = auth_headers("alib_read")
    m, hb = _setup(client, h)
    client.post(f"/api/habits/{hb['id']}/amount", headers=h, json={"amount": 80})

    out = _exec("alib_read", "list_library", {})
    row = next(x for x in out["library"] if x["id"] == m["id"])
    assert (row["done"], row["total"], row["percent"]) == (80, 320, 25)
    assert row["remaining"] == 240
    assert row["habit"]["name"] == "Read"


def test_a_habit_says_what_it_is_working_through(client, auth_headers):
    """Otherwise he reads a reading habit and a book as two unrelated facts."""
    h = auth_headers("alib_habit")
    m, hb = _setup(client, h)
    client.post(f"/api/habits/{hb['id']}/amount", headers=h, json={"amount": 160})

    out = _exec("alib_habit", "list_habits", {})
    row = next(x for x in out["habits"] if x["id"] == hb["id"])
    assert row["working_through"]["title"] == "Nightfall"
    assert row["working_through"]["percent"] == 50
    assert row["working_through"]["finished"] is False


def test_a_habit_working_through_nothing_says_so(client, auth_headers):
    h = auth_headers("alib_plain")
    client.post("/api/habits", headers=h, json={"name": "Push-ups", "frequency": "daily"})

    out = _exec("alib_plain", "list_habits", {})
    row = next(x for x in out["habits"] if x["name"] == "Push-ups")
    assert row["working_through"] is None


def test_an_unknown_length_reaches_him_as_null_not_a_guess(client, auth_headers):
    h = auth_headers("alib_null")
    client.post("/api/library/materials", headers=h, json={
        "title": "Some course", "unit": "videos", "kind": "course"})

    row = _exec("alib_null", "list_library", {})["library"][0]
    assert row["total"] is None and row["percent"] is None
    assert row["remaining"] is None
    assert row["finished"] is False


def test_he_cannot_link_a_habit_that_counts_something_else(client, auth_headers):
    h = auth_headers("alib_unit")
    m, hb = _setup(client, h, unit="pages", link=False)
    other = client.post("/api/habits", headers=h, json={
        "name": "Walk", "frequency": "daily", "goal": 3, "unit": "km"}).json()

    out = _exec("alib_unit", "link_habit_to_material",
                {"material_id": m["id"], "habit_id": other["id"]})
    assert "error" in out and "km" in out["error"]


def test_he_is_told_why_a_linked_habit_will_not_delete(client, auth_headers):
    """A refusal he can explain beats one he has to guess at."""
    h = auth_headers("alib_del")
    m, hb = _setup(client, h)

    db = _db()
    try:
        user = db.query(models.BatAccount).filter_by(username="alib_del").first()
        from services import habit_service
        try:
            habit_service.delete_habit(db, user, hb["id"])
            raise AssertionError("should have refused")
        except ValueError as exc:
            assert "Nightfall" in str(exc)
            assert "Unlink" in str(exc)
    finally:
        db.close()


def test_deleting_a_material_is_gated_and_title_checked(client, auth_headers):
    h = auth_headers("alib_gate")
    one = client.post("/api/library/materials", headers=h, json={
        "title": "Nightfall", "unit": "pages", "total": 320}).json()

    assert "delete_material" in DESTRUCTIVE_TOOL_NAMES
    db = _db()
    try:
        user = db.query(models.BatAccount).filter_by(username="alib_gate").first()
        # The guard reads the real record, so an id aimed at the wrong shelf
        # is caught before anything is removed.
        assert _describe_tool_target(db, user, "delete_material",
                                     {"material_id": one["id"]}) == "Nightfall"
    finally:
        db.close()


def test_every_library_tool_is_reachable():
    """A tool declared but never dispatched is one he is told he has and
    cannot use — the exact shape of the complaint phase 38 was about."""
    for name in ("list_library", "get_material", "add_material",
                 "link_habit_to_material", "unlink_habit_from_material",
                 "delete_material"):
        assert name in TOOL_NAMES, name
