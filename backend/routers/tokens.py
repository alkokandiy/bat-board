"""Managing read-only access tokens.

Every route here requires a normal login. A read token cannot mint, list or
revoke tokens — including itself — because it never reaches
`get_current_active_user` at all. That is the point: a stolen read token is a
window, not a door.
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

import models
from dependencies import get_current_active_user, get_db, limiter
from services import pat_service

router = APIRouter(prefix="/api/account/tokens", tags=["tokens"])


class TokenCreate(BaseModel):
    name: Optional[str] = None
    expires_at: Optional[datetime] = None
    # Opt-in, and false by default: a token that can read somebody's ledger is
    # a decision, not a default.
    include_finance: bool = False


class TokenResponse(BaseModel):
    id: int
    name: str
    token_prefix: Optional[str]
    scope: str
    created_at: datetime
    last_used_at: Optional[datetime]
    expires_at: Optional[datetime]
    revoked: bool


class TokenCreated(TokenResponse):
    # Returned by the creating call and never again — the server keeps only a
    # hash. A token that can be re-read is a token a stolen backup hands over.
    token: str


def _to_response(pat: models.BatPersonalAccessToken) -> dict:
    return {
        "id": pat.id,
        "name": pat.name,
        "token_prefix": pat.token_prefix,
        "scope": pat.scope,
        "created_at": pat.created_at,
        "last_used_at": pat.last_used_at,
        "expires_at": pat.expires_at,
        "revoked": bool(pat.revoked),
    }


@router.get("", response_model=List[TokenResponse])
def list_tokens(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Read tokens only. The Telegram link is not an API token and is not
    listed here, so a settings screen cannot sever it by accident."""
    return [_to_response(p) for p in pat_service.list_read_tokens(db, current_user)]


@router.post("", response_model=TokenCreated, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def create_token(
    request: Request,
    payload: TokenCreate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        pat, raw = pat_service.create_read_token(
            db, current_user, payload.name or "", payload.expires_at,
            include_finance=payload.include_finance)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {**_to_response(pat), "token": raw}


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("30/minute")
def revoke_token(
    request: Request,
    token_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Revoke, not delete. The row stays so the list can still answer "this one
    was revoked", which is what somebody needs after losing a laptop."""
    if not pat_service.revoke(db, current_user, token_id):
        raise HTTPException(status_code=404, detail="No such token")
    return None
