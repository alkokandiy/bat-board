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
from dependencies import get_db, limiter, read_access
from services import lifeos_service

router = APIRouter(prefix="/api/lifeos", tags=["lifeos"])


@router.get("/summary")
@limiter.limit("60/minute")
def summary(
    request: Request,
    db: Session = Depends(get_db),
    access: tuple = Depends(read_access),
):
    """Missions, habits, focus, countdowns, today's calendar, recent notes —
    and money only for a token that was granted it.

    `read` sees the board. `read:finance` sees the board and the ledger. A
    token living in a file on a laptop is not obviously the right key for
    somebody's money, so seeing it is opted into per token rather than
    something every token happens to do.
    """
    user, may_see_finance = access
    return lifeos_service.summary(db, user, include_finance=may_see_finance)
