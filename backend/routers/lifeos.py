"""One read-only view of the board, for a client outside the browser.

The ONLY endpoint in this application that accepts a `bbpat_…` bearer. Every
other authenticated route resolves its user through `get_current_user`, which
decodes a JWT and therefore refuses a read token before any route code runs —
so the blast radius of such a token is this file, by construction rather than
by a list of blocked routes somebody has to maintain.
"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

import models
from dependencies import get_db, limiter, read_access_user
from services import lifeos_service

router = APIRouter(prefix="/api/lifeos", tags=["lifeos"])


@router.get("/summary")
@limiter.limit("60/minute")
def summary(
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(read_access_user),
):
    """Missions, habits, focus, countdowns, today's calendar, recent notes.

    Money is deliberately absent. A token living in a file on a laptop is not
    the right key for somebody's ledger; if that is ever wanted it should be
    its own scope, asked for on purpose.
    """
    return lifeos_service.summary(db, current_user)
