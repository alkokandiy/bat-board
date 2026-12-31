"""Telegram linking + messaging helpers.

Plain importable functions — no FastAPI request/response objects.
Phase 2B will reuse send_telegram_message for Alfred's actual responses.
"""

import hashlib
import json
from dataclasses import dataclass
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

import httpx
import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from services.telegram_format import strip_markdown, to_telegram_html

logger = structlog.get_logger()

LINK_CODE_TTL = timedelta(minutes=5)
# Brute-force guard for 6-digit codes: failed attempts per chat per window.
LINK_MAX_FAILURES = 5
LINK_FAILURE_WINDOW = timedelta(minutes=10)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(dt: datetime) -> datetime:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def generate_link_code(
    db: Session,
    current_user: models.BatAccount,
) -> Tuple[str, datetime]:
    """Create a 6-digit linking code for the user. Returns (plain_code, expires_at).

    The plain code is returned ONCE to the browser caller; only its
    SHA-256 hash is stored. Any previous codes for this user are replaced.
    """
    db.query(models.BatTelegramLinkCode).filter(
        models.BatTelegramLinkCode.owner_id == current_user.id
    ).delete()

    code = f"{secrets.randbelow(1_000_000):06d}"
    expires_at = _utcnow() + LINK_CODE_TTL
    db.add(
        models.BatTelegramLinkCode(
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            expires_at=expires_at,
            owner_id=current_user.id,
        )
    )
    db.commit()
    return code, expires_at


def exchange_link_code(
    db: Session,
    code: str,
    telegram_chat_id: str,
) -> Optional[models.BatAccount]:
    """Exchange a user-supplied linking code for a linked PAT row.

    On success creates the BatPersonalAccessToken (raw token hashed with
    SHA-256, never stored or logged in plaintext), sets telegram_chat_id,
    deletes the used code, and returns the linked user. Returns None when
    the code is unknown or expired.
    """
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    row = (
        db.query(models.BatTelegramLinkCode)
        .filter(models.BatTelegramLinkCode.code_hash == code_hash)
        .first()
    )
    if row is None:
        return None
    if _as_aware(row.expires_at) <= _utcnow():
        db.delete(row)
        db.commit()
        return None

    user = db.query(models.BatAccount).filter(models.BatAccount.id == row.owner_id).first()
    if user is None or not user.is_active:
        db.delete(row)
        db.commit()
        return None

    # One active link per chat: a chat that is already linked (to this or
    # another account) used to hit the unique telegram_chat_id constraint
    # and crash the exchange. Re-linking moves the chat to the new account.
    for previous in (
        db.query(models.BatPersonalAccessToken)
        .filter(models.BatPersonalAccessToken.telegram_chat_id == telegram_chat_id)
        .all()
    ):
        previous.revoked = True
        previous.telegram_chat_id = None
    db.flush()

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    # The raw token is deliberately NOT returned, logged, or stored —
    # the Telegram flow authenticates via webhook secret + chat_id, and
    # the stored hash exists as a clean revocation object for the future.
    db.add(
        models.BatPersonalAccessToken(
            name="Telegram — Alfred",
            token_hash=token_hash,
            telegram_chat_id=telegram_chat_id,
            owner_id=user.id,
        )
    )
    db.delete(row)
    db.commit()
    return user


def create_telegram_account(db: Session, telegram_chat_id: str) -> Optional[models.BatAccount]:
    """Create a fresh bat-board account already linked to this Telegram chat.

    Telegram-first signup: a brand-new chatter gets an account with no web
    password (a random, unusable hash) and a linked PAT, so they can use Alfred
    at once. They set a username + web password later to claim the dashboard.
    Returns the account, or the existing one if the chat is already linked
    (a concurrent create — the unique telegram_chat_id constraint guards it).
    """
    from auth import get_password_hash

    # Unique, non-guessable username; retry on the rare collision.
    account = None
    for _ in range(5):
        username = f"bat-{secrets.token_hex(4)}"
        if db.query(models.BatAccount.id).filter(models.BatAccount.username == username).first():
            continue
        account = models.BatAccount(
            username=username,
            # Random unusable password — no web login until they set one.
            hashed_password=get_password_hash(secrets.token_urlsafe(24)),
            is_active=True,
        )
        db.add(account)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            account = None
            continue
        break
    if account is None:
        return None

    raw_token = secrets.token_urlsafe(32)
    db.add(models.BatPersonalAccessToken(
        name="Telegram — Alfred",
        token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        telegram_chat_id=telegram_chat_id,
        owner_id=account.id,
    ))
    try:
        db.commit()
    except IntegrityError:
        # Chat linked by a concurrent create — use the account that won.
        db.rollback()
        return get_user_by_chat_id(db, telegram_chat_id)
    db.refresh(account)
    logger.info("telegram_account_autocreated", username=account.username)
    return account


