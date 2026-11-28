"""Phase 38d — he can tidy a board, and the confirmation tells the truth.

Alfred could create a list and a section and file missions into either, and
could not rename, recolour or remove any of it. Half a feature: he builds the
structure and then cannot correct a typo in it.

The substance of this phase is not the four tools, it is one sentence. The
gate's generic line is "This can't be undone", which is true of a record and
MISLEADING of a container: deleting a list refiles its missions to the Inbox
and deleting a section merely ungroups them. Nothing is lost either way. Told
the generic line, someone either refuses to tidy their board or believes they
have just destroyed the work inside it — and the second is worse, because
they will go looking for missions they think they deleted.

So the confirmations say what actually happens, and the tests below assert
the wording AND the behaviour behind it, because wording that drifts from
behaviour is how a safe-looking gate starts lying.

One correction to the audit that specified this work: it claimed Alfred could
not list the sections that exist. He could — `get_lists` returns each list
with its section names, deliberately, so he has them "in the same breath to
file anything". No `get_sections` was added; a second tool returning what one
already returns is a way for two answers to disagree.
"""

import pytest

import models
from database import SessionLocal
from services import alfred_agent, alfred_tools, list_service, section_service

_n = [6100000]


def _mk_user():
    _n[0] += 1
    db = SessionLocal()
    try:
        u = models.BatAccount(username=f"tidy{_n[0]}", hashed_password="x",
                              timezone="UTC")
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _board(db, uid, list_name="Health", section_name="Admin"):
    """A list with a section, and a mission filed into both."""
    user = db.get(models.BatAccount, uid)
    lst = list_service.create_list(db, user, name=list_name, color="#38bdf8")
    sec = section_service.create_section(db, user, list_id=lst.id, name=section_name)
    m = models.BatMission(owner_id=uid, title="Dentist", status="pending",
                          list_id=lst.id, section_id=sec.id)
    db.add(m)
    db.commit()
    db.refresh(m)
    return lst, sec, m


def _tool(db, uid, _tool_name, **args):
    """`_tool_name` is underscored because several of these tools take a
    `name` argument of their own, and a plain `name` parameter collided."""
    return alfred_tools.execute_tool(
        db, db.get(models.BatAccount, uid), _tool_name, args)


# --- tidying ---------------------------------------------------------------


def test_he_can_rename_a_list():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _board(db, uid)
        out = _tool(db, uid, "update_list", list="Health", name="Body")
        assert out["list"]["name"] == "Body"
        assert list_service.find_by_name(db, db.get(models.BatAccount, uid), "Health") is None
    finally:
        db.close()


def test_he_can_recolour_a_list_without_renaming_it():
    uid = _mk_user()
    db = SessionLocal()
    try:
        lst, _, _ = _board(db, uid)
        assert "error" not in _tool(db, uid, "update_list", list="Health", color="#f87171")
        db.refresh(lst)
        assert lst.name == "Health" and lst.color == "#f87171"
    finally:
        db.close()


