"""The work track was removed on 2026-11-21. It should not half-exist.

Removing a feature is not one commit. Three things outlived this one, and all
three were the kind that rot quietly:

- `_confirmation_template` still mapped `delete_work_task` to "work task".
  Dead rather than dangerous — no such tool existed to arm it — but it is a
  codebase still believing in a track its own schema has dropped.
- `models.py` kept the section header, the rationale paragraph and two
  constants (`WORK_STATUSES`, `WORK_NOTE_KINDS`) after the classes beneath
  them were deleted, so the file read as though the domain were still there.
- The system prompt's HAND-WRITTEN inventory of the board sat beside the
  GENERATED one. It had already drifted in the other direction: it omitted
  lists, sections, briefings and reminders, which Alfred has had tools for
  since phase F. Two inventories means the wrong one is authoritative
  whenever a reader happens to see it first.

So: an invariant, not three deletions. Migrations are deliberately exempt —
`036_remove_work_track.py` and its predecessors must keep naming the tables
they drop, or they stop running on a database that still has them. Test
docstrings are exempt too: they narrate incidents that really happened, and
rewriting history to flatter the current schema is how a project forgets why
its own guards exist.
"""

import pathlib

import pytest

from services import alfred_agent, alfred_tools

BACKEND = pathlib.Path(__file__).resolve().parent.parent

# Identifiers, not the bare word "work" — that would catch "workers",
# "working" and "framework" and teach everyone to ignore this test.
DEAD_NAMES = [
    "work_task", "bat_work_", "work_service", "work_enabled", "work_blocked",
    "WORK_STATUSES", "WORK_NOTE_KINDS", "delete_work_task",
]

# Prose drifts as readily as code, and the worst instance of it was a
# user-facing one: the Telegram /help text told people Alfred had the run of
# "the work track" months after the tables were dropped. Phrases, not the bare
# word "corporate": `briefings.py` filters "corporate self-congratulation" out
# of news feeds, which is a different sense of the word and is not going
# anywhere.
DEAD_PHRASES = [
    "work track", "work-track", "work task", "work note", "corporate track",
    "corporate / work", "work tools",
]


def _production_sources():
    """Every .py the app actually runs, migrations and tests aside."""
    for path in BACKEND.rglob("*.py"):
        rel = path.relative_to(BACKEND)
        parts = rel.parts
        if parts[0] in ("tests", "alembic", ".venv") or "__pycache__" in parts:
            continue
        yield rel, path.read_text()


def test_no_production_module_still_names_the_work_track():
    offenders = []
    for rel, text in _production_sources():
        for lineno, line in enumerate(text.splitlines(), 1):
            for name in DEAD_NAMES:
                if name in line:
                    offenders.append(f"{rel}:{lineno} {name}")
    assert not offenders, (
        "the work track was removed; these still refer to it:\n  "
        + "\n  ".join(offenders))


def test_no_production_module_still_describes_the_work_track_in_prose():
    """Comments and strings, where the drift actually lived."""
    offenders = []
    for rel, text in _production_sources():
        for lineno, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            for phrase in DEAD_PHRASES:
                if phrase in low:
                    offenders.append(f"{rel}:{lineno} {phrase!r}")
    assert not offenders, (
        "the work track was removed; these still talk about it:\n  "
        + "\n  ".join(offenders))


def test_the_telegram_help_does_not_promise_it():
    """It is read by real users, so a stale promise here is the worst kind.

    Asserted on the module text rather than by sending /help: the point is
    that the sentence is gone from the source somebody edits, and a rendered
    message would also drag in a chat id and a bot token.
    """
    text = (BACKEND / "routers" / "telegram.py").read_text().lower()
    assert "work track" not in text
    assert "just talk to me. tell me what to add" in text, (
        "the help sentence moved; update this test rather than deleting it")


def test_the_confirmation_template_offers_no_work_task():
    """It is reached by action_type, so a stale key is a reachable branch."""
    assert "work" not in alfred_agent._confirmation_template(
        "delete_work_task", "whatever").lower()


def test_the_removal_migration_still_names_what_it_drops():
    """The exemption, asserted — so nobody 'tidies' the migration next."""
    text = (BACKEND / "alembic" / "versions"
            / "036_remove_work_track.py").read_text()
    assert "bat_work_tasks" in text
    assert "work_enabled" in text


# --- one inventory, not two ------------------------------------------------


def test_the_prompt_does_not_hand_write_what_the_board_holds():
    """The enumeration that had already drifted."""
    assert "countdowns, calendar events, and logs" not in alfred_agent.IDENTITY_CORE
    assert "it holds missions, habits" not in alfred_agent.IDENTITY_CORE


def test_the_prompt_still_gets_the_generated_inventory():
    """Dropping the hand-written list is only safe because this one is sent."""
    assert "{capabilities}" in alfred_agent.IDENTITY_CORE


@pytest.mark.parametrize("group", [g for g, _ in alfred_tools.CAPABILITY_GROUPS])
def test_every_capability_group_reaches_the_summary(group):
    """What replaced the hand-written sentence covers the whole registry.

    `capability_summary` is generated and its groups are asserted complete at
    import time; this is the other half — that the text actually carries them.
    """
    assert group in alfred_tools.capability_summary()