def get_user_by_chat_id(db: Session, telegram_chat_id: str) -> Optional[models.BatAccount]:
    """The account linked to a Telegram chat via a live PAT, or None."""
    row = (
        db.query(models.BatPersonalAccessToken)
        .filter(models.BatPersonalAccessToken.telegram_chat_id == telegram_chat_id,
                models.BatPersonalAccessToken.revoked.is_(False))
        .first()
    )
    return db.query(models.BatAccount).filter(models.BatAccount.id == row.owner_id).first() if row else None


def link_attempts_blocked(db: Session, telegram_chat_id: str) -> bool:
    """True while this chat has used up its failed-attempt budget."""
    row = db.get(models.BatTelegramLinkAttempt, telegram_chat_id)
    if row is None or _as_aware(row.window_started_at) + LINK_FAILURE_WINDOW <= _utcnow():
        return False
    return row.failures >= LINK_MAX_FAILURES


def record_link_failure(db: Session, telegram_chat_id: str) -> None:
    row = db.get(models.BatTelegramLinkAttempt, telegram_chat_id)
    now = _utcnow()
    if row is None:
        db.add(models.BatTelegramLinkAttempt(chat_id=telegram_chat_id, failures=1, window_started_at=now))
    elif _as_aware(row.window_started_at) + LINK_FAILURE_WINDOW <= now:
        row.failures = 1
        row.window_started_at = now
    else:
        row.failures += 1
    db.commit()


def clear_link_failures(db: Session, telegram_chat_id: str) -> None:
    row = db.get(models.BatTelegramLinkAttempt, telegram_chat_id)
    if row is not None:
        db.delete(row)
        db.commit()


def unlink_telegram(
    db: Session,
    current_user: models.BatAccount,
) -> bool:
    """Revoke the user's Telegram link. Returns True if one was linked."""
    pat = (
        db.query(models.BatPersonalAccessToken)
        .filter(
            models.BatPersonalAccessToken.owner_id == current_user.id,
            models.BatPersonalAccessToken.revoked.is_(False),
            models.BatPersonalAccessToken.telegram_chat_id.isnot(None),
        )
        .first()
    )
    if pat is None:
        return False
    pat.revoked = True
    pat.telegram_chat_id = None
    db.commit()
    return True


def is_telegram_linked(
    db: Session,
    current_user: models.BatAccount,
) -> bool:
    return (
        db.query(models.BatPersonalAccessToken)
        .filter(
            models.BatPersonalAccessToken.owner_id == current_user.id,
            models.BatPersonalAccessToken.revoked.is_(False),
            models.BatPersonalAccessToken.telegram_chat_id.isnot(None),
        )
        .first()
        is not None
    )


TELEGRAM_MAX_MESSAGE_CHARS = 4096
# Split below the hard limit: HTML-encoding each chunk can expand it (e.g. "&"
# -> "&amp;"), so splitting at 4096 could push a converted chunk over the edge.
TELEGRAM_SPLIT_CHARS = 3500


def _split_message(text: str, limit: int = TELEGRAM_MAX_MESSAGE_CHARS) -> List[str]:
    """Split text into Telegram-sized chunks, preferring line/word boundaries."""
    text = text or ""
    chunks = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    chunks.append(text)
    return [c for c in chunks if c] or [""]


@dataclass
class Delivery:
    """The outcome of a send, and what Telegram called the message.

    The id used to be thrown away. It is the only handle on a message once
    it has left, so without it a reply to something Alfred said could not be
    matched back to what he said.

    It is truthy exactly when the send succeeded, so this remains a drop-in
    for the bool this function used to return — including for the test
    doubles that stand in for it, which hand back a bare True and therefore
    simply have no id to offer.
    """

    ok: bool
    message_id: Optional[int] = None

    def __bool__(self) -> bool:
        return self.ok


def message_id_of(result) -> Optional[int]:
    """The Telegram id from a send result, if it has one."""
    return getattr(result, "message_id", None)


