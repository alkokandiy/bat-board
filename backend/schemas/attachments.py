"""Contracts for attachments."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class AttachmentResponse(BaseModel):
    """What the browser is told about a stored file.

    `object_key` is deliberately absent. It is the store's business, and a
    key on the wire is a key that ends up in a log, a bug report or a URL.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    content_type: str
    size_bytes: int
    original_name: Optional[str] = None
    caption: Optional[str] = None
    transaction_id: Optional[int] = None
    created_at: datetime
    # Where to fetch it from — through this app, never from the bucket.
    url: str
