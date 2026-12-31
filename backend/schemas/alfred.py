"""What the web app may ask about, and change, in how Alfred behaves."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class AlfredSettings(BaseModel):
    # Whether he may write first at all, beyond briefings and reminders.
    check_ins: bool
    # Whether he may move small late missions without being asked.
    acts_alone: bool


class AlfredSettingsUpdate(BaseModel):
    check_ins: Optional[bool] = None
    acts_alone: Optional[bool] = None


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
