"""Attaching a file to a record, and getting it back.

Everything about *who may see what* is answered here, against the database,
before an object key ever reaches the store. The store knows nothing about
users by design.

Three rules worth stating, because each one is a way this could go wrong
quietly:

- **The object key is generated, never derived from anything the person
  typed.** A filename is user input, and user input in a path is how one
  person's upload lands on another person's object.
- **An image is re-encoded on the way in.** It caps the size, and it strips
  EXIF — which on a phone photo includes the GPS coordinates of where it was
  taken. Nobody attaching a receipt is consenting to store their location.
- **The database row is written only after the bytes are stored.** The other
  order leaves a row pointing at nothing, which looks to the owner exactly
  like a lost receipt.
"""

import io
import os
import uuid
from typing import Optional, Tuple

from sqlalchemy.orm import Session

import models
from services import object_store

# What a receipt can be. Narrow on purpose: this list is also what the app
# promises it can display, and anything else is a download masquerading as a
# receipt.
ALLOWED = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/heic": ".heic",
    "image/heif": ".heif",
    "application/pdf": ".pdf",
}

# Before re-encoding. A modern phone photo is 3–8 MB; this leaves room for a
# scan without accepting a video somebody renamed.
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

# After re-encoding. A receipt has to be readable, not archival: 2000px on the
# long edge is legible text on any screen, at roughly a tenth of the bytes.
MAX_EDGE_PX = 2000
JPEG_QUALITY = 85


class AttachmentError(ValueError):
    """Something about the file itself is wrong. Shown to the person."""


def _extension(content_type: str) -> str:
    return ALLOWED[content_type]


def normalise_image(data: bytes, content_type: str) -> Tuple[bytes, str]:
    """Shrink and re-encode a photo. Returns the bytes to store and their type.

    Anything that is not an image Pillow can open is passed through untouched
    — a PDF is already a document, and re-encoding it would be destructive.

    A failure to open is not an error here: it means Pillow cannot read this
    format (HEIC, without the plugin), and storing the original is the right
    answer. The upload was already checked against ALLOWED.
    """
    if content_type == "application/pdf":
        return data, content_type

    try:
        from PIL import Image, ImageOps
    except ImportError:                       # pragma: no cover - Pillow is a dep
        return data, content_type

    try:
        image = Image.open(io.BytesIO(data))
        # Honour the orientation flag before discarding it with the rest of
        # the EXIF, or every photo taken sideways is stored sideways.
        image = ImageOps.exif_transpose(image)
        image.thumbnail((MAX_EDGE_PX, MAX_EDGE_PX))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        return out.getvalue(), "image/jpeg"
    except Exception:
        return data, content_type


def _transaction_of(db: Session, user: models.BatAccount, transaction_id: int):
    return (db.query(models.FinanceTransaction)
            .filter(models.FinanceTransaction.id == transaction_id,
                    models.FinanceTransaction.owner_id == user.id)
            .first())


def attach(db: Session, user: models.BatAccount, *, data: bytes,
           content_type: str, original_name: Optional[str] = None,
           transaction_id: Optional[int] = None,
           caption: Optional[str] = None) -> models.Attachment:
    if not object_store.is_configured():
        raise object_store.StorageNotConfigured("No object store is configured")
    if content_type not in ALLOWED:
        raise AttachmentError("That kind of file cannot be attached")
    if not data:
        raise AttachmentError("The file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise AttachmentError("That file is too large")

    if transaction_id is not None:
        # Checked against the owner, not merely for existence: attaching to
        # somebody else's row would disclose the attachment to them.
        if _transaction_of(db, user, transaction_id) is None:
            raise AttachmentError("No such record")

    stored, stored_type = normalise_image(data, content_type)
    key = f"receipts/{user.id}/{uuid.uuid4().hex}{_extension(stored_type)}"

    # Bytes first. A row written before the upload succeeds points at nothing,
    # which to its owner is indistinguishable from a lost receipt.
    object_store.put(key, stored, stored_type)

    row = models.Attachment(
        object_key=key, content_type=stored_type, size_bytes=len(stored),
        original_name=(os.path.basename(original_name) if original_name else None),
        caption=caption, transaction_id=transaction_id, owner_id=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get(db: Session, user: models.BatAccount, attachment_id: int) -> Optional[models.Attachment]:
    return (db.query(models.Attachment)
            .filter(models.Attachment.id == attachment_id,
                    models.Attachment.owner_id == user.id)
            .first())


def fetch(db: Session, user: models.BatAccount, attachment_id: int) -> Optional[Tuple[bytes, str, models.Attachment]]:
    """The bytes themselves, for someone who owns them."""
    row = get(db, user, attachment_id)
    if row is None:
        return None
    data, _ = object_store.get(row.object_key)
    return data, row.content_type, row


def for_transaction(db: Session, user: models.BatAccount, transaction_id: int):
    return (db.query(models.Attachment)
            .filter(models.Attachment.owner_id == user.id,
                    models.Attachment.transaction_id == transaction_id)
            .order_by(models.Attachment.id)
            .all())


def for_transactions(db: Session, user: models.BatAccount, transaction_ids):
    """Every attachment for a set of rows, in one query.

    The ledger renders a month at a time; asking per row would be hundreds of
    queries to draw one screen.
    """
    ids = [int(i) for i in transaction_ids]
    if not ids:
        return {}
    out = {}
    for row in (db.query(models.Attachment)
                .filter(models.Attachment.owner_id == user.id,
                        models.Attachment.transaction_id.in_(ids))
                .order_by(models.Attachment.id).all()):
        out.setdefault(row.transaction_id, []).append(row)
    return out


def remove(db: Session, user: models.BatAccount, attachment_id: int) -> bool:
    """Delete the row, then the object.

    This order on purpose, the opposite of attaching: the row is what makes
    the file reachable, so removing it first means no request can ever find a
    key whose object is already gone. A store failure afterwards leaves an
    unreferenced object, which costs a fraction of a cent and nothing else.
    """
    row = get(db, user, attachment_id)
    if row is None:
        return False
    key = row.object_key
    db.delete(row)
    db.commit()
    try:
        object_store.delete(key)
    except object_store.StorageError:
        pass
    return True