def send_telegram_message(bot_token: str, chat_id: str, text: str, timeout: float = 10.0, reply_markup: dict = None) -> "Delivery":
    """POST a sendMessage to Telegram's Bot API. Truthy on success.

    Text over Telegram's 4096-character limit is sent as several messages
    (it used to be rejected with a 400 and the reply silently lost); the
    reply markup goes on the last one.

    Splitting happens on the raw text; each chunk is converted inside
    _send_one, so a tag produced by the conversion can never be cut in half.
    """
    chunks = _split_message(text, TELEGRAM_SPLIT_CHARS)
    ok = True
    # The LAST chunk's id, because that is the one carrying the reply markup
    # and therefore the one a person replies to.
    last_id = None
    for i, chunk in enumerate(chunks):
        markup = reply_markup if i == len(chunks) - 1 else None
        sent = _send_one(bot_token, chat_id, chunk, timeout, markup)
        ok = (sent is not None) and ok
        if sent is not None:
            last_id = sent
    return Delivery(ok=ok, message_id=last_id)


def _send_one(bot_token: str, chat_id: str, text: str, timeout: float,
              reply_markup: Optional[dict]) -> Optional[int]:
    """Send one chunk. Returns Telegram's message_id, or None if it failed."""
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    try:
        payload = {"chat_id": chat_id, "text": to_telegram_html(text), "parse_mode": "HTML",
                   # A preview of the first link is taller than the message.
                   "link_preview_options": {"is_disabled": True}}
        if reply_markup is not None:
            payload["reply_markup"] = json.dumps(reply_markup)
        resp = httpx.post(url, json=payload, timeout=timeout)
        if resp.status_code == 200:
            return _message_id(resp)
        logger.error("telegram_send_failed", status_code=resp.status_code)
        # A 400 here is usually a malformed entity: the model emitted a tag we
        # can't safely render. Resend the SAME chunk once as plain text (no
        # parse_mode) so an unparseable message is never silently lost.
        logger.warning("telegram_send_html_retry_plain", status_code=resp.status_code)
        fallback = {"chat_id": chat_id, "text": strip_markdown(text)}
        if reply_markup is not None:
            fallback["reply_markup"] = json.dumps(reply_markup)
        retry = httpx.post(url, json=fallback, timeout=timeout)
        if retry.status_code == 200:
            return _message_id(retry)
        logger.error("telegram_send_plain_failed", status_code=retry.status_code)
        return None
    except Exception as exc:
        logger.error("telegram_send_error", error_type=type(exc).__name__, error=str(exc))
        return None


def _message_id(resp) -> Optional[int]:
    """Telegram's id for the message just sent, or a sentinel if unreadable.

    A send that succeeded but whose body we cannot parse must still count as
    a success, so this returns 0 rather than None — None means "did not
    send", and conflating the two would make a delivered message look lost.
    """
    try:
        return int(((resp.json() or {}).get("result") or {}).get("message_id") or 0)
    except Exception:
        return 0


def edit_keyboard(bot_token: str, chat_id: str, message_id: int,
                  reply_markup: Optional[dict], timeout: float = 10.0) -> bool:
    """Swap the buttons under a message already sent. Best-effort: the change
    the tap asked for has been made whether or not the button catches up."""
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/editMessageReplyMarkup",
            json={"chat_id": chat_id, "message_id": message_id,
                  "reply_markup": reply_markup or {"inline_keyboard": []}},
            timeout=timeout)
        if resp.status_code != 200:
            logger.warning("telegram_edit_keyboard_failed", status_code=resp.status_code)
        return resp.status_code == 200
    except Exception as exc:
        logger.warning("telegram_edit_keyboard_error", error_type=type(exc).__name__)
        return False


# Telegram only offers a command menu for commands the bot has REGISTERED
# with it. Without this call, typing "/" showed nothing at all and the only
# way to discover /chats or /cancel was to be told.
BOT_COMMANDS = [
    ("today", "What is late, due and left today"),
    ("help", "What Alfred can do"),
    ("new", "Start a fresh conversation"),
    ("chats", "Switch between conversations"),
    ("rename", "Rename this conversation"),
    ("setkey", "Set up your AI provider"),
    ("cancel", "Call off whatever is pending"),
]