def test_the_inbox_is_not_a_list_he_can_rename():
    """It is the absence of a list — a null `list_id`, not a row."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        out = _tool(db, uid, "update_list", list="Inbox", name="Anything")
        assert "error" in out and "Inbox" in out["error"]
    finally:
        db.close()


def test_renaming_a_list_onto_an_existing_name_is_refused_with_the_reason():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _board(db, uid)
        user = db.get(models.BatAccount, uid)
        list_service.create_list(db, user, name="Work stuff")
        out = _tool(db, uid, "update_list", list="Health", name="Work stuff")
        assert "error" in out and "Work stuff" in out["error"]
    finally:
        db.close()


def test_he_can_rename_a_section():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _board(db, uid)
        out = _tool(db, uid, "rename_section",
                    list="Health", section="Admin", name="Appointments")
        assert out["section"] == {"name": "Appointments", "list": "Health"}
    finally:
        db.close()


def test_update_list_with_nothing_to_change_says_so():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _board(db, uid)
        assert "error" in _tool(db, uid, "update_list", list="Health")
    finally:
        db.close()


# --- the sentence this phase is actually about -----------------------------


def test_deleting_a_list_promises_the_inbox_not_oblivion():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _board(db, uid)
        user = db.get(models.BatAccount, uid)
        msg = alfred_agent.gate_destructive_tools(
            db, user, [("delete_list", {"list": "Health", "expected_title": "Health"})])
        assert "Health" in msg
        assert "Inbox" in msg
        assert "not deleted" in msg
        assert "can't be undone" not in msg, (
            "the list cannot be undone; the WORK in it is not lost, and the "
            "generic line reads as a verdict on the work")
        assert "YES" in msg
    finally:
        db.close()


def test_deleting_a_section_promises_the_missions_stay_put():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _board(db, uid)
        user = db.get(models.BatAccount, uid)
        msg = alfred_agent.gate_destructive_tools(
            db, user, [("delete_section", {"list": "Health", "section": "Admin",
                                 "expected_title": "Admin"})])
        assert "Admin" in msg
        assert "stay in the list" in msg
        assert "can't be undone" not in msg
    finally:
        db.close()


def test_a_record_deletion_still_gets_the_plain_wording():
    """The special cases are for containers only."""
    uid = _mk_user()
    db = SessionLocal()
    try:
        user = db.get(models.BatAccount, uid)
        n = models.BatNote(owner_id=uid, title="A note")
        db.add(n)
        db.commit()
        db.refresh(n)
        msg = alfred_agent.gate_destructive_tools(
            db, user, [("delete_note", {"note_id": n.id})])
        assert msg == ("Delete the note 'A note'? This can't be undone. "
                       "Reply YES to confirm.")
    finally:
        db.close()


# --- and the behaviour behind the sentence ---------------------------------


def test_yes_to_a_list_refiles_the_missions_rather_than_deleting_them():
    uid = _mk_user()
    db = SessionLocal()
    try:
        _, _, m = _board(db, uid)
        mid = m.id
        user = db.get(models.BatAccount, uid)
        alfred_agent.gate_destructive_tools(
            db, user, [("delete_list", {"list": "Health", "expected_title": "Health"})])
        status, reply = alfred_agent.check_pending_action(db, user, "YES")
        assert status == "handled"
    finally:
        db.close()

    db2 = SessionLocal()
    try:
        survivor = db2.get(models.BatMission, mid)
        assert survivor is not None, "the mission was deleted with its list"
        assert survivor.list_id is None, "it should be in the Inbox"
        assert survivor.section_id is None, "the section went with the list"
        assert list_service.find_by_name(
            db2, db2.get(models.BatAccount, uid), "Health") is None
    finally:
        db2.close()


def test_yes_to_a_section_ungroups_without_moving_the_mission():
    uid = _mk_user()
    db = SessionLocal()
    try:
        lst, _, m = _board(db, uid)
        mid, lid = m.id, lst.id
        user = db.get(models.BatAccount, uid)
        alfred_agent.gate_destructive_tools(
            db, user, [("delete_section", {"list": "Health", "section": "Admin",
                                 "expected_title": "Admin"})])
        assert alfred_agent.check_pending_action(db, user, "YES")[0] == "handled"
    finally:
        db.close()

    db2 = SessionLocal()
    try:
        survivor = db2.get(models.BatMission, mid)
        assert survivor is not None
        assert survivor.section_id is None
        assert survivor.list_id == lid, "it must not leave the list"
    finally:
        db2.close()


# --- scoping ---------------------------------------------------------------


def test_neither_delete_reaches_another_owners_board():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        _, _, m = _board(db, theirs)
        mid = m.id
        me = db.get(models.BatAccount, mine)
        # Their names mean nothing on my board: the target cannot be resolved,
        # so the gate has nothing to arm rather than arming someone else's row.
        assert alfred_agent.describe_tool_target(
            db, me, "delete_list", {"list": "Health"}) is None
        assert alfred_agent.describe_tool_target(
            db, me, "delete_section", {"list": "Health", "section": "Admin"}) is None
        assert alfred_agent.gate_destructive_tools(
            db, me, [("delete_list", {"list": "Health", "expected_title": "Health"})]) is None
    finally:
        db.close()

    db2 = SessionLocal()
    try:
        assert db2.get(models.BatMission, mid) is not None
        assert list_service.find_by_name(
            db2, db2.get(models.BatAccount, theirs), "Health") is not None
    finally:
        db2.close()


def test_renaming_cannot_reach_another_owners_list():
    mine, theirs = _mk_user(), _mk_user()
    db = SessionLocal()
    try:
        _board(db, theirs)
        out = _tool(db, mine, "update_list", list="Health", name="Mine now")
        assert "error" in out
    finally:
        db.close()


# --- the interlocks --------------------------------------------------------


def test_the_deletes_are_gated_and_refused_if_called_directly():
    """`execute_tool` raises rather than returning an error, so a caller that
    forgets the gate cannot mistake a refusal for a result."""
    names = {"delete_list", "delete_section"}
    assert names <= {t["name"] for t in alfred_tools.DESTRUCTIVE_TOOLS}
    uid = _mk_user()
    db = SessionLocal()
    try:
        _board(db, uid)
        for n in names:
            with pytest.raises(RuntimeError, match="requires confirmation"):
                _tool(db, uid, n, list="Health", section="Admin")
    finally:
        db.close()


def test_a_mixed_up_name_is_refused_rather_than_deleted():
    """What `expected_title` is for here.

    There is no id to guess, so the interlock catches the other mistake: he
    read get_lists, means the line he named, and passes a different one. The
    gate compares his claim with the row the name actually resolved to.
    """
    uid = _mk_user()
    db = SessionLocal()
    try:
        _board(db, uid)
        user = db.get(models.BatAccount, uid)
        list_service.create_list(db, user, name="Finance")
        mismatch = alfred_agent.wrong_target(
            db, user, "delete_list",
            {"list": "Finance", "expected_title": "Health"})
        assert mismatch is not None
        assert "WRONG TARGET" in mismatch["error"]
        assert list_service.find_by_name(db, user, "Finance") is not None
    finally:
        db.close()


def test_the_two_edits_state_their_target():
    """Renaming the wrong list is quieter than deleting it and just as wrong."""
    assert "update_list" in alfred_tools.TARGETED_TOOL_NAMES
    assert "rename_section" in alfred_tools.TARGETED_TOOL_NAMES
