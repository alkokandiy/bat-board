"""When Alfred speaks without being asked.

There used to be twenty-three reasons to, each worded by a model from a page
of notes about psychology. All of it was true and none of it was read. What
is left passes one test: is there something to DO here that the person would
want to know about now? So every message names the thing, and nearly every one
carries the button that deals with it.

  SIGNAL: looks at the board and returns a Nudge, or None.
  KEY:    the specific occasion ("countdown:12:7d"). A UNIQUE row in
          bat_nudge_log makes an occasion fire once, ever.
  GUARDS: quiet hours, a daily cap, a cooldown, not mid-conversation, and
          silence after two that went unanswered.

The words are written here and sent as they are. No model rewrites them: that
is how two titles once became one and a plain fact became a remark about
somebody's state of mind. And nothing is raised here that the day's briefing
has already said or is about to.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from typing import Callable, Dict, List, Optional

import structlog

import models
from services import activity, alfred_buttons, autopilot, briefing_service, habit_service
from services.countdown_service import days_remaining_for
from services.timezones import day_bounds_utc, user_tz

log = structlog.get_logger(__name__)

DEFAULT_QUIET_START = "22:00"
DEFAULT_QUIET_END = "08:00"
DEFAULT_PER_DAY = 1
# Minimum gap between any two of these.
GLOBAL_COOLDOWN = timedelta(hours=4)
# Two in a row with no answer, and he stops. Silence is the clearest signal
# there is that these are not wanted right now.
UNANSWERED_LIMIT = 2
# If they've just been talking to Alfred, don't interrupt with a nudge.
RECENT_CHAT_QUIET = timedelta(minutes=60)
# How long after a reminder Alfred keeps his own thoughts to himself. The
# reminder was asked for and fires regardless; an unsolicited message
# arriving beside it is what turns a useful ping into "notifications".
REMINDER_QUIET = timedelta(minutes=90)
# How long before something on the calendar he mentions it.
EVENT_LEAD = timedelta(minutes=60)
# An appointment is not an opinion. It is worth saying on a day he has already
# spoken, and it does not use up the day's one remark.
ALWAYS_WELCOME = ("event",)


def _naive(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass
class Nudge:
    """One thing worth saying, exactly as it will be sent."""

    key: str
    kind: str
    priority: int
    draft: str
    keyboard: Optional[dict] = None
    about: Optional[tuple] = None   # ("mission", 12): what a reply refers to


@dataclass
class Ctx:
    """Everything the signals look at, gathered once."""

    user: models.BatAccount
    local_now: datetime
    today: object
    open_missions: list
    overdue: list
    countdowns: list
    events_soon: list
    habits_pending: list
    morning: object = None          # enabled briefings only
    night: object = None
    has_any_briefing: bool = False
    account_age_days: int = 0
    # Reminders that went unanswered often enough to retire themselves. The
    # scheduler has stopped sending them; this is where he says so, once.
    dead_reminders: list = field(default_factory=list)
    auto_moves: dict = field(default_factory=dict)
    today_window: object = None


def build_context(db, user: models.BatAccount, local_now: datetime) -> Ctx:
    today = local_now.date()
    now_utc = local_now.astimezone(timezone.utc)
    d_start, _ = day_bounds_utc(today, user_tz(user))

    open_missions = (
        db.query(models.BatMission)
        .filter(models.BatMission.owner_id == user.id,
                models.BatMission.status == "pending",
                models.BatMission.is_dismissed.is_(False))
        .all()
    )
    habits = db.query(models.BatHabit).filter(models.BatHabit.owner_id == user.id).all()
    briefs = db.query(models.BatBriefing).filter(models.BatBriefing.owner_id == user.id).all()
    live = {b.kind: b for b in briefs if b.enabled}
    created = _aware(getattr(user, "created_at", None))
    return Ctx(
        user=user, local_now=local_now, today=today,
        open_missions=open_missions,
        overdue=[m for m in open_missions
                 if m.due_date is not None and m.due_date.date() < today],
        countdowns=(db.query(models.BatCountdown)
                    .filter(models.BatCountdown.owner_id == user.id,
                            models.BatCountdown.target_date >= _naive(d_start)).all()),
        events_soon=(db.query(models.CalendarEvent)
                     .filter(models.CalendarEvent.owner_id == user.id,
                             models.CalendarEvent.start_time >= _naive(now_utc),
                             models.CalendarEvent.start_time <= _naive(now_utc + EVENT_LEAD))
                     .order_by(models.CalendarEvent.start_time).all()),
        # Not due, resting, finished or already kept this week is not
        # outstanding, and none of it is something to raise with them.
        habits_pending=habit_service.still_to_keep(db, user, habits),
        morning=live.get("morning"), night=live.get("night"),
        has_any_briefing=bool(briefs),
        account_age_days=(now_utc - created).days if created else 0,
        dead_reminders=(db.query(models.BatReminder)
                        .filter(models.BatReminder.owner_id == user.id,
                                models.BatReminder.enabled.is_(True),
                                models.BatReminder.suspended_at.isnot(None))
                        .order_by(models.BatReminder.suspended_at).all()),
        auto_moves=autopilot.auto_moves(db, user),
        today_window=activity.observed_day(db, user, today),
    )


# --- signals ----------------------------------------------------------------

COUNTDOWN_MARKS = (30, 14, 7, 3, 1)
# Nothing touched for this long is a decision nobody has made.
FORGOTTEN_AFTER = timedelta(days=60)
OVERDUE_PILE = 3


def sig_event_soon(ctx: Ctx) -> Optional[Nudge]:
    if not ctx.events_soon:
        return None
    ev = ctx.events_soon[0]
    at = _aware(ev.start_time).astimezone(user_tz(ctx.user))
    return Nudge(key=f"event:{ev.id}:{at.date().isoformat()}", kind="event", priority=90,
                 draft=f"{ev.title} at {at.strftime('%H:%M')}.", about=("event", ev.id))


def sig_countdown_horizon(ctx: Ctx) -> Optional[Nudge]:
    """A date they set is getting close. The morning brief says this if there is one."""
    if ctx.morning is not None and ctx.morning.include_events:
        return None
    near = [(days_remaining_for(c.target_date), c) for c in ctx.countdowns]
    near = [(d, c) for d, c in near if d in COUNTDOWN_MARKS]
    if not near:
        return None
    days, c = min(near, key=lambda x: x[0])
    when = "tomorrow" if days == 1 else f"in {days} days"
    return Nudge(key=f"countdown:{c.id}:{days}d", kind="countdown",
                 priority=60 + (30 - days), draft=f"{c.title} is {when}.")


def sig_habit_at_risk(ctx: Ctx) -> Optional[Nudge]:
    """Kept for days, not yet today, and the evening is here.

    Says what is left and stops. Threatening the run is what makes one missed
    day turn into giving up.
    """
    if ctx.local_now.hour < 19 or (ctx.night is not None and ctx.night.include_habits):
        return None
    going = [h for h in ctx.habits_pending if (h.streak or 0) >= 3]
    if not going:
        return None
    h = max(going, key=lambda x: x.streak or 0)
    small = (h.minimum_viable or "").strip().rstrip(".")
    return Nudge(key=f"habit:{h.id}:{ctx.today.isoformat()}", kind="habit", priority=55,
                 draft=(f"{h.name} is still open today."
                        + (f" The short version counts: {small}." if small else "")),
                 keyboard=alfred_buttons.keyboard(
                     alfred_buttons.habit_rows([h])
                     + [[alfred_buttons.button("Rest today", f"act:rest:{h.id}")]]),
                 about=("habit", h.id))


def sig_overdue_pileup(ctx: Ctx) -> Optional[Nudge]:
    """Several late things and no morning brief to say so."""
    if len(ctx.overdue) < OVERDUE_PILE or ctx.morning is not None:
        return None
    late = sorted(ctx.overdue, key=lambda m: (autopilot.rank(m), m.due_date, m.id))
    shown = late[:alfred_buttons.MAX_MISSIONS]
    lines = [f"{i}. {m.title}" for i, m in enumerate(shown, 1)]
    if len(late) > len(shown):
        lines.append(f"And {len(late) - len(shown)} more.")
    rows = [alfred_buttons.mission_row(i, m) for i, m in enumerate(shown, 1)]
    if any((m.priority or "medium") in autopilot.SMALL for m in late):
        rows.append([alfred_buttons.button("Sort the small ones for me", alfred_buttons.SORT)])
    week = ctx.local_now.isocalendar()
    return Nudge(key=f"overdue:{week[0]}-{week[1]}", kind="overdue", priority=50,
                 draft="These are late:\n" + "\n".join(lines),
                 keyboard=alfred_buttons.keyboard(rows))


def sig_decide(ctx: Ctx) -> Optional[Nudge]:
    """Something that keeps not happening. Ask once, with every answer a tap."""
    moved = [m for m in ctx.overdue
             if ctx.auto_moves.get(m.id, 0) >= autopilot.MAX_AUTO_MOVES]
    if moved and ctx.morning is None:
        m, why = moved[0], "keeps getting moved"
    else:
        cutoff = ctx.local_now.astimezone(timezone.utc) - FORGOTTEN_AFTER
        old = [m for m in ctx.open_missions
               if m.due_date is None and not (m.focus_minutes or 0)
               and m.created_at and _aware(m.created_at) < cutoff]
        if not old:
            return None
        m = min(old, key=lambda x: _aware(x.created_at))
        why = f"has been waiting since {_aware(m.created_at).strftime('%B')}"
    return Nudge(key=f"decide:{m.id}", kind="decide", priority=30,
                 draft=f"{m.title} {why}. Do it, or drop it?",
                 keyboard=alfred_buttons.keyboard(alfred_buttons.decide_rows(m)),
                 about=("mission", m.id))


def sig_untracked_day(ctx: Ctx) -> Optional[Nudge]:
    """A busy day with nothing written down, and no night brief to mention it.

    Recording that depends on remembering to press start is empty on exactly
    the busiest days, so he offers to do the writing. The hours he saw them
    about are not stated: being online is not a claim about working.
    """
    w = ctx.today_window
    if (w is None or not activity.looks_like_an_untracked_day(w)
            or ctx.local_now.hour < 18
            or (ctx.night is not None and ctx.night.include_focus)):
        return None
    return Nudge(key=f"untracked:{w.day.isoformat()}", kind="offer_reconstruct", priority=26,
                 draft=("Nothing is logged for today. Tell me roughly what you worked on "
                        "and I will add it. \u201cTwo hours on the report\u201d is enough."))


def sig_reminder_not_working(ctx: Ctx) -> Optional[Nudge]:
    """A reminder that stopped getting answers has been stopped. Say so once.

    The reminder failed, not the person, so it says what happened and offers
    both ways out.
    """
    if not ctx.dead_reminders:
        return None
    r = ctx.dead_reminders[0]
    times = r.consecutive_ignored or 0
    unanswered = (f"It went out {times} times with no answer." if times > 1
                  else "It kept going unanswered.")
    return Nudge(key=f"reminder_dead:{r.id}", kind="reminder_dead", priority=45,
                 draft=(f"I paused the {briefing_service.when_label(r)} reminder "
                        f"\u201c{r.message}\u201d. {unanswered} "
                        f"A different time might work better."),
                 keyboard=alfred_buttons.keyboard([[
                     alfred_buttons.button("Start it again", f"rem:resume:{r.id}"),
                     alfred_buttons.button("Turn it off", f"rem:stop:{r.id}")]]),
                 about=("reminder", r.id))


def sig_first_briefing_offer(ctx: Ctx) -> Optional[Nudge]:
    """Settled in, with a board, and never offered a morning summary."""
    if ctx.has_any_briefing or ctx.account_age_days < 5 or not ctx.open_missions:
        return None
    return Nudge(key="offer:firstbriefing", kind="offer_briefing", priority=33,
                 draft=("Want a short message each morning with what is due and what is "
                        "late? Tell me a time, like \u201cevery day at 8\u201d."))


SIGNALS: List[Callable[[Ctx], Optional[Nudge]]] = [
    sig_event_soon,
    sig_countdown_horizon,
    sig_habit_at_risk,
    sig_overdue_pileup,
    sig_reminder_not_working,
    sig_first_briefing_offer,
    sig_decide,
    sig_untracked_day,
]


# --- guards -----------------------------------------------------------------

def _parse_hhmm(value: Optional[str], fallback: str) -> time:
    try:
        hh, mm = (value or fallback).split(":")
        return time(int(hh), int(mm))
    except (ValueError, AttributeError):
        hh, mm = fallback.split(":")
        return time(int(hh), int(mm))


def in_quiet_hours(user: models.BatAccount, local_now: datetime) -> bool:
    """Quiet window wraps midnight (e.g. 22:00 → 08:00)."""
    start = _parse_hhmm(getattr(user, "nudge_quiet_start", None), DEFAULT_QUIET_START)
    end = _parse_hhmm(getattr(user, "nudge_quiet_end", None), DEFAULT_QUIET_END)
    now_t = local_now.time()
    if start <= end:
        return start <= now_t < end
    return now_t >= start or now_t < end


def may_nudge(db, user: models.BatAccount, local_now: datetime) -> bool:
    """All the "don't be annoying" rules, in one place."""
    if not getattr(user, "nudges_enabled", True):
        return False
    if in_quiet_hours(user, local_now):
        return False

    today = local_now.date().isoformat()
    cap = getattr(user, "nudges_per_day", None) or DEFAULT_PER_DAY
    sent_today = (
        db.query(models.BatNudgeLog)
        .filter(models.BatNudgeLog.owner_id == user.id,
                models.BatNudgeLog.kind.notin_(ALWAYS_WELCOME),
                models.BatNudgeLog.local_date == today)
        .count()
    )
    if sent_today >= cap:
        return False

    now_utc = local_now.astimezone(timezone.utc)
    last = (
        db.query(models.BatNudgeLog)
        .filter(models.BatNudgeLog.owner_id == user.id)
        .order_by(models.BatNudgeLog.sent_at.desc())
        .first()
    )
    if last is not None and now_utc - _aware(last.sent_at) < GLOBAL_COOLDOWN:
        return False

    # A reminder the user asked for always fires on time — it is their own
    # instruction, not Alfred's idea, so it is never held back. The yielding
    # goes the other way: a nudge landing a minute after the 9pm reminder
    # is two notifications in one breath, and it is the one nobody
    # asked for that should wait.
    last_reminder = (
        db.query(models.BatReminderLog)
        .filter(models.BatReminderLog.owner_id == user.id)
        .order_by(models.BatReminderLog.sent_at.desc())
        .first()
    )
    if last_reminder is not None and now_utc - _aware(last_reminder.sent_at) < REMINDER_QUIET:
        return False

    # Mid-conversation? Leave them be. THEIR messages only: Alfred's own
    # unprompted sends are recorded here now, and him having just spoken is
    # not a reason to leave him alone — it would let one nudge silence the
    # next for an hour, and a morning brief silence the morning.
    last_msg = (
        db.query(models.BatAlfredMessage)
        .filter(models.BatAlfredMessage.owner_id == user.id,
                models.BatAlfredMessage.role == "user")
        .order_by(models.BatAlfredMessage.created_at.desc())
        .first()
    )
    if last_msg is not None and now_utc - _aware(last_msg.created_at) < RECENT_CHAT_QUIET:
        return False

    if unanswered_run(db, user) >= UNANSWERED_LIMIT:
        return False
    return True


def unanswered_run(db, user: models.BatAccount) -> int:
    """How many proactive messages in a row have drawn no reply.

    A reply is any message from the user after the nudge was sent, or a tap on
    one of its buttons, which is recorded as theirs. They need not acknowledge
    it, only still be there. Resets to zero the moment they
    say anything, so this quietens a bad stretch without ever silencing him
    for good.
    """
    recent = (
        db.query(models.BatNudgeLog)
        .filter(models.BatNudgeLog.owner_id == user.id,
                # "Dentist at 14:00" does not ask for an answer.
                models.BatNudgeLog.kind.notin_(ALWAYS_WELCOME))
        .order_by(models.BatNudgeLog.sent_at.desc())
        .limit(UNANSWERED_LIMIT)
        .all()
    )
    if not recent:
        return 0
    last_user_msg = (
        db.query(models.BatAlfredMessage.created_at)
        .filter(models.BatAlfredMessage.owner_id == user.id,
                models.BatAlfredMessage.role == "user")
        .order_by(models.BatAlfredMessage.created_at.desc())
        .first()
    )
    spoke_at = _aware(last_user_msg[0]) if last_user_msg else None
    run = 0
    for row in recent:
        sent = _aware(row.sent_at)
        if spoke_at is not None and spoke_at > sent:
            break        # they answered after this one; the run ends here
        run += 1
    return run


def already_sent(db, user: models.BatAccount, key: str) -> bool:
    return db.query(models.BatNudgeLog.id).filter(
        models.BatNudgeLog.owner_id == user.id,
        models.BatNudgeLog.nudge_key == key).first() is not None


# --- not the same thing again ------------------------------------------------
# A unique key stops the same OCCASION repeating. These stop the same KIND of
# remark repeating: being told about late things every afternoon is noise,
# however true it is.

KIND_MIN_GAP_DAYS: Dict[str, int] = {
    # Tied to a real date or a real change, so there is nothing to space out.
    "countdown": 0,
    "event": 0,
    "reminder_dead": 0,
    "habit": 2,
    "offer_reconstruct": 3,
    "overdue": 6,
    "decide": 7,
    "offer_briefing": 28,
}
DEFAULT_KIND_GAP_DAYS = 6
HISTORY_DAYS = 21
# Each recent use of a kind costs it this much priority, so attention moves on.
ROTATION_PENALTY = 14
# However tired a kind becomes, it may always return eventually.
MAX_KIND_GAP_DAYS = 45


def recent_history(db, user: models.BatAccount, local_now: datetime,
                   days: int = HISTORY_DAYS) -> List[models.BatNudgeLog]:
    cutoff = _naive(local_now.astimezone(timezone.utc) - timedelta(days=days))
    return (
        db.query(models.BatNudgeLog)
        .filter(models.BatNudgeLog.owner_id == user.id,
                models.BatNudgeLog.sent_at >= cutoff)
        .order_by(models.BatNudgeLog.sent_at.desc())
        .all()
    )


def evaluate(db, user: models.BatAccount, local_now: datetime) -> Optional[Nudge]:
    """The single best thing worth saying right now, or None."""
    if not getattr(user, "nudges_enabled", True) or in_quiet_hours(user, local_now):
        return None
    allowed = may_nudge(db, user, local_now)
    ctx = build_context(db, user, local_now)
    candidates = []
    for signal in SIGNALS:
        try:
            n = signal(ctx)
        except Exception as exc:          # one bad signal must not kill the rest
            log.warning("nudge_signal_failed", signal=signal.__name__, error=str(exc))
            continue
        if n is not None and (allowed or n.kind in ALWAYS_WELCOME) \
                and not already_sent(db, user, n.key):
            candidates.append(n)
    if not candidates:
        return None

    now_utc = local_now.astimezone(timezone.utc)
    last_by_kind: Dict[str, datetime] = {}
    used: Counter = Counter()
    for row in recent_history(db, user, local_now):      # newest first
        last_by_kind.setdefault(row.kind, _aware(row.sent_at))
        used[row.kind] += 1

    fresh = []
    for n in candidates:
        base = KIND_MIN_GAP_DAYS.get(n.kind, DEFAULT_KIND_GAP_DAYS)
        if base == 0:
            fresh.append((n.priority, n))
            continue
        # Every recent use widens the next gap. Something that stays true
        # would otherwise come back on schedule for ever.
        gap = min(base * (1 + used[n.kind]), MAX_KIND_GAP_DAYS)
        last = last_by_kind.get(n.kind)
        if last is None or now_utc - last >= timedelta(days=gap):
            fresh.append((n.priority - ROTATION_PENALTY * used[n.kind], n))
    return max(fresh, key=lambda x: x[0])[1] if fresh else None


def remember_text(db, user: models.BatAccount, key: str, text: str) -> None:
    """Store the words that actually went out.

    Best-effort: failing to remember a phrasing must never cost the user a
    message that was already delivered.
    """
    try:
        row = (db.query(models.BatNudgeLog)
               .filter(models.BatNudgeLog.owner_id == user.id,
                       models.BatNudgeLog.nudge_key == key).first())
        if row is not None:
            row.sent_text = (text or "")[:1000]
            db.commit()
    except Exception as exc:
        db.rollback()
        log.warning("nudge_remember_failed", error=str(exc))


def record(db, user: models.BatAccount, nudge: Nudge, local_now: datetime) -> bool:
    """Claim the occasion. False if another tick already sent it."""
    from sqlalchemy.exc import IntegrityError

    row = models.BatNudgeLog(
        owner_id=user.id, nudge_key=nudge.key, kind=nudge.kind,
        local_date=local_now.date().isoformat(),
    )
    db.add(row)
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False
