"""What the web app may ask about, and change, in how Alfred behaves."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class AlfredSettings(BaseModel):
    # Whether he may write first at all, beyond briefings and reminders.
    check_ins: bool
    # Whether he may move small late missions without being asked.
    acts_alone: bool
    # Whether he may do one piece of work a night without being asked.
    works_overnight: bool


class AlfredSettingsUpdate(BaseModel):
    check_ins: Optional[bool] = None
    acts_alone: Optional[bool] = None
    works_overnight: Optional[bool] = None


class AlfredActionOut(BaseModel):
    id: int
    said: str
    # auto: by himself. button: a tap in Telegram. chat: asked for in words.
    origin: str
    at: datetime
    undone: bool


class AlfredUndoOut(BaseModel):
    undone: List[str] = Field(default_factory=list)
    left_alone: List[str] = Field(default_factory=list)


class WorkRequest(BaseModel):
    """A mission to do, or a piece of work described in words."""
    mission_id: Optional[int] = None
    title: str = Field("", max_length=120)
    instructions: str = Field("", max_length=6000)


class WorkAgain(BaseModel):
    """The answer to his question, or what to do differently. Empty: just retry."""
    said: str = Field("", max_length=2000)


class WorkOut(BaseModel):
    id: int
    title: str
    status: str
    summary: Optional[str] = None
    mission_id: Optional[int] = None
    note_id: Optional[int] = None


class RegularWorkOut(BaseModel):
    id: int
    title: str
    days: str
    at: str


class WorkBoard(BaseModel):
    doing: List[WorkOut]
    ready: List[WorkOut]
    regular: List[RegularWorkOut]
