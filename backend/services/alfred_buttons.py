"""The buttons under Alfred's messages.

Only the shapes live here: what each button says and the short code it sends
back. What a code does is `alfred_actions`, and answering the tap is the
Telegram router. Telegram allows 64 bytes per code, so a code is a verb and
an id and never carries a title.
"""
from __future__ import annotations

from typing import List, Optional

from services import alfred_actions

LABEL_MAX = 22
MAX_MISSIONS = 4
MAX_HABITS = 6

SORT = "srt:go"
ALWAYS = "srt:always"


def _short(text: str) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= LABEL_MAX else text[:LABEL_MAX - 1].rstrip() + "…"


def button(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


def undo(action_id: int, text: str = "Undo") -> dict:
    return button(text, f"undo:{action_id}")


def undo_label(title: str) -> str:
    return f"↩ Undo: {_short(title)}"


def mission_row(number: int, mission) -> List[dict]:
    """Numbered, because the message above it is: a title would be cut off."""
    return [button(f"✓ {number}", f"act:done:{mission.id}"),
            button(f"{number} → tomorrow", f"act:tomorrow:{mission.id}")]


def hand_over(mission) -> dict:
    """Give it to him. If it is not his kind of work he says so."""
    return button("Alfred, you do it", f"job:do:{mission.id}")


def decide_rows(mission) -> List[List[dict]]:
    """For a mission that keeps being put off: every honest answer, one tap each."""
    return [[button("Done", f"act:done:{mission.id}"),
             button("Tomorrow", f"act:tomorrow:{mission.id}")],
            [button("Next week", f"act:week:{mission.id}"),
             button("Drop it", f"act:drop:{mission.id}")],
            [hand_over(mission)]]


def habit_rows(habits) -> List[List[dict]]:
    """Two to a row. A habit that needs a number has no honest one-tap button."""
    out = []
    for h in [h for h in habits if alfred_actions.can_tick(h)][:MAX_HABITS]:
        out.append(button(f"{alfred_actions.tap_label(h)} {_short(h.name)}",
                          f"act:tick:{h.id}"))
    return [out[i:i + 2] for i in range(0, len(out), 2)]


def keyboard(rows: List[List[dict]]) -> Optional[dict]:
    rows = [r for r in rows if r]
    return {"inline_keyboard": rows} if rows else None
