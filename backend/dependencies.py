"""Shared FastAPI dependencies for bat-board routers.

Canonical location for cross-domain dependencies. Re-exports the auth
and database dependencies so routers import from here instead of
reaching into auth.py / database.py directly.
"""

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from slowapi import Limiter
from sqlalchemy.orm import Session

import models
from auth import (decode_token, get_current_active_user,  # noqa: F401
                  get_current_user, get_user_for_token)
from services import pat_service
from database import get_db  # noqa: F401

# Single shared Limiter instance. main.py wires this exact object into
# app.state.limiter — slowapi enforces limits via request.app.state.limiter,
# so routers MUST use this instance (not their own) or limits silently no-op.
def client_ip(request: Request) -> str:
    """Rate-limit key: the real client IP.

    In production every request arrives via Railway's edge proxy, so
    request.client.host is the proxy and per-IP limits became one global
    budget shared by all users. The proxy appends the address it saw as the
    LAST X-Forwarded-For entry; earlier entries are client-controlled, so
    only the last one is trusted.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "unknown"


limiter = Limiter(key_func=client_ip)


def get_user_by_telegram_chat_id(chat_id: str, db: Session) -> models.BatAccount | None:
    """Resolve "which bat-board user sent this Telegram message".

    Looks up the active (not revoked) PAT by telegram_chat_id. The security
    boundary is the webhook secret proving Telegram origin plus Telegram's
    own unforgeable chat_id — no per-request bearer validation needed.
    Updates last_used_at on every successful resolution.
    """
    pat = (
        db.query(models.BatPersonalAccessToken)
        .filter(
            models.BatPersonalAccessToken.telegram_chat_id == chat_id,
            models.BatPersonalAccessToken.revoked.is_(False),
        )
        .first()
    )
    if pat is None:
        return None
    user = db.query(models.BatAccount).filter(models.BatAccount.id == pat.owner_id).first()
    if user is None or not user.is_active:
        return None
    pat.last_used_at = datetime.now(timezone.utc)
    db.commit()
    return user


def read_access(
    request: Request,
    db: Session = Depends(get_db),
) -> tuple:
    """(user, may_see_finance) for a read-only endpoint.

    A tuple rather than a bare user because the one endpoint that takes these
    tokens shows strictly more to a `read:finance` token than to a `read` one,
    and that has to be decided from the TOKEN, not from the account — the
    account can see its own money either way; the question is whether this
    particular token may.

    A normal browser login sees everything, as it always has.
    """
    """The user behind EITHER a normal JWT or a read-only `bbpat_…` bearer.

    Used by read-only endpoints that a program outside the browser may call.
    Deliberately a SEPARATE dependency rather than a branch inside
    `get_current_user`: every other authenticated route resolves its user
    there, which decodes a JWT, so a `bbpat_` string fails before any route
    code runs. A read token therefore reaches only endpoints that opted in by
    name, and a write route added later is safe without anyone remembering to
    block it.

    The JWT path is tried first and unchanged, so the browser keeps working
    exactly as before and a read token is never the reason a session breaks.
    """
    header = request.headers.get("authorization") or ""
    scheme, _, credential = header.partition(" ")
    if scheme.lower() != "bearer" or not credential:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if credential.startswith(pat_service.PREFIX):
        resolved = pat_service.resolve_read_token(db, credential)
        if resolved is None:
            # Unknown, revoked, expired, wrong scope and inactive are all one
            # answer on purpose: saying which would tell a caller how close a
            # guess was.
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user, scope = resolved
        return user, scope == pat_service.SCOPE_READ_FINANCE

    token_data = decode_token(credential)
    if token_data is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = get_user_for_token(db, token_data)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user, True
