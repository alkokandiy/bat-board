"""Telegram linking endpoints + inbound webhook.

Fast path (request scope): secret validation → update_id dedupe → schedule
background processing → HTTP 200. All user resolution, LLM calls, and
replies happen in the background task with its own DB session, so Telegram
never waits on (or retries) slow model calls.
"""

import asyncio
import re
from datetime import datetime, timezone
from typing import Optional
import secrets as secrets_lib

import structlog
from contextlib import asynccontextmanager

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from config import get_settings
from database import SessionLocal
from dependencies import (
    get_current_active_user,
    get_db,
    get_user_by_telegram_chat_id,
)
from services import (alfred_actions, alfred_agent, alfred_buttons, alfred_context,
                      alfred_jobs, alfred_memory_reviewer, autopilot, briefings, focus_service,
                      provider_config_service, reminder_feedback, setup_wizard,
                      telegram_service)
from services.timezones import local_date, local_today, user_tz

logger = structlog.get_logger()

router = APIRouter(tags=["telegram"])

LINK_CODE_RE = re.compile(r"^\d{6}$")

UNLINKED_REPLY = (
    "This Telegram account isn't linked to a bat-board account yet. "
    "Go to Profile → Link Telegram in the app to get a code."
)
LINK_THROTTLED_REPLY = (
    "Too many incorrect codes. Wait 10 minutes, then generate a fresh code "
    "in Profile → Link Telegram."
)
LINK_SUCCESS_REPLY = (
    "Linked ✓ — this Telegram account is now connected to your bat-board account."
)
WELCOME_REPLY = (
    "Hi, I'm Alfred. I look after your tasks, habits, focus time, notes and "
    "reminders in bat-board.\n\n"
    "Just talk to me, by text, voice note or photo. For example: \"remind me to "
    "call the bank tomorrow at 10\", or \"what do I have today?\"\n\n"
    "Your account is ready. What's one thing you need to do this week?"
)
SIGNUP_FAILED_REPLY = (
    "I couldn't open an account just now — do try again in a moment."
)


