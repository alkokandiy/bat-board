"""Contracts for the library. Amounts cross the wire as plain numbers.

Thousandths are an internal representation chosen so a month of amounts can be
summed without drifting. Asking a caller to send 4000 and calling it "four
pages" is how somebody books a thousandth of what they meant, so the boundary
speaks in the unit the person speaks in.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class MaterialCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    unit: str = Field(min_length=1, max_length=40)
    kind: str = Field(default="book", max_length=40)
    author: Optional[str] = Field(default=None, max_length=200)
    # None is a real answer: a course that keeps adding videos has no length.
    total: Optional[float] = None
    opening: Optional[float] = None


class MaterialUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=40)
    kind: Optional[str] = Field(default=None, max_length=40)
    author: Optional[str] = Field(default=None, max_length=200)
    total: Optional[float] = None
    opening: Optional[float] = None
    archived: Optional[bool] = None


class MaterialHabit(BaseModel):
    """The habit moving this, flattened — the card shows both or neither."""
    id: int
    name: str
    goal: Optional[float] = None
    unit: Optional[str] = None
    linked_on: Optional[str] = None
    streak: int = 0


class MaterialResponse(BaseModel):
    id: int
    title: str
    kind: str
    author: Optional[str]
    unit: str
    total: Optional[float]
    opening: Optional[float]
    done: float
    remaining: Optional[float]
    percent: Optional[int]
    finished: bool
    archived: bool
    habit: Optional[MaterialHabit]
    cover_url: Optional[str]
    created_at: datetime


class LinkHabit(BaseModel):
    habit_id: int


class NewHabitForMaterial(BaseModel):
    """A habit made for a material, in one call.

    There is no `unit`: it is the material's. Asking for it here would let
    the two disagree, and the mismatch is the one refusal a person cannot
    do anything about from this screen.
    """
    name: str = Field(min_length=1, max_length=120)
    goal: float = Field(gt=0)
    frequency: str = "daily"
    step: Optional[float] = Field(default=None, gt=0)
    entry_mode: str = "auto"
    cue: Optional[str] = Field(default=None, max_length=200)
    minimum_viable: Optional[str] = Field(default=None, max_length=200)
    # A string, exactly as POST /api/habits takes it. Two shapes for one
    # concept is how a client ends up working against one route and not the
    # other.
    weekdays: Optional[str] = Field(default=None, max_length=32)
    day_of_month: Optional[int] = Field(default=None, ge=1, le=31)
    interval_days: Optional[int] = Field(default=None, ge=1, le=365)
    times_per_period: Optional[int] = Field(default=None, ge=1, le=50)
    target_date: Optional[datetime] = None
