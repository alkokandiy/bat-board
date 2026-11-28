"""Every field Alfred can write, he can read back.

`create_mission` and `update_mission` accepted `notes`, `location` and
`subtasks`; `_mission_dict` returned none of them. So he would write a
checklist onto a mission and then, asked what was left on it, have nothing to
look at — and the honesty floor correctly left him saying he could not see it.
`create_note` accepted `tags` and `_note_dict` dropped them.

That is a worse class of bug than a missing tool. Every other rule tells him
to fetch fresh rather than trust his memory, and here the fetch physically
could not return what he had just written. The person sees him deny knowing
something he did himself.

So this is an invariant, not six added dict keys: the parity test below walks
the live registry, so a field added to a write tool tomorrow fails here until
the read serialiser carries it too. Hand-written assertions would have been
the same hole with a later date on it.

`is_dismissed` is here because this test found it — it was writable through
`update_mission` and unreadable, and the audit that specified this work listed
the other five.
"""

import models
from database import SessionLocal
from services import alfred_tools, mission_service

_n = [3100000]


def _mk_user(points: int = 0):
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"rwp{_n[0]}", hashed_password="x",
                              timezone="UTC", points=points)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


# --- the invariant ---------------------------------------------------------

# Arguments that address a record or guard the call rather than carrying
# content. `expected_title` is the wrong-target interlock, the `*_id` fields
# are the address (`id` comes back in every serialiser), and `missions` is
# create_missions' array wrapper — its item schema is unpacked and checked.
ADDRESSING = {"expected_title", "mission_id", "note_id", "missions"}

KINDS = [
    ("mission",
     {"create_mission", "create_missions", "update_mission",
      "complete_mission", "reopen_mission"},
     alfred_tools._mission_dict),
    ("note",
     {"create_note", "update_note"},
     alfred_tools._note_dict),
]


def _writable_fields(tool_names):
    """Every content field these tools accept, array wrappers unpacked."""
    by_name = {t["name"]: t for t in alfred_tools.ALL_TOOLS}
    fields = set()
    for name in tool_names:
        assert name in by_name, f"{name} is not in the registry any more"
        props = by_name[name]["parameters"].get("properties", {})
        for field, spec in props.items():
            if field in ADDRESSING:
                continue
            if spec.get("type") == "array" and "properties" in spec.get("items", {}):
                fields.update(spec["items"]["properties"])
                continue
            fields.add(field)
    return fields - ADDRESSING


def _readable_mission(db, uid):
    m = models.BatMission(owner_id=uid, title="t", status="pending",
                          priority="medium", notes="n", location="l",
                          subtasks="a,b", tags="x")
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def _readable_note(db, uid):
    n = models.BatNote(owner_id=uid, title="t", body="b", category="c", tags="x")
    db.add(n)
    db.commit()
    db.refresh(n)
    return n


_ROWS = {"mission": _readable_mission, "note": _readable_note}


def test_every_writable_field_comes_back_from_the_read_tool():
    uid = _mk_user()
    db = SessionLocal()
    try:
        for kind, write_tools, serialiser in KINDS:
            row = _ROWS[kind](db, uid)
            readable = set(serialiser(row))
            missing = sorted(_writable_fields(write_tools) - readable)
            assert not missing, (
                f"Alfred can write these {kind} fields and cannot read them "
                f"back: {', '.join(missing)}. Add them to the serialiser — "
                f"he will otherwise deny knowing what he just wrote.")
    finally:
        db.close()


