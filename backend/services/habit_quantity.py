"""Amounts on a habit: the arithmetic, in one place.

A quantified habit asks for a number rather than a tick — five pages, 2.5
km, eight glasses. The number is stored in THOUSANDTHS of the unit, never
as a float, because these columns get summed: a month of floats added up
for a total reads 46.99999999999999, and a tracker whose own arithmetic
visibly drifts is one nobody believes.

What this module deliberately does NOT decide is what an amount is worth.
A quantified habit pays exactly what every other habit pays, once, when the
occasion is kept — see HABIT_REWARD. Paying by the size of the number would
price the logging rather than the habit, and would reward a person for
rounding up, which is the one thing a record must never do.
"""
from __future__ import annotations

from typing import Optional

MILLI = 1000

# One unit is a thousand milli, so a million units is the ceiling. Ten
# thousand steps, three hundred pages and 42.195 km all fit with room to
# spare; "1e9 press-ups" is a typo, and storing it would make every chart
# after it unreadable.
MAX_MILLI = 1_000_000 * MILLI

ENTRY_MODES = ("auto", "manual", "all")
DEFAULT_ENTRY_MODE = "auto"


def to_milli(value) -> Optional[int]:
    """A user-facing amount -> thousandths. None for anything unreadable.

    Rounds rather than truncates: 0.3333 entered by hand should not become
    0.333 silently low every time, and the third decimal is already finer
    than anything a person counts.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        as_float = float(value)
    except (TypeError, ValueError):
        return None
    if as_float != as_float or as_float in (float("inf"), float("-inf")):
        return None
    return int(round(as_float * MILLI))


def from_milli(milli: Optional[int]) -> Optional[float]:
    """Thousandths -> a number to show. Kept exact to 3 decimals."""
    if milli is None:
        return None
    return round(int(milli) / MILLI, 3)


def is_quantified(habit) -> bool:
    return bool(getattr(habit, "goal_milli", None))


def goal_of(habit) -> int:
    """The per-occasion goal in milli. 0 for a plain done/not-done habit."""
    return max(0, int(getattr(habit, "goal_milli", None) or 0))


def step_of(habit) -> int:
    """What one tap adds, in milli.

    Falls back to the whole goal rather than to some fraction of it: a habit
    with no stated step is one where doing it is doing it, and inventing a
    tenth of the goal would make the button lie about what it did.
    """
    step = int(getattr(habit, "step_milli", None) or 0)
    if step > 0:
        return step
    return goal_of(habit)


def entry_mode_of(habit) -> str:
    mode = (getattr(habit, "entry_mode", None) or "").strip().lower()
    return mode if mode in ENTRY_MODES else DEFAULT_ENTRY_MODE


def default_tap_milli(habit) -> int:
    """What a plain "check in" means on this habit.

    `all` logs the whole goal in one tap; `auto` and `manual` add one step.
    Manual is typed in the UI, but something has to happen when a tap
    arrives from somewhere that cannot type — Alfred, or an old client —
    and a step is the honest reading of "I did some of it".
    """
    if entry_mode_of(habit) == "all":
        return goal_of(habit)
    return step_of(habit)


def completions_for(total_milli: int, goal_milli: int, target: int) -> int:
    """How many kept occasions an occasion's total amount justifies.

    `target` is times_per_period, so "2.5 km, three times a week" needs
    7.5 km across the week. That reads one 8 km run as three — the record
    cannot tell one long run from three short ones, and crediting the
    distance someone actually covered is the less wrong of the two
    mistakes. For the ordinary case, a target of one, this is simply
    "reached the goal".

    Derived from the total alone, with no hidden counter, which is what
    lets a correction downward un-keep a day as cleanly as logging kept it.
    """
    if goal_milli <= 0:
        return 0
    return min(max(1, int(target)), int(total_milli) // int(goal_milli))


def validate(goal=None, step=None, unit=None, entry_mode=None) -> dict:
    """Check a goal as a set, and return the columns to store.

    Raises ValueError with something a person could read. A goal of 0 or
    None clears the whole thing and the habit goes back to being a tick,
    which is the right way back out for someone who tried a number and
    decided against it.
    """
    goal_milli = to_milli(goal) if goal is not None else None
    if goal is not None and goal_milli is None:
        raise ValueError("That goal is not a number.")

    if goal is None or goal_milli == 0:
        # Cleared as a set: a step and a unit with nothing to measure are
        # fields that would quietly reappear if the goal ever came back.
        return {"goal_milli": None, "step_milli": None,
                "unit": None, "entry_mode": None}

    if goal_milli < 0:
        raise ValueError("A goal has to be more than nothing.")
    if goal_milli > MAX_MILLI:
        raise ValueError("That goal is too large to chart. Try a smaller one.")

    step_milli = to_milli(step) if step is not None else None
    if step is not None and step_milli is None:
        raise ValueError("That step is not a number.")
    if step_milli is not None:
        if step_milli <= 0:
            raise ValueError("A step has to add something.")
        if step_milli > goal_milli:
            # Otherwise one tap overshoots the goal and the step is a lie:
            # whatever it says, pressing it once finishes the habit.
            raise ValueError("A step cannot be larger than the goal.")

    mode = (entry_mode or "").strip().lower() or DEFAULT_ENTRY_MODE
    if mode not in ENTRY_MODES:
        raise ValueError("That is not a way of entering an amount.")

    clean_unit = (unit or "").strip()[:20] or None

    return {"goal_milli": goal_milli, "step_milli": step_milli,
            "unit": clean_unit, "entry_mode": mode}