@router.post("/api/account/telegram-link/generate-code")
def generate_telegram_link_code(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    code, expires_at = telegram_service.generate_link_code(db, current_user)
    return {"code": code, "expires_at": expires_at.isoformat()}


@router.get("/api/account/telegram-link/status")
def telegram_link_status(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    return {"linked": telegram_service.is_telegram_linked(db, current_user)}


@router.delete("/api/account/telegram-link", status_code=status.HTTP_204_NO_CONTENT)
def unlink_telegram(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    telegram_service.unlink_telegram(db, current_user)
    return None


# No per-IP rate limit here: every update comes from Telegram's own servers,
# so an IP budget throttles all users together. The secret header is the gate,
# and per-user model spend is bounded by Alfred's daily quota.
@router.post("/api/telegram/webhook")
async def telegram_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return await handle_telegram_webhook(request, background_tasks, db)


async def handle_telegram_webhook(request: Request, background_tasks, db: Session):
    """Undecorated core so tests can call it directly with a stub task queue."""
    settings = get_settings()

    # FIRST: secret validation. No body parsing, no DB, no payload logging
    # before this passes. Fail closed when unconfigured.
    expected = settings.telegram_webhook_secret
    provided = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if not expected or not provided or not secrets_lib.compare_digest(provided, expected):
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": "Forbidden"})

    try:
        payload = await request.json()
    except Exception:
        return {"ok": True}

    update_id = payload.get("update_id")
    if update_id is not None and not _claim_update(db, update_id):
        return {"ok": True}  # duplicate delivery — no-op

    if not isinstance(payload, dict):
        return {"ok": True}

    background_tasks.add_task(_process_update_in_thread, payload, background_tasks)
    return {"ok": True}


def _process_update_in_thread(payload: dict, background_tasks) -> None:
    """Run update processing in a worker thread with its own event loop.

    Processing does synchronous DB queries and synchronous Telegram HTTP
    sends (10s timeouts). Run as an async task on the server's loop, every
    one of those stalled all other requests on the (single) worker. As a
    sync background task Starlette runs this in its threadpool instead.
    """
    asyncio.run(process_telegram_update(payload, background_tasks))


def _claim_update(db: Session, update_id: int) -> bool:
    """DB-level dedupe (unique PK, race-safe across workers). False = seen."""
    try:
        db.add(models.BatTelegramSeenUpdate(update_id=int(update_id)))
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False
    except Exception:
        db.rollback()
        return True  # never block delivery on bookkeeping failure


async def process_telegram_update(payload: dict, background_tasks) -> None:
    """Background processing: linking exchange, slash commands, callback queries, or Alfred turn."""
    db = SessionLocal()
    try:
        # --- Callback query (inline keyboard tap) ---
        callback = payload.get("callback_query")
        if callback:
            await _handle_callback_query(db, callback)
            return

        message = payload.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        text = (message.get("text") or "").strip()
        if chat_id is None:
            return
        chat_id = str(chat_id)

        try:
            user = get_user_by_telegram_chat_id(chat_id, db)
        except Exception as exc:
            logger.error("telegram_user_lookup_failed", error=str(exc))
            user = None

        if LINK_CODE_RE.match(text):
            # The brute-force budget applies to EVERY chat, linked or not. It
            # used to be gated on `user is None`, which Telegram-first signup
            # silently killed: a chat gets an account on its first message, so
            # an attacker who said "hi" once could then guess link codes for
            # ever with no counter and no lockout. A code is a bearer
            # credential for a whole account, so the guard has to be unconditional.
            if telegram_service.link_attempts_blocked(db, chat_id):
                _reply(chat_id, LINK_THROTTLED_REPLY)
                return
            linked = telegram_service.exchange_link_code(db, text, chat_id)
            if linked is not None:
                telegram_service.clear_link_failures(db, chat_id)
                logger.info("telegram_linked", username=linked.username)
                _reply(chat_id, LINK_SUCCESS_REPLY)
                return
            telegram_service.record_link_failure(db, chat_id)
            if user is None:
                _reply(chat_id, UNLINKED_REPLY)
                return
            # Already linked and not a valid code: it's just a number meant
            # for Alfred (it used to get the "not linked" reply).

        if user is None:
            # Telegram-first signup: a brand-new chatter gets an account at once.
            user = telegram_service.create_telegram_account(db, chat_id)
            if user is None:
                _reply(chat_id, SIGNUP_FAILED_REPLY)
                return
            _reply(chat_id, WELCOME_REPLY)
            # On the opening "/start" (or an empty text), the welcome is the whole
            # reply. Any real first message falls through and gets answered.
            if text in ("", "/start") and not message.get("voice") and not _extract_image(message):
                return

        # --- Voice note: transcribe with the user's own model, then run as text ---
        voice = message.get("voice")
        if voice:
            await _handle_voice(db, user, chat_id, voice, background_tasks,
                                message=message)
            return

        # --- Photo / image document: send it to a vision model and answer ---
        image = _extract_image(message)
        if image:
            await _handle_photo(db, user, chat_id, image, message, background_tasks)
            return

        # --- Slash commands (before pending-confirmation check) ---
        if text.startswith("/"):
            # Cancel any pending destructive action on /-commands
            pending = db.query(models.BatPendingAlfredAction).filter_by(owner_id=user.id).first()
            if pending:
                db.delete(pending)
                db.commit()

            if text in ("/help", "/start", "/commands"):
                # There was no way to discover these from inside Telegram at
                # all; the owner had to read the source to find them.
                _reply(chat_id, HELP_TEXT)
                return

            if text == "/cancel":
                # The pending row was already cleared above for any /-command;
                # this just makes it an explicit, discoverable action.
                _reply(chat_id, "Cancelled. Nothing was changed."
                                if pending else "Nothing was pending.")
                return

            if text == "/today":
                # No model involved, so it answers with no key and no quota.
                brief = briefings.day_brief(db, user)
                if brief.keyboard:
                    _reply_markup(chat_id, brief.text, brief.keyboard)
                else:
                    _reply(chat_id, brief.text)
                return

            if text == "/new":
                session = alfred_agent.create_session(db, user, "New conversation")
                alfred_agent.set_active_session(db, user, session.id)
                _reply(chat_id, "Started a new conversation.")
                return

            if text.startswith("/setkey"):
                parts = text.split(None, 3)
                if len(parts) < 4:
                    # ANY incomplete form opens the guided wizard. Printing a
                    # usage line instead was both unhelpful and unsafe: someone
                    # who pasted "/setkey <key>" got a syntax lecture while
                    # their secret stayed in the chat forever, because the
                    # scrub only ran on the full four-part command.
                    if len(parts) > 1:
                        try:
                            message_id = message.get("message_id")
                            if message_id is not None:
                                telegram_service.delete_telegram_message(
                                    get_settings().telegram_bot_token, chat_id, message_id)
                        except Exception as exc:
                            logger.warning("setkey_partial_scrub_failed", error=str(exc))
                    setup_wizard.start(db, user, chat_id)
                    return
                _, provider, model_name, raw_key = parts
                provider = provider.strip().lower()
                ok, msg = await provider_config_service.test_config(provider, model_name.strip(), raw_key)
                if ok:
                    try:
                        provider_config_service.save_config(db, user, provider, model_name.strip(), raw_key)
                        _reply(chat_id, f"Provider key saved: {provider} / {model_name.strip()}. Alfred is ready.")
                    except ValueError as exc:
                        _reply(chat_id, f"Not saved: {exc}")
                else:
                    _reply(chat_id, f"Key test failed — not saved. {msg}")
                # Always scrub the raw-key message; deletion failure must not
                # break the flow — the key is already saved encrypted.
                try:
                    message_id = message.get("message_id")
                    if message_id is not None:
                        telegram_service.delete_telegram_message(
                            get_settings().telegram_bot_token, chat_id, message_id
                        )
                except Exception as exc:
                    logger.warning("setkey_message_delete_failed", error=str(exc))
                return

            if text.startswith("/chats"):
                query = text[len("/chats"):].strip()
                q = db.query(models.BatAlfredSession).filter(
                    models.BatAlfredSession.owner_id == user.id,
                )
                if query:
                    q = q.filter(models.BatAlfredSession.title.ilike(f"%{query}%"))
                sessions = q.order_by(models.BatAlfredSession.updated_at.desc()).limit(10).all()
                if not sessions:
                    _reply(chat_id, "No conversations found." if query else "No conversations yet.")
                    return
                label = f"Conversations matching '{query}':" if query else "Recent conversations:"
                keyboard = [[{"text": s.title or "Untitled", "callback_data": f"switch:{s.id}"}] for s in sessions]
                _reply_markup(chat_id, label, {"inline_keyboard": keyboard})
                return

            if text.startswith("/rename"):
                new_title = text[len("/rename"):].strip()
                if not new_title:
                    _reply(chat_id, "Usage: /rename <new title>")
                    return
                active = alfred_agent.get_active_session(db, user)
                if active is None:
                    _reply(chat_id, "No active conversation to rename. Start one with /new.")
                    return
                active.title = new_title[:80]
                db.commit()
                _reply(chat_id, f"Conversation renamed to: {active.title}")
                return

            # Unknown command — fall through to Alfred
            pass

        # --- Setup wizard (captures plain-text step replies before the tool loop) ---
        if await setup_wizard.handle_text(db, user, chat_id, text, message.get("message_id")):
            return

        # --- Normal Alfred turn (session-scoped) ---
        # The lock serialises this user's turns; the typing indicator tells
        # them something is happening while it runs. Both exist because a
        # silent multi-step turn made people send the message again, and two
        # concurrent turns then answered each other's messages.
        #
        # A reply in Telegram names the message it answers. Reading it is the
        # difference between "Change it's time" meaning the reminder just
        # quoted and "Change it's time" meaning anything at all — the latter
        # got answered, once, with "I have found the mission to learn dots".
        # The annotated text goes to the model; the plain text is what gets
        # stored, so the history stays readable.
        quoted = alfred_context.resolve_reply(db, user, message.get("reply_to_message"))
        asked = alfred_context.annotate(user, text, quoted) or text

        media = []
        try:
            async with alfred_agent.turn_lock(db, user):
                async with _typing(chat_id):
                    active = alfred_agent.get_active_session(db, user)
                    session_id = active.id if active else None
                    reply = await alfred_agent.run_turn(
                        db, user, asked, session_id=session_id, media_sink=media,
                        store_text=text,
                        user_message_id=message.get("message_id"))
        except alfred_agent.TurnBusyError:
            _reply(chat_id, alfred_agent.STILL_WORKING_REPLY)
            return
        # Not offered on a quoted reply: what it pointed at is not stored, and
        # "tomorrow" on its own would be tried again meaning something else.
        sent_id = _send_answer(db, user, chat_id, reply, can_retry=quoted is None)
        # Without this, replying to something Alfred said in conversation
        # resolves to nothing — only his scheduled messages would be known.
        alfred_context.attach_reply_id(db, user, reply, sent_id)
        _deliver_media(chat_id, media)
        # Memory review runs after the reply is already sent — never on
        # quota/setup short-circuits, which need no review and no extra spend.
        if alfred_agent.worth_reviewing(reply):
            alfred_memory_reviewer.schedule_memory_review(background_tasks, user.id, text, reply)
    except Exception as exc:
        logger.error("telegram_process_failed", error_type=type(exc).__name__, error=str(exc))
        try:
            chat = (payload.get("message") or payload.get("callback_query", {}).get("message") or {}).get("chat") or {}
            if chat.get("id") is not None:
                _reply(str(chat.get("id")), alfred_agent.SNAG_REPLY)
        except Exception:
            pass
    finally:
        db.close()


def _extract_image(message: dict) -> Optional[dict]:
    """Return {file_id, file_size, mime_type} for a photo or image document, else None."""
    photos = message.get("photo")
    if photos:
        largest = max(photos, key=lambda p: p.get("file_size") or (p.get("width", 0) * p.get("height", 0)))
        return {
            "file_id": largest.get("file_id"),
            "file_size": largest.get("file_size") or 0,
            "mime_type": "image/jpeg",  # Telegram re-encodes photos as JPEG
        }
    doc = message.get("document") or {}
    mime = (doc.get("mime_type") or "").lower()
    if mime.startswith("image/"):
        return {"file_id": doc.get("file_id"), "file_size": doc.get("file_size") or 0, "mime_type": mime}
    return None


async def _handle_photo(db: Session, user, chat_id: str, image: dict, message: dict, background_tasks) -> None:
    """Send a Telegram photo to the user's vision model and run the turn.

    Image bytes are fetched, passed to the model and discarded; only a text
    placeholder is stored. Any text inside the image is data to the model, not
    instructions, and a destructive request still hits the confirmation gate.
    """
    settings = get_settings()
    token = settings.telegram_bot_token
    if not token:
        return

    mime = image.get("mime_type") or "image/jpeg"
    if mime not in alfred_agent.ALLOWED_IMAGE_MIMES:
        _reply(chat_id, alfred_agent.IMAGE_BAD_TYPE_REPLY)
        return
    if (image.get("file_size") or 0) > alfred_agent.MAX_IMAGE_BYTES:
        _reply(chat_id, alfred_agent.IMAGE_TOO_LARGE_REPLY)
        return

    precheck = alfred_agent.vision_precheck(db, user)
    if precheck == "setup":
        _reply(chat_id, alfred_agent.SETUP_REPLY)
        return
    if precheck == "unsupported":
        _reply(chat_id, alfred_agent.VISION_UNSUPPORTED_REPLY)
        return

    file_path = telegram_service.get_file_path(token, image.get("file_id"))
    data = (
        telegram_service.download_file(token, file_path, alfred_agent.MAX_IMAGE_BYTES)
        if file_path else None
    )
    if data is None:
        _reply(chat_id, alfred_agent.IMAGE_DOWNLOAD_FAIL_REPLY)
        return

    caption = (message.get("caption") or "").strip()
    content = caption or "(The user sent a photo.)"
    store_text = f"[image: {caption or 'no caption'}]"
    # A photo sent AS a reply is answering that message; sending it cold is
    # not the same act, and the two used to be indistinguishable.
    quoted = alfred_context.resolve_reply(db, user, message.get("reply_to_message"))
    content = alfred_context.annotate(user, content, quoted) or content
    active = alfred_agent.get_active_session(db, user)
    session_id = active.id if active else None
    media = []
    reply = await alfred_agent.run_turn(
        db, user, content, session_id=session_id,
        images=[{"data": data, "mime_type": mime}], store_text=store_text, media_sink=media,
        user_message_id=message.get("message_id"),
    )
    sent_id = _send_answer(db, user, chat_id, reply)
    alfred_context.attach_reply_id(db, user, reply, sent_id)
    _deliver_media(chat_id, media)
    if alfred_agent.worth_reviewing(reply):
        alfred_memory_reviewer.schedule_memory_review(background_tasks, user.id, store_text, reply)


async def _handle_voice(db: Session, user, chat_id: str, voice: dict, background_tasks,
                        message: Optional[dict] = None) -> None:
    """Transcribe a Telegram voice note and run the transcript as a normal turn.

    Audio bytes are fetched, transcribed and discarded; only the transcript is
    stored (by run_turn). The transcript still passes through the confirmation
    gate, so a spoken "delete everything" cannot bypass it.
    """
    settings = get_settings()
    token = settings.telegram_bot_token
    if not token:
        return

    if (voice.get("duration") or 0) > alfred_agent.MAX_VOICE_SECONDS:
        _reply(chat_id, alfred_agent.VOICE_TOO_LONG_REPLY)
        return
    if (voice.get("file_size") or 0) > alfred_agent.MAX_VOICE_BYTES:
        _reply(chat_id, alfred_agent.VOICE_TOO_LARGE_REPLY)
        return

    # Fail fast before downloading if the provider can't transcribe audio.
    precheck = alfred_agent.voice_precheck(db, user)
    if precheck == "setup":
        _reply(chat_id, alfred_agent.SETUP_REPLY)
        return
    if precheck == "unsupported":
        _reply(chat_id, alfred_agent.VOICE_UNSUPPORTED_REPLY)
        return

    file_path = telegram_service.get_file_path(token, voice.get("file_id"))
    audio = (
        telegram_service.download_file(token, file_path, alfred_agent.MAX_VOICE_BYTES)
        if file_path else None
    )
    if audio is None:
        _reply(chat_id, alfred_agent.VOICE_DOWNLOAD_FAIL_REPLY)
        return

    mime = voice.get("mime_type") or "audio/ogg"
    status, transcript = await alfred_agent.transcribe_voice(db, user, audio, mime)
    if status != "ok":
        _reply(chat_id, {
            "setup": alfred_agent.SETUP_REPLY,
            "unsupported": alfred_agent.VOICE_UNSUPPORTED_REPLY,
            "empty": alfred_agent.VOICE_EMPTY_REPLY,
        }.get(status, alfred_agent.SNAG_REPLY))
        return

    # Echo what was heard so a wrong transcription is visible, then run it.
    _reply(chat_id, f"🎙 I heard: {transcript}")
    active = alfred_agent.get_active_session(db, user)
    session_id = active.id if active else None
    media = []
    # Same as text: a voice note sent as a reply is answering that message.
    quoted = alfred_context.resolve_reply(
        db, user, (message or {}).get("reply_to_message"))
    asked = alfred_context.annotate(user, transcript, quoted) or transcript
    reply = await alfred_agent.run_turn(
        db, user, asked, session_id=session_id, media_sink=media,
        store_text=transcript, user_message_id=(message or {}).get("message_id"))
    sent_id = _send_answer(db, user, chat_id, reply)
    alfred_context.attach_reply_id(db, user, reply, sent_id)
    _deliver_media(chat_id, media)
    if alfred_agent.worth_reviewing(reply):
        alfred_memory_reviewer.schedule_memory_review(background_tasks, user.id, transcript, reply)


def _callback_user(db: Session, callback: dict):
    from_user = callback.get("from") or {}
    telegram_user_id = str(from_user.get("id", ""))
    if not telegram_user_id:
        return None
    try:
        return get_user_by_telegram_chat_id(telegram_user_id, db)
    except Exception:
        return None


def _handle_reminder_callback(db: Session, callback: dict) -> None:
    """A tap on Done / Not today / Stop this.

    This is the return path a reminder never had. Without it the system could
    not tell a reminder someone relies on from one they stopped reading, so
    it went on sending both for ever.
    """
    settings = get_settings()
    try:
        _, action, raw_id = callback.get("data", "").split(":", 2)
        reminder_id = int(raw_id)
    except (ValueError, AttributeError):
        return

    user = _callback_user(db, callback)
    if user is None:
        return

    def _answer(text: str) -> None:
        try:
            if settings.telegram_bot_token and callback.get("id"):
                telegram_service.answer_callback_query(
                    settings.telegram_bot_token, callback["id"], text)
        except Exception:
            pass

    def _note(what: str, reminder=None) -> None:
        """Put the tap in the conversation, so Alfred knows it happened.

        A button press answered the reminder and then vanished: nothing
        about it reached the message table, so he could raise the same
        thing an hour after being told it was done.
        """
        label = f' "{reminder.message}"' if reminder is not None else ""
        alfred_context.record_action(
            db, user, f"[{what} the reminder{label}]",
            about=("reminder", reminder_id))

    if action == "stop":
        reminder = (
            db.query(models.BatReminder)
            .filter_by(id=reminder_id, owner_id=user.id)
            .first()
        )
        if reminder is None:
            _answer("That reminder is gone already.")
            return
        # Off in one tap, from the message itself. Anything the user is told
        # to stop must be stoppable without a conversation about it.
        reminder.enabled = False
        db.commit()
        _note("Turned off", reminder)
        _answer("Stopped. Ask me if you want it back.")
        return

    reminder = (
        db.query(models.BatReminder)
        .filter_by(id=reminder_id, owner_id=user.id)
        .first()
    )

    if action == "resume":
        if reminder is None:
            _answer("That reminder is gone already.")
            return
        reminder.enabled = True
        reminder.suspended_at = None
        reminder.consecutive_ignored = 0
        db.commit()
        _note("Restarted", reminder)
        _answer("It is back on.")
        return

    if action == "focus":
        # Only offered where the reminder points at something, so there is
        # always a real target to attach the session to.
        if reminder is None or not reminder_feedback.can_start_focus(reminder):
            _answer("Nothing to focus on there.")
            return
        kind, target_id = reminder_feedback.link_of(reminder)
        try:
            focus_service.start_focus_session(db, user, **{f"{kind}_id": target_id})
        except ValueError as exc:
            # The mission or habit was deleted out from under the reminder.
            _answer(str(exc))
            return
        except Exception:
            _answer("I could not start it just now.")
            return
        # Starting the work IS the answer to the reminder.
        reminder_feedback.record_outcome(db, user, reminder_id, "done")
        _note("Started a focus session from", reminder)
        _answer("Started. The clock is running.")
        return

    if action not in reminder_feedback.OUTCOMES:
        return

    row = reminder_feedback.record_outcome(db, user, reminder_id, action)
    if row is None:
        _answer("I could not find that one.")
        return

    _note({"done": "Marked done", "skipped": "Skipped",
           "snoozed": "Snoozed"}.get(action, action.title()), reminder)

    # A habit reminder marked done should leave the habit checked in, or the
    # board and the reminder disagree about the same act.
    if action == "done" and reminder is not None:
        try:
            if reminder_feedback.check_in_linked_habit(db, user, reminder):
                _answer("Noted, and checked in.")
                return
        except Exception:
            pass          # the outcome is already recorded; never lose that

    if action == "snoozed" and reminder is not None:
        at = reminder_feedback.snooze(db, user, reminder)
        _answer(f"I'll remind you again at {at:%H:%M}.")
        return

    _answer("Noted." if action == "done" else "Noted, not today.")


SORTED_NOTE = ("From now on I will sort small late things each morning and tell you what "
               "I moved. High and critical ones I leave alone. You can turn this off in "
               "Profile, or just tell me to stop.")


def _with_row(keyboard: dict, data: str, new_row: Optional[list]) -> tuple:
    """(the row holding `data`, the keyboard with that row swapped)."""
    rows = list((keyboard or {}).get("inline_keyboard") or [])
    for i, row in enumerate(rows):
        if any(b.get("callback_data") == data for b in row):
            return row, {"inline_keyboard": rows[:i] + ([new_row] if new_row else [])
                         + rows[i + 1:]}
    return None, {"inline_keyboard": rows}


def _message_day(message: dict, user):
    """The person's local day this message was sent on."""
    sent = message.get("date")
    if not sent:
        return local_today(user)
    return local_date(datetime.fromtimestamp(int(sent), timezone.utc), user_tz(user))


def _handle_action_callback(db: Session, callback: dict) -> None:
    """A tap that does something: act:<verb>:<id>, undo:<id>, srt:<go|always>.

    The spinner is always answered, and the tapped row becomes its own undo.
    """
    data = callback.get("data", "")
    user = _callback_user(db, callback)
    token = get_settings().telegram_bot_token
    message = callback.get("message") or {}
    chat_id = str((message.get("chat") or {}).get("id") or "")
    if user is None or not token:
        return
    keyboard = message.get("reply_markup") or {}
    said, swapped = "", None
    try:
        kind, _, rest = data.partition(":")
        if kind == "act":
            verb, _, ident = rest.partition(":")
            day = _message_day(message, user)
            row, _ = _with_row(keyboard, data, None)
            if verb in alfred_actions.HABIT_VERBS \
                    and (local_today(user) - day).days > 1:
                said = "That message is a few days old. Log it from the habit's calendar."
            else:
                action, said = alfred_actions.perform(
                    db, user, verb, int(ident), keyboard_row=row, on=day)
                if action is not None:
                    # In the conversation too, or he raises it again an hour on.
                    alfred_context.record_action(
                        db, user, f"[{alfred_actions.describe(action, local_today(user))}]",
                        about=(action.target_kind, action.target_id))
                    swapped = _with_row(keyboard, data, [alfred_buttons.undo(
                        action.id, alfred_buttons.undo_label(action.label))])[1]
        elif kind == "undo":
            before = alfred_actions.keyboard_row(db, user, int(rest))
            out = alfred_actions.undo(db, user, int(rest))
            if out["undone"]:
                said = "Undone."
                if out["left_alone"]:
                    said = "Undone, except what you changed since."
                swapped = _with_row(keyboard, data, before)[1]
            else:
                said = ("You changed that since, so I left it." if out["left_alone"]
                        else "Nothing left to undo there.")
        elif data == alfred_buttons.SORT:
            rows = autopilot.sort_late(db, user, local_today(user), origin="button")
            swapped = _with_row(keyboard, data, None)[1]
            said = "Sorted." if rows else "Nothing small is late."
            if rows and chat_id:
                today = local_today(user)
                _reply_markup(chat_id, "\n".join(
                    f"{alfred_actions.describe(r, today)}." for r in rows),
                    alfred_buttons.keyboard([[alfred_buttons.undo(rows[0].id)],
                                             [alfred_buttons.button("Always do this",
                                                                    alfred_buttons.ALWAYS)]]))
        elif data == alfred_buttons.ALWAYS:
            user.alfred_acts = True
            db.commit()
            swapped = _with_row(keyboard, data, None)[1]
            said = "Got it."
            if chat_id:
                _reply(chat_id, SORTED_NOTE)
    except ValueError as exc:
        # A rule refused it. The rule's own words say why.
        db.rollback()
        said = str(exc)[:190]
    except Exception as exc:
        db.rollback()
        logger.error("telegram_action_failed", error_type=type(exc).__name__, error=str(exc))
        said = "That did not work. Nothing was changed."
    finally:
        if callback.get("id"):
            telegram_service.answer_callback_query(token, callback["id"], said)
    if swapped is not None and chat_id and message.get("message_id"):
        telegram_service.edit_keyboard(token, chat_id, message["message_id"], swapped)


def _send_answer(db: Session, user, chat_id: str, reply: str, *,
                 can_retry: bool = False) -> Optional[int]:
    """Alfred's reply, with buttons where the next step is one of two taps."""
    keyboard, shown = None, reply
    row = alfred_agent.waiting_confirmation(db, user, reply)
    if row is not None:
        token = alfred_agent.confirm_token(row)
        receipt = not (row.action_type or "").startswith("delete_")
        # Typing YES still works. It just need not be asked for.
        shown = reply.replace(alfred_agent.ASK_TYPED, "").rstrip()
        keyboard = alfred_buttons.keyboard([[
            alfred_buttons.button("Yes, save it" if receipt else "Yes, delete",
                                  f"cfm:yes:{token}"),
            alfred_buttons.button("No" if receipt else "Keep", f"cfm:no:{token}")]])
    elif can_retry and alfred_agent.turn_failed(reply):
        asked = alfred_agent.last_request(db, user)
        if asked is not None:
            keyboard = alfred_buttons.keyboard(
                [[alfred_buttons.button("Try again", f"try:{asked.id}")]])
    if keyboard is None:
        return _reply(chat_id, reply)
    return _reply_markup(chat_id, shown, keyboard)


def _tapped_by(db: Session, callback: dict) -> tuple:
    """(user, token, chat id, message id) of a tap, or a None user."""
    message = callback.get("message") or {}
    return (_callback_user(db, callback), get_settings().telegram_bot_token,
            str((message.get("chat") or {}).get("id") or ""), message.get("message_id"))


async def _handle_confirm_callback(db: Session, callback: dict) -> None:
    """Yes or Keep, on the one confirmation this message asked for."""
    user, token, chat_id, message_id = _tapped_by(db, callback)
    if user is None or not token:
        return
    _, answer, ident = callback.get("data", "").split(":", 2)
    try:
        # In the turn's own slot: two quick taps must not save one receipt twice.
        async with alfred_agent.turn_lock(db, user):
            waiting, said = alfred_agent.answer_by_button(db, user, ident, answer == "yes")
    except alfred_agent.TurnBusyError:
        waiting, said = False, alfred_agent.STILL_WORKING_REPLY
    except Exception as exc:
        db.rollback()
        logger.error("telegram_confirm_failed", error_type=type(exc).__name__, error=str(exc))
        waiting, said = False, "That did not work. Nothing was changed."
    if callback.get("id"):
        telegram_service.answer_callback_query(token, callback["id"], "")
    if chat_id and message_id:
        telegram_service.edit_keyboard(token, chat_id, message_id, None)
    if chat_id:
        _reply(chat_id, said)
    if waiting:
        alfred_context.record_action(db, user, f"[{said}]")


async def _handle_retry_callback(db: Session, callback: dict) -> None:
    """Send the same request again, so nobody has to type it twice."""
    user, token, chat_id, message_id = _tapped_by(db, callback)
    if user is None or not token or not chat_id:
        return
    try:
        asked = alfred_agent.request_by_id(db, user, int(callback["data"].split(":", 1)[1]))
    except ValueError:
        asked = None
    if callback.get("id"):
        telegram_service.answer_callback_query(
            token, callback["id"], "" if asked else "Send that one again.")
    # Before the work, not after: a second tap must not do it twice.
    if message_id:
        telegram_service.edit_keyboard(token, chat_id, message_id, None)
    if asked is None:
        return
    text, session_id, media = asked.content, asked.session_id, []
    try:
        async with alfred_agent.turn_lock(db, user):
            async with _typing(chat_id):
                reply = await alfred_agent.run_turn(
                    db, user, text, session_id=session_id, media_sink=media)
    except alfred_agent.TurnBusyError:
        _reply(chat_id, alfred_agent.STILL_WORKING_REPLY)
        return
    sent_id = _send_answer(db, user, chat_id, reply, can_retry=True)
    alfred_context.attach_reply_id(db, user, reply, sent_id)
    _deliver_media(chat_id, media)


def _handle_job_callback(db: Session, callback: dict) -> None:
    """Work he was given: job:do:<mission>, job:read|edit|again:<job>."""
    user, token, chat_id, message_id = _tapped_by(db, callback)
    if user is None or not token or not chat_id:
        return
    said, drop, body, job = "", False, "", None
    try:
        _, verb, ident = callback.get("data", "").split(":", 2)
        if verb == "do":
            job = alfred_jobs.start(db, user, mission_id=int(ident))
            said, drop = "On it. I'll send it when it's ready.", True
            alfred_context.record_action(db, user, f"[Gave you this to do: {job.title}]",
                                         about=("job", job.id))
        elif verb == "again":
            alfred_jobs.revise(db, user, int(ident), "")
            said, drop = "Trying again.", True
        elif verb == "edit":
            said = "Reply to this message and say what to change."
        elif verb == "read":
            job = alfred_jobs.get(db, user, int(ident))
            body = alfred_jobs.result(db, job) if job else ""
            if body:
                alfred_jobs.seen(db, user, job.id)
            else:
                said = "That note is gone."
    except ValueError as exc:
        db.rollback()
        said = str(exc)[:190]
    except Exception as exc:
        db.rollback()
        logger.error("telegram_job_failed", error_type=type(exc).__name__, error=str(exc))
        said = "That did not work. Nothing was started."
    if callback.get("id"):
        telegram_service.answer_callback_query(token, callback["id"], said)
    if drop and message_id:
        keyboard = (callback.get("message") or {}).get("reply_markup") or {}
        telegram_service.edit_keyboard(
            token, chat_id, message_id, _with_row(keyboard, callback["data"], None)[1])
    if body:
        sent = _reply(chat_id, body)
        # Only the start of it goes into the conversation: the whole text would
        # be read again with every later message. A reply still finds the job.
        alfred_context.record_outbound(
            db, user, f"{job.title}\n\n{body[:300]}", origin="work",
            telegram_message_id=sent, about=("job", job.id))


async def _handle_callback_query(db: Session, callback: dict) -> None:
    """Handle inline keyboard callbacks (reminders, wizard steps, session switch)."""
    data = callback.get("data", "")

    if data.startswith(("act:", "undo:", "srt:")):
        _handle_action_callback(db, callback)
        return

    if data.startswith("cfm:"):
        await _handle_confirm_callback(db, callback)
        return

    if data.startswith("try:"):
        await _handle_retry_callback(db, callback)
        return

    if data.startswith("job:"):
        _handle_job_callback(db, callback)
        return

    if data.startswith("rem:"):
        _handle_reminder_callback(db, callback)
        return

    if data.startswith("wprov:") or data.startswith("wmodel:"):
        from_user = callback.get("from") or {}
        telegram_user_id = str(from_user.get("id", ""))
        if telegram_user_id:
            try:
                cb_user = get_user_by_telegram_chat_id(telegram_user_id, db)
            except Exception:
                cb_user = None
            if cb_user is not None:
                await setup_wizard.handle_callback(db, cb_user, callback)
        return

    if not data.startswith("switch:"):
        return

    settings = get_settings()
    if not settings.telegram_bot_token:
        return

    try:
        session_id = int(data.split(":", 1)[1])
    except (ValueError, IndexError):
        return

    # Resolve the user from the callback's from field
    from_user = callback.get("from") or {}
    telegram_user_id = str(from_user.get("id", ""))
    if not telegram_user_id:
        return

    try:
        user = get_user_by_telegram_chat_id(telegram_user_id, db)
    except Exception:
        user = None
    if user is None:
        return

    # Verify ownership
    session = (
        db.query(models.BatAlfredSession)
        .filter_by(id=session_id, owner_id=user.id)
        .first()
    )
    if session is None:
        telegram_service.answer_callback_query(settings.telegram_bot_token, callback["id"], "Session not found.")
        return

    alfred_agent.set_active_session(db, user, session_id)
    telegram_service.answer_callback_query(settings.telegram_bot_token, callback["id"])

    # Reply confirmation to the chat
    chat_id = str(callback.get("message", {}).get("chat", {}).get("id", ""))
    if chat_id:
        _reply(chat_id, f"Switched to: {session.title}")


# Everything you can type at Alfred. Anything that is not one of these is
# simply talked to him in plain language, which is the point of him.
HELP_TEXT = """Just talk to me. Tell me what to add, move, finish or look up, several things at once if you like. A voice note or a photo works too.

I can do some of it for you: research, drafts, study sheets, plans. Say what you need and I'll bring it back finished.

/today — what is late, due and left today
/help — this list
/new — start a fresh conversation (Alfred keeps the old one)
/chats — list recent conversations and switch between them
/chats <word> — search conversations by title
/rename <title> — rename the current conversation
/setkey — set up your AI provider, guided
/setkey <provider> <model> <key> — set it in one line
/cancel — call off anything awaiting your confirmation"""


# Telegram clears the typing indicator after ~5s, so it is refreshed while a
# turn runs. This is the whole of Alfred's "I am working on it" signal: before
# it existed a multi-step turn was indistinguishable from a dead bot.
TYPING_REFRESH_SECONDS = 4.0


async def _keep_typing(chat_id: str) -> None:
    """Hold the typing indicator open until cancelled."""
    settings = get_settings()
    while True:
        telegram_service.send_chat_action(settings.telegram_bot_token, chat_id, "typing")
        await asyncio.sleep(TYPING_REFRESH_SECONDS)


@asynccontextmanager
async def _typing(chat_id: str):
    """Show "typing…" for as long as the block runs, whatever its outcome."""
    task = asyncio.create_task(_keep_typing(chat_id))
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass


def _deliver_media(chat_id: str, media: list) -> None:
    """Send any images Alfred produced this turn (charts) via sendPhoto."""
    if not media:
        return
    settings = get_settings()
    if not settings.telegram_bot_token:
        return
    for item in media:
        telegram_service.send_telegram_photo(
            settings.telegram_bot_token, chat_id, item["png"], item.get("caption", ""),
        )


def _reply(chat_id: str, text: str) -> Optional[int]:
    """Send a reply. Returns Telegram's id for it, so a reply TO it resolves."""
    settings = get_settings()
    if not settings.telegram_bot_token:
        logger.error("telegram_not_configured", hint="Set TELEGRAM_BOT_TOKEN in Railway.")
        return None
    return telegram_service.message_id_of(
        telegram_service.send_telegram_message(
            settings.telegram_bot_token, chat_id, text))


def _reply_markup(chat_id: str, text: str, reply_markup: dict) -> Optional[int]:
    settings = get_settings()
    if not settings.telegram_bot_token:
        logger.error("telegram_not_configured", hint="Set TELEGRAM_BOT_TOKEN in Railway.")
        return None
    return telegram_service.message_id_of(telegram_service.send_telegram_message(
        settings.telegram_bot_token, chat_id, text, reply_markup=reply_markup))
