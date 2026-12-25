"""What the debrief sends."""
from typing import List, Optional

from pydantic import BaseModel


class DebriefMission(BaseModel):
    id: int
    title: str
    priority: str
    due_date: Optional[str] = None


class DebriefHabit(BaseModel):
    id: int
    name: str
    kept: int
    # None where no number of days was promised for this span.
    asked: Optional[int] = None
    rested: int
    last_day_state: str


class DebriefFocus(BaseModel):
    date: str
    minutes: int


class DebriefResponse(BaseModel):
    span: str
    start: str
    end: str
    is_today: bool
    done: List[DebriefMission]
    left: List[DebriefMission]
    habits: List[DebriefHabit]
    focus: List[DebriefFocus]