def test_the_six_fields_this_phase_was_about_are_readable():
    """Named explicitly, so a refactor of the walk above cannot hide them."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        keys = set(alfred_tools._mission_dict(_readable_mission(db, uid)))
        for f in ("notes", "location", "subtasks", "focus_minutes",
                  "completed_focus_sessions", "is_dismissed"):
            assert f in keys, f
        assert "tags" in set(alfred_tools._note_dict(_readable_note(db, uid)))
    finally:
        db.close()


# --- reopening -------------------------------------------------------------


def test_reopen_then_complete_again_does_not_pay_twice():
    """The cycle, through the tools rather than the service.

    `reopen_mission` takes the reward back precisely so that
    complete -> reopen -> complete is worth one completion, not two. The tool
    is a new path to it, and a path that forgot to commit would roll the
    deduction away while leaving the status change in place.
    """
    uid = _mk_user(points=0)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = _readable_mission(db, uid)        # medium = 10 points
        reward = mission_service.mission_reward("medium")

        alfred_tools.execute_tool(db, user, "complete_mission", {"mission_id": m.id})
        assert user.points == reward

        out = alfred_tools.execute_tool(db, user, "reopen_mission", {"mission_id": m.id})
        assert out["mission"]["status"] == "pending"
        assert out["points_taken_back"] == reward
        assert user.points == 0

        alfred_tools.execute_tool(db, user, "complete_mission", {"mission_id": m.id})
        assert user.points == reward, "the completion was paid for twice"
    finally:
        db.close()


def test_reopening_survives_a_fresh_session():
    """Committed, not just flushed — the bug the handler's comment is about."""
    uid = _mk_user(points=0)
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = _readable_mission(db, uid)
        alfred_tools.execute_tool(db, user, "complete_mission", {"mission_id": m.id})
        alfred_tools.execute_tool(db, user, "reopen_mission",
                                  {"mission_id": m.id, "status": "active"})
        mid = m.id
    finally:
        db.close()

    db2 = SessionLocal()
    try:
        again = db2.get(models.BatMission, mid)
        assert again.status == "active"
        assert again.completed_at is None
        assert db2.get(models.BatAccount, uid).points == 0
    finally:
        db2.close()


def test_reopen_refuses_a_status_that_is_not_open():
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = _readable_mission(db, uid)
        out = alfred_tools.execute_tool(
            db, user, "reopen_mission", {"mission_id": m.id, "status": "completed"})
        assert "error" in out
    finally:
        db.close()


def test_reopen_cannot_reach_another_owners_mission():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        m = _readable_mission(db, theirs)
        user = db.get(models.BatAccount, mine)
        out = alfred_tools.execute_tool(db, user, "reopen_mission", {"mission_id": m.id})
        assert out == {"error": "Mission not found"}
    finally:
        db.close()


# --- the new reads ---------------------------------------------------------


def test_get_mission_returns_what_update_mission_wrote():
    """End to end: the round trip that was broken."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = _readable_mission(db, uid)
        alfred_tools.execute_tool(db, user, "update_mission", {
            "mission_id": m.id, "notes": "ring the clinic first",
            "subtasks": "book it, pay it", "location": "Gotham General"})
        out = alfred_tools.execute_tool(db, user, "get_mission", {"mission_id": m.id})
        assert out["mission"]["notes"] == "ring the clinic first"
        assert out["mission"]["subtasks"] == "book it, pay it"
        assert out["mission"]["location"] == "Gotham General"
    finally:
        db.close()


def test_get_mission_is_scoped_to_its_owner():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        m = _readable_mission(db, theirs)
        user = db.get(models.BatAccount, mine)
        out = alfred_tools.execute_tool(db, user, "get_mission", {"mission_id": m.id})
        assert out == {"error": "Mission not found"}
    finally:
        db.close()


def test_reopen_is_target_checked_and_not_destructive():
    """It changes one record and takes points away, so it states its target.

    It is not in DESTRUCTIVE_TOOLS: reopening is reversible, and putting it
    behind the confirmation gate would make "I ticked that by mistake" a
    two-step conversation.
    """
    assert "reopen_mission" in alfred_tools.TARGETED_TOOL_NAMES
    assert "reopen_mission" not in {t["name"] for t in alfred_tools.DESTRUCTIVE_TOOLS}


def test_the_guard_can_resolve_a_completed_missions_title():
    """`reopen_mission`'s target is always completed; the guard must see it."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        m = _readable_mission(db, uid)
        alfred_tools.execute_tool(db, user, "complete_mission", {"mission_id": m.id})
        assert alfred_tools.describe_tool_target(
            db, user, "reopen_mission", {"mission_id": m.id}) == "t"
    finally:
        db.close()
