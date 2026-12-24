"""The library: finite things you are working through, moved only by a habit.

The rules this file is here to hold, each of them the owner's own:

  * a material moves ONLY through its habit — there is no way to type a
    number straight into a book;
  * overshoot counts: a two-page goal and five pages read is five pages, and
    amounts keep adding after the goal is met;
  * a habit that is linked cannot be deleted — it is unlinked first, which
    settles the progress it contributed;
  * unlinking never loses what was already counted;
  * a finished material stays in the library and cannot take a new habit;
  * only a quantified habit counting the SAME unit may be linked;
  * the library writes no Bat Points. Ever.
"""

from datetime import date, timedelta

import pytest


def _material(client, h, title="Nightfall", unit="pages", **extra):
    body = {"title": title, "unit": unit}
    body.update(extra)
    r = client.post("/api/library/materials", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _habit(client, h, name="Read", goal=4, unit="pages", **extra):
    body = {"name": name, "frequency": "daily"}
    if goal is not None:
        body.update({"goal": goal, "unit": unit})
    body.update(extra)
    r = client.post("/api/habits", headers=h, json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _link(client, h, material_id, habit_id):
    return client.put(f"/api/library/materials/{material_id}/habit",
                      headers=h, json={"habit_id": habit_id})


def _log(client, h, habit_id, amount, on=None):
    body = {"amount": amount}
    if on:
        body["on"] = on
    r = client.post(f"/api/habits/{habit_id}/amount", headers=h, json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _get(client, h, material_id):
    r = client.get("/api/library/materials", headers=h)
    assert r.status_code == 200, r.text
    return next(m for m in r.json() if m["id"] == material_id)


class TestProgressComesFromTheHabit:
    def test_a_fresh_material_starts_where_it_was_left(self, client, auth_headers):
        h = auth_headers("lib_open")
        m = _material(client, h, total=320, opening=40)
        assert (m["done"], m["total"], m["percent"]) == (40, 320, 12)
        assert m["remaining"] == 280
        assert m["finished"] is False

    def test_logging_the_habit_moves_the_material(self, client, auth_headers):
        h = auth_headers("lib_move")
        m = _material(client, h, total=320, opening=40)
        hb = _habit(client, h)
        assert _link(client, h, m["id"], hb["id"]).status_code == 200

        _log(client, h, hb["id"], 12)
        after = _get(client, h, m["id"])
        assert after["done"] == 52
        assert after["remaining"] == 268

    def test_there_is_no_way_to_type_a_number_into_a_material(self, client, auth_headers):
        """A material moves only through its habit. A second input would let
        the two disagree, and then neither of them is true."""
        h = auth_headers("lib_nomanual")
        m = _material(client, h, total=320)
        for body in ({"done": 100}, {"progress": 100}, {"done_milli": 100000}):
            r = client.patch(f"/api/library/materials/{m['id']}", headers=h, json=body)
            # Either refused outright or ignored — never accepted as progress.
            assert r.status_code in (200, 400, 422), r.text
            if r.status_code == 200:
                assert r.json()["done"] == 0

    def test_a_habit_logged_before_the_link_is_not_this_material(self, client, auth_headers):
        """Pointing a year-old reading habit at a new book must not open it
        at page four thousand."""
        h = auth_headers("lib_before")
        hb = _habit(client, h)
        _log(client, h, hb["id"], 500, on=str(date.today() - timedelta(days=30)))

        m = _material(client, h, total=320)
        assert _link(client, h, m["id"], hb["id"]).status_code == 200
        assert _get(client, h, m["id"])["done"] == 0

        _log(client, h, hb["id"], 7)
        assert _get(client, h, m["id"])["done"] == 7


    def test_two_things_do_not_show_each_other_pages(self, client, auth_headers):
        """Each amount belongs to one material. Summing the shelf instead of
        the book would have every title report the whole library's reading —
        and every one of them would look like progress."""
        h = auth_headers("lib_two_live")
        book = _material(client, h, title="Nightfall", total=320)
        course = _material(client, h, title="Some course", unit="videos",
                           kind="course", total=40)
        reading = _habit(client, h, name="Read", goal=4, unit="pages")
        watching = _habit(client, h, name="Watch", goal=1, unit="videos")
        _link(client, h, book["id"], reading["id"])
        _link(client, h, course["id"], watching["id"])

        _log(client, h, reading["id"], 60)
        _log(client, h, watching["id"], 3)

        assert _get(client, h, book["id"])["done"] == 60
        assert _get(client, h, course["id"])["done"] == 3


class TestOvershoot:
    def test_more_than_the_goal_counts_in_full(self, client, auth_headers):
        """Two pages asked for, five read. Five is what happened."""
        h = auth_headers("lib_over")
        m = _material(client, h, total=320)
        hb = _habit(client, h, goal=2)
        _link(client, h, m["id"], hb["id"])

        _log(client, h, hb["id"], 5)
        assert _get(client, h, m["id"])["done"] == 5

    def test_amounts_keep_adding_after_the_goal_is_met(self, client, auth_headers):
        h = auth_headers("lib_after")
        m = _material(client, h, total=320)
        hb = _habit(client, h, goal=2)
        _link(client, h, m["id"], hb["id"])

        _log(client, h, hb["id"], 2)
        _log(client, h, hb["id"], 9)
        assert _get(client, h, m["id"])["done"] == 11

    def test_past_the_end_the_percent_stops_at_a_hundred(self, client, auth_headers):
        """A book that is 110% read is a sentence with no meaning, but the
        pages were still turned and the count keeps them."""
        h = auth_headers("lib_past")
        m = _material(client, h, total=10)
        hb = _habit(client, h, goal=2)
        _link(client, h, m["id"], hb["id"])

        _log(client, h, hb["id"], 14)
        after = _get(client, h, m["id"])
        assert after["done"] == 14
        assert after["percent"] == 100
        assert after["remaining"] == 0
        assert after["finished"] is True


class TestTheLinkHoldsTheRecord:
    def test_a_linked_habit_cannot_be_deleted(self, client, auth_headers):
        """Deleting it would take the material's progress with it: the amounts
        are the habit's rows, and nothing else records which were the book's."""
        h = auth_headers("lib_del")
        m = _material(client, h, total=320)
        hb = _habit(client, h)
        _link(client, h, m["id"], hb["id"])
        _log(client, h, hb["id"], 30)

        r = client.delete(f"/api/habits/{hb['id']}", headers=h)
        assert r.status_code == 400, r.text
        assert "Nightfall" in r.json()["detail"]
        # Still there, still counting.
        assert _get(client, h, m["id"])["done"] == 30

    def test_an_unlinked_habit_deletes_as_it_always_did(self, client, auth_headers):
        h = auth_headers("lib_del2")
        hb = _habit(client, h)
        assert client.delete(f"/api/habits/{hb['id']}", headers=h).status_code == 204

    def test_unlinking_keeps_every_unit_already_counted(self, client, auth_headers):
        """The whole reason unlinking is a separate act: it settles the figure
        while there is still something that knows what it was."""
        h = auth_headers("lib_unlink")
        m = _material(client, h, total=320, opening=10)
        hb = _habit(client, h)
        _link(client, h, m["id"], hb["id"])
        _log(client, h, hb["id"], 45)

        r = client.delete(f"/api/library/materials/{m['id']}/habit", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["done"] == 55
        assert r.json()["habit"] is None
        # And now the habit is free to go, taking nothing with it.
        assert client.delete(f"/api/habits/{hb['id']}", headers=h).status_code == 204
        assert _get(client, h, m["id"])["done"] == 55

    def test_a_habit_logged_after_unlinking_no_longer_moves_it(self, client, auth_headers):
        h = auth_headers("lib_unlink2")
        m = _material(client, h, total=320)
        hb = _habit(client, h)
        _link(client, h, m["id"], hb["id"])
        _log(client, h, hb["id"], 20)
        client.delete(f"/api/library/materials/{m['id']}/habit", headers=h)

        _log(client, h, hb["id"], 99)
        assert _get(client, h, m["id"])["done"] == 20

    def test_relinking_does_not_count_the_same_pages_twice(self, client, auth_headers):
        """The settled figure and the live one must not overlap, or a round
        trip through unlink would double everything it had counted."""
        h = auth_headers("lib_relink")
        m = _material(client, h, total=320)
        hb = _habit(client, h)
        _link(client, h, m["id"], hb["id"])
        _log(client, h, hb["id"], 25)
        client.delete(f"/api/library/materials/{m['id']}/habit", headers=h)
        _link(client, h, m["id"], hb["id"])

        assert _get(client, h, m["id"])["done"] == 25

    def test_a_material_with_a_habit_cannot_be_deleted(self, client, auth_headers):
        h = auth_headers("lib_delmat")
        m = _material(client, h, total=320)
        hb = _habit(client, h)
        _link(client, h, m["id"], hb["id"])

        r = client.delete(f"/api/library/materials/{m['id']}", headers=h)
        assert r.status_code == 400, r.text
        assert "Read" in r.json()["detail"]

        client.delete(f"/api/library/materials/{m['id']}/habit", headers=h)
        assert client.delete(f"/api/library/materials/{m['id']}", headers=h).status_code == 204


class TestWhatMayBeLinked:
    def test_a_tick_habit_has_no_amount_to_give(self, client, auth_headers):
        h = auth_headers("lib_tick")
        m = _material(client, h, total=320)
        hb = _habit(client, h, goal=None)

        r = _link(client, h, m["id"], hb["id"])
        assert r.status_code == 400
        assert "tick" in r.json()["detail"].lower()

    def test_a_habit_counting_something_else_is_refused(self, client, auth_headers):
        """Minutes added to pages is a number that means nothing."""
        h = auth_headers("lib_unit")
        m = _material(client, h, total=320, unit="pages")
        hb = _habit(client, h, goal=30, unit="minutes")

        r = _link(client, h, m["id"], hb["id"])
        assert r.status_code == 400
        assert "minutes" in r.json()["detail"]

    def test_the_same_unit_spelled_differently_still_matches(self, client, auth_headers):
        h = auth_headers("lib_unit2")
        m = _material(client, h, total=320, unit="Pages")
        hb = _habit(client, h, goal=4, unit="pages")
        assert _link(client, h, m["id"], hb["id"]).status_code == 200

    def test_a_finished_material_takes_no_new_habit(self, client, auth_headers):
        """Finishing is the end of the work, not the start of more of it."""
        h = auth_headers("lib_done")
        m = _material(client, h, total=10, opening=10)
        hb = _habit(client, h)

        r = _link(client, h, m["id"], hb["id"])
        assert r.status_code == 400
        assert "finished" in r.json()["detail"].lower()

    def test_a_habit_cannot_work_through_two_things_at_once(self, client, auth_headers):
        h = auth_headers("lib_two")
        one = _material(client, h, title="Nightfall", total=320)
        two = _material(client, h, title="Prey", total=400)
        hb = _habit(client, h)
        assert _link(client, h, one["id"], hb["id"]).status_code == 200

        r = _link(client, h, two["id"], hb["id"])
        assert r.status_code == 400
        assert "Nightfall" in r.json()["detail"]

    def test_two_habits_cannot_feed_one_material(self, client, auth_headers):
        h = auth_headers("lib_twohabits")
        m = _material(client, h, total=320)
        first = _habit(client, h, name="Read")
        second = _habit(client, h, name="Read again")
        assert _link(client, h, m["id"], first["id"]).status_code == 200

        r = _link(client, h, m["id"], second["id"])
        assert r.status_code == 400


class TestTheLibraryScoresNothing:
    def test_progress_on_a_material_pays_no_points(self, client, auth_headers):
        """Rule 5. Points are written in exactly three services — mission,
        habit, focus — and the library is not a fourth. The habit already
        paid for the reading; paying again for the pages would pay twice for
        one act, and would quietly reward picking short books."""
        h = auth_headers("lib_points")
        m = _material(client, h, total=320)
        hb = _habit(client, h, goal=2)
        _link(client, h, m["id"], hb["id"])

        before = client.get("/api/auth/me", headers=h).json()
        _log(client, h, hb["id"], 2)
        with_material = client.get("/api/auth/me", headers=h).json()
        paid = with_material["points"] - before["points"]

        # Now the same habit, the same amount, with nothing to work through.
        other = _habit(client, h, name="Read elsewhere", goal=2)
        mid = client.get("/api/auth/me", headers=h).json()
        _log(client, h, other["id"], 2)
        plain = client.get("/api/auth/me", headers=h).json()["points"] - mid["points"]

        assert paid == plain, "a linked habit must not pay more than a plain one"

    def test_the_library_service_never_touches_points(self):
        """Read as source, not behaviour: a future edit that starts writing
        points here would pass every test above and still break rule 5."""
        import pathlib
        source = pathlib.Path(__file__).resolve().parents[1] / "services" / "library_service.py"
        text = source.read_text()
        for forbidden in ("user.points", "bat_level", "calculate_bat_level",
                          ".points +=", ".points ="):
            assert forbidden not in text, forbidden


class TestItIsYours:
    def test_another_persons_material_is_not_found(self, client, auth_headers):
        mine = auth_headers("lib_me")
        theirs = auth_headers("lib_them")
        m = _material(client, mine, title="Nightfall")

        assert client.get("/api/library/materials", headers=theirs).json() == []
        r = client.patch(f"/api/library/materials/{m['id']}", headers=theirs,
                         json={"title": "Mine now"})
        assert r.status_code == 404
        assert client.delete(f"/api/library/materials/{m['id']}",
                             headers=theirs).status_code == 404

    def test_another_persons_habit_cannot_be_linked_to_mine(self, client, auth_headers):
        """The id alone is never enough. Linking across owners would show one
        person's reading on another person's shelf."""
        mine = auth_headers("lib_me2")
        theirs = auth_headers("lib_them2")
        m = _material(client, mine, total=320)
        hb = _habit(client, theirs)

        r = _link(client, mine, m["id"], hb["id"])
        assert r.status_code == 404


class TestLengthsAndEdges:
    def test_a_thing_with_no_known_length_has_no_percentage(self, client, auth_headers):
        """A course that keeps adding videos has no total, and inventing one
        would put a percentage on a guess."""
        h = auth_headers("lib_nolen")
        m = _material(client, h, title="Some course", unit="videos", kind="course")
        hb = _habit(client, h, name="Watch", goal=1, unit="videos")
        _link(client, h, m["id"], hb["id"])
        _log(client, h, hb["id"], 3)

        after = _get(client, h, m["id"])
        assert after["total"] is None
        assert after["percent"] is None
        assert after["remaining"] is None
        assert after["done"] == 3
        assert after["finished"] is False

    def test_a_length_that_turns_out_to_be_wrong_can_be_corrected(self, client, auth_headers):
        h = auth_headers("lib_fix")
        m = _material(client, h, total=300)
        hb = _habit(client, h)
        _link(client, h, m["id"], hb["id"])
        _log(client, h, hb["id"], 150)

        r = client.patch(f"/api/library/materials/{m['id']}", headers=h,
                         json={"total": 320})
        assert r.status_code == 200, r.text
        # The pages read are untouched; only the share of the whole moves.
        assert r.json()["done"] == 150
        assert r.json()["percent"] == 46

    def test_you_cannot_start_further_in_than_the_thing_is_long(self, client, auth_headers):
        h = auth_headers("lib_silly")
        r = client.post("/api/library/materials", headers=h,
                        json={"title": "Nightfall", "unit": "pages",
                              "total": 300, "opening": 400})
        assert r.status_code == 400

    def test_a_hundred_ctfs_at_two_a_day(self, client, auth_headers):
        """The kind is free text, so a thing that is not a book works the
        same way without a migration."""
        h = auth_headers("lib_ctf")
        m = _material(client, h, title="100 CTFs", kind="ctf",
                      unit="challenges", total=100)
        hb = _habit(client, h, name="Solve", goal=2, unit="challenges")
        _link(client, h, m["id"], hb["id"])

        for _ in range(3):
            _log(client, h, hb["id"], 2)
        after = _get(client, h, m["id"])
        assert (after["kind"], after["done"], after["percent"]) == ("ctf", 6, 6)

    def test_changing_the_unit_under_a_linked_habit_is_refused(self, client, auth_headers):
        h = auth_headers("lib_unit3")
        m = _material(client, h, total=320, unit="pages")
        hb = _habit(client, h)
        _link(client, h, m["id"], hb["id"])

        r = client.patch(f"/api/library/materials/{m['id']}", headers=h,
                         json={"unit": "minutes"})
        assert r.status_code == 400
        assert _get(client, h, m["id"])["unit"] == "pages"

    def test_deleting_a_material_keeps_the_days_somebody_worked_on_it(self, client, auth_headers):
        """The habit's record of having read is not the book's to take away."""
        h = auth_headers("lib_keepdays")
        m = _material(client, h, total=320)
        hb = _habit(client, h)
        _link(client, h, m["id"], hb["id"])
        _log(client, h, hb["id"], 30)

        client.delete(f"/api/library/materials/{m['id']}/habit", headers=h)
        assert client.delete(f"/api/library/materials/{m['id']}",
                             headers=h).status_code == 204

        history = client.get(f"/api/habits/{hb['id']}/history", headers=h)
        assert history.status_code == 200, history.text
        still_there = client.get("/api/habits", headers=h).json()
        assert any(x["id"] == hb["id"] for x in still_there)


def _make_habit(client, h, material_id, **body):
    body.setdefault("name", "Read book")
    body.setdefault("goal", 10)
    return client.post(f"/api/library/materials/{material_id}/habit",
                       headers=h, json=body)


class TestAHabitMadeFromTheLibrary:
    """The habit is born linked, and is an ordinary habit in every other way.

    Done as two calls from the screen, a failed link left a stray habit
    behind — and the link is the fiddly half, because the unit must match.
    """

    def test_it_comes_back_already_linked(self, client, auth_headers):
        h = auth_headers("lib_born_1")
        m = _material(client, h, unit="pages")
        r = _make_habit(client, h, m["id"], name="Read book", goal=10)
        assert r.status_code == 201, r.text
        assert r.json()["habit"]["name"] == "Read book"

    def test_it_takes_the_materials_unit(self, client, auth_headers):
        # A unit mismatch is the one refusal a person cannot act on from
        # this screen, so the unit is never theirs to get wrong.
        h = auth_headers("lib_born_2")
        m = _material(client, h, unit="chapters")
        _make_habit(client, h, m["id"])
        made = next(x for x in client.get("/api/habits", headers=h).json()
                    if x["name"] == "Read book")
        assert made["unit"] == "chapters"

    def test_it_appears_under_habits_like_any_other(self, client, auth_headers):
        h = auth_headers("lib_born_3")
        m = _material(client, h)
        _make_habit(client, h, m["id"], name="Read book")
        assert "Read book" in [x["name"] for x in
                               client.get("/api/habits", headers=h).json()]

    def test_logging_it_moves_the_material(self, client, auth_headers):
        h = auth_headers("lib_born_4")
        m = _material(client, h, total=320, opening=40)
        habit_id = _make_habit(client, h, m["id"], goal=10).json()["habit"]["id"]
        _log(client, h, habit_id, 25)
        assert _get(client, h, m["id"])["done"] == 65

    def test_a_refusal_leaves_no_stray_habit_behind(self, client, auth_headers):
        # The whole reason this is one call and not two.
        h = auth_headers("lib_born_5")
        m = _material(client, h, total=10, opening=10)
        before = len(client.get("/api/habits", headers=h).json())
        r = _make_habit(client, h, m["id"], name="Too late")
        assert r.status_code == 400
        assert "finished" in r.json()["detail"].lower()
        after = client.get("/api/habits", headers=h).json()
        assert len(after) == before
        assert "Too late" not in [x["name"] for x in after]

    def test_a_material_that_already_has_one_refuses(self, client, auth_headers):
        h = auth_headers("lib_born_6")
        m = _material(client, h)
        _make_habit(client, h, m["id"], name="First")
        r = _make_habit(client, h, m["id"], name="Second")
        assert r.status_code == 400
        assert "First" in r.json()["detail"]
        assert "Second" not in [x["name"] for x in
                                client.get("/api/habits", headers=h).json()]

    def test_it_pays_the_same_flat_reward_as_any_habit(self, client, auth_headers):
        from services import habit_service
        h = auth_headers("lib_born_7")
        m = _material(client, h, total=320)
        habit_id = _make_habit(client, h, m["id"], goal=10).json()["habit"]["id"]
        before = client.get("/api/auth/me", headers=h).json()["points"]
        _log(client, h, habit_id, 10)
        after = client.get("/api/auth/me", headers=h).json()["points"]
        # Born in the library is not a kind of habit, and the library is
        # never a fourth writer of points.
        assert after - before == habit_service.HABIT_REWARD

    def test_a_schedule_survives_the_trip(self, client, auth_headers):
        h = auth_headers("lib_born_8")
        m = _material(client, h)
        _make_habit(client, h, m["id"], frequency="weekly", weekdays="0,3")
        made = next(x for x in client.get("/api/habits", headers=h).json()
                    if x["name"] == "Read book")
        assert made["frequency"] == "weekly"
        assert sorted(int(d) for d in made["weekdays"].split(",")) == [0, 3]

    def test_it_is_yours(self, client, auth_headers):
        mine = auth_headers("lib_born_9")
        theirs = auth_headers("lib_born_10")
        m = _material(client, mine)
        assert _make_habit(client, theirs, m["id"]).status_code == 404


class TestAHabitForSomebodyElsesMaterial:
    def test_it_leaves_no_stray_habit_behind(self, client, auth_headers):
        # The ownership check sits before the habit is created. If it ever
        # moves below, a refusal would still leave a habit nobody asked for.
        mine = auth_headers("lib_stray_1")
        theirs = auth_headers("lib_stray_2")
        m = _material(client, mine)
        before = len(client.get("/api/habits", headers=theirs).json())
        r = _make_habit(client, theirs, m["id"], name="Not mine")
        assert r.status_code == 404
        after = client.get("/api/habits", headers=theirs).json()
        assert len(after) == before
        assert "Not mine" not in [x["name"] for x in after]

    def test_it_tells_them_nothing_about_the_material(self, client, auth_headers):
        mine = auth_headers("lib_stray_3")
        theirs = auth_headers("lib_stray_4")
        m = _material(client, mine, title="Nightfall", total=10, opening=10)
        r = _make_habit(client, theirs, m["id"])
        # Not "that one is finished", which would confirm it exists and say
        # how it is going.
        assert r.status_code == 404
        assert "finished" not in r.json()["detail"].lower()


class TestEditingALinkedHabit:
    """A link is a promise about shape, and an edit must not break it.

    Both conditions are checked on the way IN to a link: the habit counts,
    and it counts the material's unit. Without the same check on the way
    through `update_habit`, an edit could walk a linked habit out of that
    shape — a tick pointed at a book it has no amount to move, or pages
    renamed to chapters while the book is still counted in pages. Unlinking
    is the way out, because unlinking banks the progress first and an edit
    cannot.
    """

    def test_the_unit_cannot_be_changed_while_linked(self, client, auth_headers):
        h = auth_headers("lib_edit_1")
        m = _material(client, h, title="Nightfall", unit="pages")
        made = _make_habit(client, h, m["id"]).json()

        r = client.put(f"/api/habits/{made['habit']['id']}", headers=h,
                       json={"unit": "chapters"})
        assert r.status_code == 400
        assert "Nightfall" in r.json()["detail"]
        assert "pages" in r.json()["detail"]

    def test_the_goal_cannot_be_cleared_while_linked(self, client, auth_headers):
        h = auth_headers("lib_edit_2")
        m = _material(client, h, title="Nightfall", unit="pages")
        made = _make_habit(client, h, m["id"]).json()

        r = client.put(f"/api/habits/{made['habit']['id']}", headers=h,
                       json={"goal": 0})
        assert r.status_code == 400
        assert "Nightfall" in r.json()["detail"]

    def test_the_amount_and_the_step_can_still_be_changed(self, client, auth_headers):
        """The point is the SHAPE, not the numbers. Deciding to read
        twenty pages a day instead of ten is exactly what editing is for."""
        h = auth_headers("lib_edit_3")
        m = _material(client, h, title="Nightfall", unit="pages")
        made = _make_habit(client, h, m["id"], goal=10).json()

        r = client.put(f"/api/habits/{made['habit']['id']}", headers=h,
                       json={"goal": 20, "step": 5})
        assert r.status_code == 200, r.text
        assert r.json()["goal"] == 20
        assert r.json()["step"] == 5
        assert r.json()["unit"] == "pages"

    def test_an_unlinked_habit_may_become_a_tick_again(self, client, auth_headers):
        h = auth_headers("lib_edit_4")
        m = _material(client, h, title="Nightfall", unit="pages")
        made = _make_habit(client, h, m["id"]).json()
        habit_id = made["habit"]["id"]

        client.delete(f"/api/library/materials/{m['id']}/habit", headers=h)
        r = client.put(f"/api/habits/{habit_id}", headers=h, json={"goal": 0})
        assert r.status_code == 200, r.text
        assert not r.json().get("goal")

    def test_a_habit_says_what_it_is_working_through(self, client, auth_headers):
        """The screen needs it to know the unit is not its to offer."""
        h = auth_headers("lib_edit_5")
        m = _material(client, h, title="Nightfall", unit="pages")
        _make_habit(client, h, m["id"])

        habits = client.get("/api/habits", headers=h).json()
        assert [x["working_through"] for x in habits] == ["Nightfall"]

        other = _habit(client, h, name="Walk", goal=None)
        habits = client.get("/api/habits", headers=h).json()
        assert next(x for x in habits if x["id"] == other["id"])["working_through"] is None
