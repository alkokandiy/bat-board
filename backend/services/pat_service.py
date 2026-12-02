"""Read-only access tokens: minting, listing, revoking, resolving.

A token exists so a program the user runs — a desktop client, a script — can
read their board without holding their password and without a login that
expires every hour.

Two properties do the security work here, and both are structural rather than
vigilant:

**A read token cannot reach any route that did not ask for it.** Every
authenticated endpoint resolves its user through `get_current_user`, which
decodes a JWT; `bbpat_…` is not a JWT, so it fails there before route code
runs. Only an endpoint that explicitly depends on `read_token_user` accepts
one. A write route added next year is safe without anyone remembering.

**The plaintext exists once.** It is returned by the call that creates it and
never stored — only a SHA-256 of it, which is what every later request is
matched against. Losing it means minting another, which is the correct
trade: a token that can be re-read is a token a stolen backup hands over.
"""

import hashlib
import secrets
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

import models

PREFIX = "bbpat_"
# 32 bytes of urlsafe randomness — 43 characters, ~256 bits. Long enough that
# guessing is not a threat model worth modelling.
_ENTROPY_BYTES = 32
# Enough of the token to recognise it in a list, far too little to use.
_DISPLAY_CHARS = 8

SCOPE_READ = "read"
# The board WITHOUT money, and the board WITH it. Two scopes rather than one,
# because a token that lives in a plaintext file on a laptop is not obviously
# the right key for somebody's ledger — so seeing the ledger is a thing you
# opt into per token, visibly, rather than a thing every token happens to do.
SCOPE_READ_FINANCE = "read:finance"
READ_SCOPES = (SCOPE_READ, SCOPE_READ_FINANCE)
SCOPE_TELEGRAM = "telegram"

MAX_NAME = 60
MAX_TOKENS_PER_USER = 10


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _is_live(pat: models.BatPersonalAccessToken, now: datetime) -> bool:
    if pat.revoked:
        return False
    expires = pat.expires_at
    if expires is None:
        return True
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return expires > now


def create_read_token(db: Session, user: models.BatAccount, name: str,
                      expires_at: Optional[datetime] = None,
                      include_finance: bool = False) -> tuple:
    """Mint one. Returns (row, plaintext) — the plaintext is never stored."""
    name = (name or "").strip() or "Read-only token"
    if len(name) > MAX_NAME:
        raise ValueError(f"A token name is at most {MAX_NAME} characters")

    live = [p for p in list_read_tokens(db, user)
            if _is_live(p, datetime.now(timezone.utc))]
    if len(live) >= MAX_TOKENS_PER_USER:
        raise ValueError(
            f"That is {MAX_TOKENS_PER_USER} live tokens already — revoke one first.")

    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise ValueError("That expiry has already passed")

    raw = PREFIX + secrets.token_urlsafe(_ENTROPY_BYTES)
    pat = models.BatPersonalAccessToken(
        name=name,
        token_hash=hash_token(raw),
        scope=SCOPE_READ_FINANCE if include_finance else SCOPE_READ,
        token_prefix=raw[:len(PREFIX) + _DISPLAY_CHARS],
        expires_at=expires_at.replace(tzinfo=None) if expires_at else None,
        telegram_chat_id=None,
        owner_id=user.id,
    )
    db.add(pat)
    db.commit()
    db.refresh(pat)
    return pat, raw


def list_read_tokens(db: Session, user: models.BatAccount) -> list:
    """Every read token this user has, revoked ones included.

    Revoked rows are kept and shown: "this token was revoked on Tuesday" is
    the answer somebody needs after a laptop goes missing, and deleting the
    row destroys it.
    """
    return (db.query(models.BatPersonalAccessToken)
            .filter(models.BatPersonalAccessToken.owner_id == user.id,
                    models.BatPersonalAccessToken.scope.in_(READ_SCOPES))
            .order_by(models.BatPersonalAccessToken.id.desc())
            .all())


def revoke(db: Session, user: models.BatAccount, token_id: int) -> bool:
    """Revoke one of this user's READ tokens. Telegram tokens are not reachable
    here — unlinking Telegram is its own flow, and a settings screen for API
    tokens must not be able to sever it by accident."""
    pat = (db.query(models.BatPersonalAccessToken)
           .filter(models.BatPersonalAccessToken.id == token_id,
                   models.BatPersonalAccessToken.owner_id == user.id,
                   models.BatPersonalAccessToken.scope.in_(READ_SCOPES))
           .first())
    if pat is None:
        return False
    pat.revoked = True
    db.commit()
    return True


def resolve_read_token(db: Session, raw: str) -> Optional[tuple]:
    """(user, scope) behind a `bbpat_…` bearer, or None.

    The scope comes back with the user because the one endpoint that accepts
    these tokens shows strictly more to a `read:finance` token than to a
    `read` one, and that decision has to be made from the token rather than
    from the account.

    None for: the wrong shape, an unknown token, a revoked one, an expired
    one, a Telegram-scoped one presented as a bearer, or an inactive account.
    Every one of those is a 401 to the caller — distinguishing them in the
    response would tell an attacker which guess was closer.
    """
    if not raw or not raw.startswith(PREFIX):
        return None

    now = datetime.now(timezone.utc)
    pat = (db.query(models.BatPersonalAccessToken)
           .filter(models.BatPersonalAccessToken.token_hash == hash_token(raw),
                   models.BatPersonalAccessToken.scope.in_(READ_SCOPES))
           .first())
    if pat is None or not _is_live(pat, now):
        return None

    user = (db.query(models.BatAccount)
            .filter(models.BatAccount.id == pat.owner_id).first())
    if user is None or not user.is_active:
        return None

    pat.last_used_at = now
    scope = pat.scope
    db.commit()
    return user, scope