def set_bot_commands(bot_token: str, timeout: float = 10.0) -> bool:
    """Publish the command menu. Best-effort: never blocks startup."""
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/setMyCommands",
            json={"commands": [{"command": c, "description": d}
                               for c, d in BOT_COMMANDS]},
            timeout=timeout,
        )
        if resp.status_code != 200:
            logger.warning("telegram_setmycommands_failed", status_code=resp.status_code)
            return False
        logger.info("telegram_commands_registered", count=len(BOT_COMMANDS))
        return True
    except Exception as exc:
        logger.warning("telegram_setmycommands_error", error_type=type(exc).__name__)
        return False


def send_chat_action(bot_token: str, chat_id: str, action: str = "typing",
                     timeout: float = 5.0) -> bool:
    """Show "Alfred is typing…" in the chat. Best-effort, never raises.

    A turn can run several model calls deep, which is a long silence with no
    sign of life — users reasonably concluded the bot was dead and sent the
    message again, which (before the turn lock) produced two interleaved
    turns. Telegram clears the indicator after about five seconds, so callers
    refresh it while they work.
    """
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/sendChatAction",
            json={"chat_id": chat_id, "action": action},
            timeout=timeout,
        )
        return resp.status_code == 200
    except Exception as exc:
        logger.debug("telegram_chat_action_failed", error_type=type(exc).__name__)
        return False


def send_telegram_photo(bot_token: str, chat_id: str, png_bytes: bytes, caption: str = "", timeout: float = 20.0) -> bool:
    """Send a PNG image via sendPhoto (multipart). Returns True on success."""
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/sendPhoto",
            data={"chat_id": chat_id, "caption": caption[:1024]} if caption else {"chat_id": chat_id},
            files={"photo": ("chart.png", png_bytes, "image/png")},
            timeout=timeout,
        )
        if resp.status_code != 200:
            logger.error("telegram_sendphoto_failed", status_code=resp.status_code, body=resp.text[:200])
            return False
        return True
    except Exception as exc:
        logger.error("telegram_sendphoto_error", error_type=type(exc).__name__, error=str(exc))
        return False


def get_file_path(bot_token: str, file_id: str, timeout: float = 10.0) -> Optional[str]:
    """Resolve a Telegram file_id to its download path via getFile. None on failure."""
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/getFile",
            json={"file_id": file_id},
            timeout=timeout,
        )
        if resp.status_code != 200:
            logger.warning("telegram_getfile_failed", status_code=resp.status_code)
            return None
        return (resp.json().get("result") or {}).get("file_path")
    except Exception as exc:
        logger.warning("telegram_getfile_error", error_type=type(exc).__name__, error=str(exc))
        return None


def download_file(bot_token: str, file_path: str, max_bytes: int, timeout: float = 20.0) -> Optional[bytes]:
    """Download a Telegram file by path, streamed. None on failure or if it
    exceeds max_bytes (so a hostile/huge file can't exhaust memory)."""
    try:
        url = f"https://api.telegram.org/file/bot{bot_token}/{file_path}"
        with httpx.stream("GET", url, timeout=timeout) as resp:
            if resp.status_code != 200:
                logger.warning("telegram_download_failed", status_code=resp.status_code)
                return None
            buf = bytearray()
            for chunk in resp.iter_bytes():
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    logger.warning("telegram_download_too_large")
                    return None
            return bytes(buf)
    except Exception as exc:
        logger.warning("telegram_download_error", error_type=type(exc).__name__, error=str(exc))
        return None


def answer_callback_query(bot_token: str, callback_query_id: str, text: str = "", timeout: float = 10.0) -> bool:
    """Answer a Telegram callback query to stop the button loading spinner."""
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery",
            json={"callback_query_id": callback_query_id, "text": text},
            timeout=timeout,
        )
        if resp.status_code != 200:
            logger.error("telegram_answer_callback_failed", status_code=resp.status_code)
            return False
        return True
    except Exception as exc:
        logger.error("telegram_answer_callback_error", error_type=type(exc).__name__, error=str(exc))
        return False


def delete_telegram_message(bot_token: str, chat_id: str, message_id: int, timeout: float = 10.0) -> bool:
    """Delete a message via deleteMessage. False on any failure — log, never raise."""
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/deleteMessage",
            json={"chat_id": chat_id, "message_id": message_id},
            timeout=timeout,
        )
        if resp.status_code != 200:
            logger.warning("telegram_delete_failed", status_code=resp.status_code, body=resp.text[:200])
            return False
        return True
    except Exception as exc:
        logger.warning("telegram_delete_error", error_type=type(exc).__name__, error=str(exc))
        return False
