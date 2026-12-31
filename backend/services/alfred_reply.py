"""What happens to Alfred's words between the model and the person.

The instructions ask for short, true, plain replies. This is the part that does
not depend on being asked: a claim of a change is checked against the tools that
actually ran, and stock closers are cut.
"""

from __future__ import annotations

import re
from typing import List, Tuple

# Tools that only look. Everything else changes something, so a new tool counts
# as a change until it is named here: the wrong way round would let a false
# "done" through.
_READS = ("list_", "get_", "find_", "show_", "review_", "suggest_", "reminder_history",
          "alfred_recall", "alfred_list", "web_search")

_CLAIM = re.compile(
    r"\bI(?:'ve|’ve| have)\s+(?:now\s+|also\s+|just\s+|already\s+)?"
    r"(?:added|created|set|updated|deleted|removed|moved|marked|logged|scheduled|"
    r"cancelled|canceled|recorded|renamed|started|stopped|put|saved|changed|dropped|"
    r"merged|combined|rescheduled|ticked)\b"
    r"|^done\b(?=\s*(?:[.,:!—-]|$))|^(?:added|created|updated|deleted|removed|moved|marked|logged|scheduled|"
    r"recorded|renamed|started|stopped|saved|changed|dropped|merged|combined|"
    r"rescheduled|ticked)\b(?!\s*\?)",
    re.IGNORECASE)

# Asking for the confirmation in his own words. Nothing is waiting behind them,
# so the person's YES lands on nothing.
_FAKE_GATE = re.compile(r"\breply\s+(?:with\s+)?[\"'“]?yes\b|\barmed\b", re.IGNORECASE)

CHECK_NOTE = (
    "[SYSTEM CHECK: your draft says something was changed or is waiting for a YES, "
    "but no tool that changes anything has run in this reply. If they asked for it, "
    "call the tool now. If it was done earlier, or cannot be done, say that plainly. "
    "Do not mention this check.]")

NOTHING_ARMED_REPLY = "I didn't manage that, and nothing was deleted. Tell me again which ones should go."


def changed_anything(executed: List[Tuple[str, dict]]) -> bool:
    return any(not name.startswith(_READS) and not (result or {}).get("error")
               for name, result in executed)


def fakes_a_gate(text: str) -> bool:
    return bool(_FAKE_GATE.search(text or ""))


def unbacked_claim(text: str, executed: List[Tuple[str, dict]]) -> bool:
    """Does this say something happened that did not?"""
    if fakes_a_gate(text):
        return True            # the real confirmation never passes through here
    return bool(_CLAIM.search((text or "").strip())) and not changed_anything(executed)


# Whole sentences that carry nothing, only when they come last.
_CLOSERS = re.compile(
    r"^(?:is there anything else\b.*|anything else\?|(?:please )?let me know (?:if|when|whenever)\b.*|"
    r"(?:shall|can|may) I (?:assist|help) you (?:with|further)\b.*|either way is fine\.?|"
    r"I(?:'m| am| will be|'ll be) here (?:if|when|whenever)\b.*|"
    r"(?:just )?say the word\b.*|as you (?:wish|see fit)\.?)$",
    re.IGNORECASE)

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _without_closers(text: str) -> str:
    out = text.rstrip()
    while True:
        cut = [m.end() for m in _SENTENCE_END.finditer(out)]
        if not cut:
            return out           # one sentence left: whatever it is, it stays
        last = out[cut[-1]:]
        if not _CLOSERS.match(last.strip()):
            return out
        out = out[:cut[-1]].rstrip()


def tidy(text: str) -> str:
    """The reply without its stock ending. Never empty if it was not."""
    return _without_closers(text or "")


_ASKS_FOR_A_DATE = re.compile(
    r"^(?:to give (?:this|it|that)\b.*?,\s*)?(?:shall|would you like|do you want|do you have|should)\b"
    r".*\b(?:date|cue|trigger|traction)\b.*\?$", re.IGNORECASE)


def for_context(text: str, address: str) -> str:
    """An old reply as he should see it, so he does not copy its habits.

    A model imitates the conversation it is in. A history that ends every
    line with their name and "shall we set a date?" would teach him to go on
    doing it whatever the instructions say.
    """
    out = _without_closers(text or "")
    parts = _SENTENCE_END.split(out)
    if len(parts) > 1 and _ASKS_FOR_A_DATE.match(parts[-1].strip()):
        out = out[:out.rindex(parts[-1])].rstrip()
    names = "|".join(re.escape(n) for n in (address, "sir") if n)
    return re.sub(rf",\s*(?:{names})(?=\s*(?:[.!?—]|$))", "", out)
