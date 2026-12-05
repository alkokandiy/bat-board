"""Attachment endpoints. Thin, like every router here.

The bytes are served back **through this app**, not from a public URL. The
bucket has no public access, which means a receipt cannot be reached by
anyone who has not signed in as its owner — including by someone who
guesses a key. Streaming a few hundred kilobytes through the app is the
price of that, and it is a price worth paying for a photo of somebody's
spending.
"""

from typing import List, Optional

from fastapi import (APIRouter, Depends, File, Form, HTTPException, Request,
                     Response, UploadFile, status)
from sqlalchemy.orm import Session

import models
from dependencies import get_current_active_user, get_db, limiter
from schemas.attachments import AttachmentResponse
from services import attachment_service, object_store

router = APIRouter(prefix="/api/attachments", tags=["attachments"])


def _response(row: models.Attachment) -> AttachmentResponse:
    return AttachmentResponse(
        id=row.id, content_type=row.content_type, size_bytes=row.size_bytes,
        original_name=row.original_name, caption=row.caption,
        transaction_id=row.transaction_id, created_at=row.created_at,
        url=f"/api/attachments/{row.id}/file",
    )


@router.get("/available")
def attachments_available(
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Whether a file can be kept at all.

    The UI asks before offering a camera button: an upload control that
    always fails is worse than no upload control.
    """
    return {"available": object_store.is_configured()}


@router.post("", response_model=AttachmentResponse,
             status_code=status.HTTP_201_CREATED)
@limiter.limit("30/minute")
async def upload(
    request: Request,
    file: UploadFile = File(...),
    transaction_id: Optional[int] = Form(None),
    caption: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    data = await file.read()
    try:
        row = attachment_service.attach(
            db, current_user, data=data,
            content_type=(file.content_type or "").lower(),
            original_name=file.filename,
            transaction_id=transaction_id, caption=caption)
    except object_store.StorageNotConfigured:
        raise HTTPException(status_code=503,
                            detail="Attachments are not set up on this server")
    except object_store.StorageError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except attachment_service.AttachmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _response(row)


@router.get("/{attachment_id}/file")
def download(
    attachment_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        found = attachment_service.fetch(db, current_user, attachment_id)
    except object_store.StorageError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    if found is None:
        raise HTTPException(status_code=404, detail="No such attachment")
    data, content_type, row = found
    return Response(
        content=data, media_type=content_type,
        headers={
            # inline, so a receipt opens rather than landing in Downloads.
            "Content-Disposition": f'inline; filename="receipt-{row.id}"',
            # Private: it is somebody's spending, and a shared cache holding
            # it would serve it to the next person through the same proxy.
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.get("/transaction/{transaction_id}", response_model=List[AttachmentResponse])
def for_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    return [_response(a) for a in
            attachment_service.for_transaction(db, current_user, transaction_id)]


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(
    attachment_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if not attachment_service.remove(db, current_user, attachment_id):
        raise HTTPException(status_code=404, detail="No such attachment")
