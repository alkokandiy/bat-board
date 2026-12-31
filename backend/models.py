from sqlalchemy import Column, Integer, String, ForeignKey, Boolean, UniqueConstraint
from sqlalchemy import BigInteger, Date, Float, Text
from sqlalchemy import DateTime as _SQLDateTime
from sqlalchemy.orm import relationship
from sqlalchemy.types import TypeDecorator
from datetime import datetime, timezone
from sqlalchemy import false as sa_false

from database import Base


class DateTime(TypeDecorator):
    """Timestamp stored as naive UTC, always returned timezone-aware (UTC).

    Columns are TIMESTAMP WITHOUT TIME ZONE. Without this, values came back
    naive and were serialized without an offset, so browsers parsed UTC
    times as local time (events/countdowns shifted by the user's offset and
    drifted on every edit), and naive-vs-aware arithmetic crashed. Aware
    inputs in any offset are converted to UTC; naive inputs are taken as UTC.
    """

    impl = _SQLDateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value



class BatAccount(Base):
    __tablename__ = "bat_account"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    points = Column(Integer, default=0, nullable=False)
    bat_level = Column(String, default="The Recruit", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    # IANA zone name (e.g. "Asia/Tashkent"); day boundaries are computed in it.
    timezone = Column(String, nullable=True)
    # How Alfred addresses this user (e.g. "Master Wayne"); None = username.
    alfred_address = Column(String, nullable=True)
    # Proactive check-ins ("nudges"): Alfred reaching out unprompted when
    # something on the board deserves a word. Quiet hours are local HH:MM.
    nudges_enabled = Column(Boolean, default=True, server_default="1", nullable=False)
    nudge_quiet_start = Column(String, nullable=True)   # default 22:00
    nudge_quiet_end = Column(String, nullable=True)     # default 08:00
    nudges_per_day = Column(Integer, nullable=True)     # NULL = nudges.DEFAULT_PER_DAY
    # May Alfred tidy small late things himself, and report it? NULL and False
    # both mean "ask me first": nobody's dates move until they have said so.
    alfred_acts = Column(Boolean, nullable=True)
    # May he pick one thing a night and do it? Separate from the switch above:
    # moving a date and spending their AI key on a draft are different trusts.
    alfred_overnight = Column(Boolean, nullable=True)
    # The finance track, which can be switched off entirely. Tri-state on
    # purpose: NULL means "never decided" and is resolved at read time to "on
    # if they already have finance data", so nobody is backfilled into a money
    # module they never asked for and nobody using one loses it.
    finance_enabled = Column(Boolean, nullable=True)
    # ISO 4217 code every report is converted into. NULL until they choose;
    # never defaulted in code, because rule 1 says no currency is the house one.
    main_currency = Column(String, nullable=True)
    # Which day of the month a budget month starts on. Salary dates, not the
    # 1st, are what make a month match a life. NULL = the 1st.
    period_start_day = Column(Integer, nullable=True)
    # When this person was told that reading a receipt sends the photograph
    # to their AI provider. NULL means never — which is why the first
    # reading says it and the ones after do not.
    receipt_notice_at = Column(DateTime, nullable=True)
    # Whether Alfred may read individual transactions or only totals. NULL
    # resolves to True — today's behaviour — because taking a working ability
    # away from someone who asked for nothing is rule 3. See migration 042
    # for why this inverts the report's recommended default on purpose.
    alfred_sees_rows = Column(Boolean, nullable=True)
    # Embedded in every JWT ("tv"); bumping it revokes all issued tokens.
    token_version = Column(Integer, default=0, server_default="0", nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    missions = relationship("BatMission", back_populates="owner", cascade="all, delete-orphan")
    lists = relationship("BatList", back_populates="owner", cascade="all, delete-orphan")
    sections = relationship("BatSection", back_populates="owner", cascade="all, delete-orphan")
    habits = relationship("BatHabit", back_populates="owner", cascade="all, delete-orphan")
    materials = relationship("BatMaterial", back_populates="owner", cascade="all, delete-orphan")
    logs = relationship("BatLog", back_populates="owner", cascade="all, delete-orphan")
    focus_sessions = relationship("BatFocus", back_populates="owner", cascade="all, delete-orphan")
    calendar_events = relationship("CalendarEvent", back_populates="owner", cascade="all, delete-orphan")
    notes = relationship("BatNote", back_populates="owner", cascade="all, delete-orphan")
    countdowns = relationship("BatCountdown", back_populates="owner", cascade="all, delete-orphan")
    personal_access_tokens = relationship("BatPersonalAccessToken", back_populates="owner", cascade="all, delete-orphan")
    telegram_link_codes = relationship("BatTelegramLinkCode", back_populates="owner", cascade="all, delete-orphan")
    finance_accounts = relationship("FinanceAccount", back_populates="owner", cascade="all, delete-orphan")
    finance_categories = relationship("FinanceCategory", back_populates="owner", cascade="all, delete-orphan")
    finance_transactions = relationship("FinanceTransaction", back_populates="owner", cascade="all, delete-orphan")
    finance_goals = relationship("FinanceGoal", back_populates="owner", cascade="all, delete-orphan")
    alfred_messages = relationship("BatAlfredMessage", back_populates="owner", cascade="all, delete-orphan")
    alfred_sessions = relationship("BatAlfredSession", back_populates="owner", cascade="all, delete-orphan",
                                    foreign_keys="[BatAlfredSession.owner_id]")
    pending_alfred_actions = relationship("BatPendingAlfredAction", back_populates="owner", cascade="all, delete-orphan")
    alfred_usage = relationship("BatAlfredUsage", back_populates="owner", cascade="all, delete-orphan")
    ai_provider_config = relationship("BatAIProviderConfig", back_populates="owner", cascade="all, delete-orphan", uselist=False)
    briefings = relationship("BatBriefing", back_populates="owner", cascade="all, delete-orphan")
    reminders = relationship("BatReminder", back_populates="owner", cascade="all, delete-orphan")

    active_alfred_session_id = Column(Integer, ForeignKey("bat_alfred_sessions.id", ondelete="SET NULL"), nullable=True)


class BatList(Base):
    """A grouping of missions. Archived keeps the name and its history
    without keeping its place in the rail."""

    __tablename__ = "bat_lists"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    color = Column(String, nullable=True)
    icon = Column(String, nullable=True)
    position = Column(Integer, default=0, nullable=False)
    archived = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"),
                      nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="lists")
    missions = relationship("BatMission", back_populates="bat_list")
    sections = relationship("BatSection", back_populates="bat_list",
                            cascade="all, delete-orphan")


class BatSection(Base):
    """A subdivision of one list. Meaningless outside it, which is why a
    mission's section must belong to the mission's own list."""

    __tablename__ = "bat_sections"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    position = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    list_id = Column(Integer, ForeignKey("bat_lists.id", ondelete="CASCADE"),
                     nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"),
                      nullable=False, index=True)
    bat_list = relationship("BatList", back_populates="sections")
    owner = relationship("BatAccount", back_populates="sections")
    missions = relationship("BatMission", back_populates="section")


class BatMission(Base):
    __tablename__ = "bat_missions"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True, nullable=False)
    description = Column(String, nullable=True)
    due_date = Column(DateTime, nullable=True)
    priority = Column(String, default="medium", nullable=False)
    status = Column(String, default="pending", nullable=False)
    tags = Column(String, nullable=True)
    is_pinned = Column(Boolean, default=False, nullable=False)
    is_dismissed = Column(Boolean, default=False, nullable=False)
    location = Column(String, nullable=True)
    notes = Column(String, nullable=True)
    subtasks = Column(String, nullable=True)
    focus_minutes = Column(Integer, default=0, nullable=False)
    completed_focus_sessions = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    completed_at = Column(DateTime, nullable=True)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False)
    # NULL is the Inbox: unfiled, not a list of its own. SET NULL so deleting
    # a list refiles its missions rather than deleting them.
    list_id = Column(Integer, ForeignKey("bat_lists.id", ondelete="SET NULL"),
                     nullable=True, index=True)
    # NULL is "in the list, not in a section". A section always belongs to
    # the mission's own list — see section_service.resolve.
    section_id = Column(Integer, ForeignKey("bat_sections.id", ondelete="SET NULL"),
                        nullable=True, index=True)
    owner = relationship("BatAccount", back_populates="missions")
    bat_list = relationship("BatList", back_populates="missions")
    section = relationship("BatSection", back_populates="missions")
    calendar_events = relationship("CalendarEvent", back_populates="mission")


class BatHabit(Base):
    __tablename__ = "bat_habits"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True, nullable=False)
    description = Column(String, nullable=True)
    # daily | weekly | monthly | interval. The columns below say WHICH days
    # within that; all NULL means "any day in the period", which is what
    # every habit meant before there was anywhere to be specific.
    frequency = Column(String, default="daily", nullable=False)
    weekdays = Column(String, nullable=True)        # weekly: CSV of 0-6, Mon=0
    day_of_month = Column(Integer, nullable=True)   # monthly: 1-31, clamped to month end
    interval_days = Column(Integer, nullable=True)  # interval: every N days from creation
    streak = Column(Integer, default=0, nullable=False)
    # The longest run ever reached. A counter that resets to zero is one you can
    # only ever lose, and a broken streak measurably reduces willingness to
    # continue even when the break was nobody's fault. The current run can go;
    # this does not, so a miss costs the count and never the achievement.
    best_streak = Column(Integer, default=0, server_default="0", nullable=False)
    # An implementation intention: "after I put the kettle on", "at the desk
    # before email". Naming when and where a habit happens is the strongest
    # single lever in the habit literature, and there was nowhere to put it.
    cue = Column(String, nullable=True)
    # The two-minute version, in the user's own words: "put the shoes on",
    # "one page". On a day the full thing is out of reach, doing this still
    # starts the cue and closes the reward, and the loop is what is being
    # built. Shrinking it beats breaking it.
    minimum_viable = Column(String, nullable=True)
    # How much of the allowance this run has spent. One blameless missed day
    # should not cost a run of twenty; a run you can only ever lose is one
    # people abandon after the first gap.
    grace_used_in_run = Column(Integer, default=0, server_default="0", nullable=False)
    # How many check-ins make the period count as kept. NULL means one, which
    # is what every habit meant before "three times a week" could be said.
    times_per_period = Column(Integer, nullable=True)
    # The last occasion whose target was actually MET. Needed once the target
    # can exceed one: the run then advances when the target is reached, not
    # on the last check-in, so last_completed can no longer stand in for it.
    # NULL is read as "derive it from last_completed".
    last_met_period = Column(Integer, nullable=True)
    # --- quantified goals (phase 24) ---------------------------------
    # NULL goal means a plain done/not-done habit, which is what every habit
    # was before this existed and what most should stay: bat-board's
    # `minimum_viable` is the better half of the same idea, and shrinking a
    # goal beats tracking fractions of it.
    #
    # THOUSANDTHS of a unit, not a float. 2.5 km in 0.5 steps is exactly
    # representable either way, but a month of floats summed for a total
    # reads 46.99999999999999, and a tracker whose own arithmetic visibly
    # drifts is one nobody believes. Same reasoning as the ledger's minor
    # units, for the same reason, on a column that is also summed.
    goal_milli = Column(Integer, nullable=True)
    step_milli = Column(Integer, nullable=True)     # what one tap adds
    unit = Column(String, nullable=True)            # "pages", "km", "glasses"
    # auto (a tap adds step) | manual (type it) | all (a tap logs the goal).
    # NULL reads as "auto". A presentation choice over identical storage.
    entry_mode = Column(String, nullable=True)
    # The thing this habit is working through, if any. One habit to one
    # material and no more: two habits feeding one book would each be told
    # the whole progress, and neither could say what it had contributed.
    material_id = Column(Integer, ForeignKey("bat_materials.id"),
                         nullable=True, unique=True, index=True)
    # The local day the link was made. Shown, never summed — the arithmetic
    # is per-amount attribution, not a date cursor.
    material_linked_on = Column(String, nullable=True)
    last_completed = Column(DateTime, nullable=True)
    focus_minutes = Column(Integer, default=0, nullable=False)
    target_date = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False)
    owner = relationship("BatAccount", back_populates="habits")
    material = relationship("BatMaterial", back_populates="habit")
    completion_logs = relationship("HabitCompletionLog", back_populates="habit", cascade="all, delete-orphan")
    skips = relationship("BatHabitSkip", back_populates="habit", cascade="all, delete-orphan")
    amounts = relationship("BatHabitAmount", back_populates="habit", cascade="all, delete-orphan")


class BatHabitSkip(Base):
    """A day the person decided not to do this, on purpose.

    Without it, resting and failing were the same event: the occasion
    counted against adherence and broke the run either way. A planned rest
    leaves the denominator instead of entering it as a miss, and the run
    steps over it.

    Keyed on the user's own local day, like the reminder log — "I am resting
    today" is a statement about their day, not about UTC.
    """

    __tablename__ = "bat_habit_skips"

    id = Column(Integer, primary_key=True, index=True)
    habit_id = Column(Integer, ForeignKey("bat_habits.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    local_date = Column(String, nullable=False)
    note = Column(String, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    habit = relationship("BatHabit", back_populates="skips")

    __table_args__ = (UniqueConstraint("habit_id", "local_date", name="uq_habit_skip_day"),)


class BatHabitAmount(Base):
    """How much of a quantified habit was done, and on which of THEIR days.

    Deliberately NOT a column on HabitCompletionLog. A completion row means
    one kept occasion everywhere in this codebase — adherence, the run, the
    calendar, the history all count them — and letting a half-done row sit
    in that table would credit a partial day everywhere that forgot to
    filter it out. Partial progress is first-class in the record and worth
    nothing in the score; keeping the two in separate tables is what makes
    that true by construction rather than by vigilance.

    Keyed on the user's own local day, like the rest log: "I read five pages
    today" is a statement about their day, not about UTC.
    """

    __tablename__ = "bat_habit_amounts"

    id = Column(Integer, primary_key=True, index=True)
    habit_id = Column(Integer, ForeignKey("bat_habits.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    local_date = Column(String, nullable=False, index=True)
    # Thousandths of the habit's unit. See BatHabit.goal_milli.
    amount_milli = Column(Integer, nullable=False)
    # What this amount went toward, decided when it was logged and never
    # again. A date cursor cannot tell "before the link" from "after it"
    # within a single day, so unlinking and relinking counted the same pages
    # twice. The row knowing its own destination makes that impossible, and
    # means unlinking loses nothing: the rows keep their attribution.
    material_id = Column(Integer, ForeignKey("bat_materials.id", ondelete="SET NULL"),
                         nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    habit = relationship("BatHabit", back_populates="amounts")


class HabitCompletionLog(Base):
    __tablename__ = "habit_completion_logs"

    id = Column(Integer, primary_key=True, index=True)
    completed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    habit_id = Column(Integer, ForeignKey("bat_habits.id", ondelete="CASCADE"), nullable=False)
    habit = relationship("BatHabit", back_populates="completion_logs")


class BatLog(Base):
    __tablename__ = "bat_log"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    event_type = Column(String, nullable=False)
    details = Column(String, nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False)
    owner = relationship("BatAccount", back_populates="logs")


class BatFocus(Base):
    __tablename__ = "bat_focus"

    id = Column(Integer, primary_key=True, index=True)
    start_time = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    end_time = Column(DateTime, nullable=True)
    duration_minutes = Column(Integer, nullable=True)
    # Set for a timed (Telegram) session: the cron tick auto-ends it this many
    # minutes after start and pings the user. NULL = untimed (web stopwatch).
    planned_minutes = Column(Integer, nullable=True)
    soundtrack_metadata = Column(String, nullable=True)
    # Timer visual mode when the session started (see FOCUS_MODES); NULL for
    # sessions recorded before this column existed.
    mode = Column(String, nullable=True)

    # Entered after the fact rather than measured by a running timer. Real
    # work, but not the same evidence — worth keeping visibly apart.
    logged_manually = Column(Boolean, default=False, server_default=sa_false(), nullable=False)

    mission_id = Column(Integer, ForeignKey("bat_missions.id", ondelete="SET NULL"), nullable=True)
    mission = relationship("BatMission")
    habit_id = Column(Integer, ForeignKey("bat_habits.id", ondelete="SET NULL"), nullable=True)
    habit = relationship("BatHabit")

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False)
    owner = relationship("BatAccount", back_populates="focus_sessions")


class CalendarEvent(Base):
    __tablename__ = "bat_calendar_events"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    description = Column(String, nullable=True)
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=True)
    color = Column(String, nullable=True)
    mission_id = Column(Integer, ForeignKey("bat_missions.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False)
    owner = relationship("BatAccount", back_populates="calendar_events")
    mission = relationship("BatMission", back_populates="calendar_events")


class BatNote(Base):
    __tablename__ = "bat_notes"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, default="", nullable=False)
    body = Column(String, nullable=True)
    category = Column(String, nullable=True)
    # Comma-separated string, matching BatMission.tags convention (see
    # main.py which splits m.tags on ","). Single free-text `category`
    # remains the primary grouping field from the original frontend.
    tags = Column(String, nullable=True)
    is_pinned = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="notes")


class BatCountdown(Base):
    __tablename__ = "bat_countdowns"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    target_date = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="countdowns")


class BatPersonalAccessToken(Base):
    __tablename__ = "bat_pats"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, default="Telegram — Alfred", nullable=False)
    # SHA-256 hex of the raw token. The raw value is shown once at creation
    # (or never, in the Telegram flow) and never stored in plaintext.
    token_hash = Column(String, nullable=False)
    telegram_chat_id = Column(String, unique=True, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    revoked = Column(Boolean, default=False, nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="personal_access_tokens")


class BatTelegramLinkCode(Base):
    """Short-lived linking codes. Table-backed (not in-memory) so codes work
    across gunicorn workers — the generate endpoint and the webhook may run
    on different processes."""

    __tablename__ = "bat_telegram_link_codes"

    id = Column(Integer, primary_key=True, index=True)
    # SHA-256 hex of the 6-digit code; the plain code is only ever returned
    # once to the browser that requested it.
    code_hash = Column(String, unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="telegram_link_codes")


class BatAlfredSession(Base):
    """A distinct conversation thread, shared across Telegram and web UI."""

    __tablename__ = "bat_alfred_sessions"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="alfred_sessions", foreign_keys=[owner_id])
    messages = relationship("BatAlfredMessage", back_populates="session", cascade="all, delete-orphan",
                            foreign_keys="[BatAlfredMessage.session_id]")


class BatAlfredMessage(Base):
    """Conversation memory: only human-readable turns are stored, never
    intermediate tool-call/tool-result exchanges."""

    __tablename__ = "bat_alfred_messages"

    id = Column(Integer, primary_key=True, index=True)
    role = Column(String, nullable=False)  # "user" | "assistant"
    content = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="alfred_messages")
    session_id = Column(Integer, ForeignKey("bat_alfred_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    session = relationship("BatAlfredSession", back_populates="messages")

    # What Telegram called this message, so a reply to it can be resolved back
    # to what it actually said. NULL for anything not sent over Telegram.
    telegram_message_id = Column(Integer, nullable=True, index=True)
    # NULL/"chat" for a turn the user started; otherwise what sent it on
    # Alfred's own initiative ("reminder", "briefing", "nudge", ...).
    origin = Column(String, nullable=True)
    # What the message was about ("reminder", 12). A reply inherits this as a
    # hard target rather than searching the board for one.
    about_kind = Column(String, nullable=True)
    about_id = Column(Integer, nullable=True)


class BatPendingAlfredAction(Base):
    """Deterministic confirmation gate for destructive actions.
    One pending action per user max (owner_id unique)."""

    __tablename__ = "bat_pending_alfred_actions"

    id = Column(Integer, primary_key=True, index=True)
    action_type = Column(String, nullable=False)
    action_args = Column(String, nullable=False)  # JSON-encoded dict
    confirmation_message = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime, nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    owner = relationship("BatAccount", back_populates="pending_alfred_actions")


class BatTelegramSeenUpdate(Base):
    """Dedupe for Telegram deliveries: update_id primary key, so the
    DB-level unique constraint (not app logic) makes this race-safe
    across gunicorn workers."""

    __tablename__ = "bat_telegram_seen_updates"

    update_id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class BatTelegramLinkAttempt(Base):
    """Failed link-code attempts per Telegram chat (brute-force guard).

    Table-backed so the limit holds across gunicorn workers."""

    __tablename__ = "bat_telegram_link_attempts"

    chat_id = Column(String, primary_key=True)
    failures = Column(Integer, default=0, nullable=False)
    window_started_at = Column(DateTime, nullable=False)


class BatAlfredUsage(Base):
    """Per-user daily message counter (quota guard). One row per (user, day)."""

    __tablename__ = "bat_alfred_usage"
    __table_args__ = (UniqueConstraint("owner_id", "day", name="uq_bat_alfred_usage_owner_day"),)

    id = Column(Integer, primary_key=True, index=True)
    day = Column(String, nullable=False)  # YYYY-MM-DD in the user's timezone
    count = Column(Integer, default=0, nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="alfred_usage")


class BatAIProviderConfig(Base):
    """Per-user LLM provider config (BYOK). One row per user, key encrypted."""

    __tablename__ = "bat_ai_provider_configs"

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String, nullable=False)  # gemini|anthropic|openai|deepseek|kimi
    model_name = Column(String, nullable=False)  # user-supplied, never hardcoded
    api_key_encrypted = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    owner = relationship("BatAccount", back_populates="ai_provider_config")


# --- Phase F: proactive briefings & reminders -------------------------------
# Alfred pushes these to the user over Telegram on a schedule. A protected
# cron endpoint (POST /api/internal/cron/tick) fires anything due in the
# user's own timezone; the *_log tables make firing exactly-once so repeated
# or overlapping ticks are harmless (insert-first, skip on conflict).

BRIEFING_KINDS = ("morning", "night")
REMINDER_RECURRENCES = ("once", "daily", "weekly", "monthly")


class BatBriefing(Base):
    """A user's morning or night briefing config. One row per (owner, kind)."""

    __tablename__ = "bat_briefings"
    __table_args__ = (UniqueConstraint("owner_id", "kind", name="uq_bat_briefings_owner_kind"),)

    id = Column(Integer, primary_key=True, index=True)
    kind = Column(String, nullable=False)  # "morning" | "night"
    enabled = Column(Boolean, default=True, nullable=False)
    send_time = Column(String, nullable=False)  # "HH:MM" in the owner's timezone

    # Content sections (all default on except news, which needs topics chosen).
    include_missions = Column(Boolean, default=True, nullable=False)
    include_habits = Column(Boolean, default=True, nullable=False)
    include_events = Column(Boolean, default=True, nullable=False)
    include_focus = Column(Boolean, default=True, nullable=False)
    include_news = Column(Boolean, default=False, nullable=False)
    news_topics = Column(String, nullable=True)  # comma-separated, e.g. "AI, cybersecurity"

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="briefings")


class BatBriefingLog(Base):
    """One row per briefing actually sent, keyed by local date for exactly-once."""

    __tablename__ = "bat_briefing_log"
    __table_args__ = (UniqueConstraint("owner_id", "kind", "local_date", name="uq_bat_briefing_log_owner_kind_date"),)

    id = Column(Integer, primary_key=True, index=True)
    kind = Column(String, nullable=False)
    local_date = Column(String, nullable=False)  # YYYY-MM-DD in the owner's timezone
    sent_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)


class BatReminder(Base):
    """A user-defined reminder Alfred pushes on a schedule (do the stretches, etc.)."""

    __tablename__ = "bat_reminders"

    id = Column(Integer, primary_key=True, index=True)
    message = Column(String, nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)

    recurrence = Column(String, nullable=False)  # once | daily | weekly | monthly | relative
    send_time = Column(String, nullable=False)   # "HH:MM" in the owner's timezone
    # `relative` only: how many days BEFORE the linked mission's due date to
    # warn, fired at `send_time` on that day. 0 is the morning of. The date is
    # never stored — it is read from the mission every tick, so a rescheduled
    # mission carries its warnings with it and there is nothing here to go
    # stale. NULL on every other recurrence, where it means nothing.
    offset_days = Column(Integer, nullable=True)
    weekdays = Column(String, nullable=True)     # weekly: CSV of 0-6 (Mon=0)
    day_of_month = Column(Integer, nullable=True)  # monthly: 1-31 (clamped to month end)
    run_date = Column(String, nullable=True)     # once: "YYYY-MM-DD" local
    # Optional last day, inclusive ("for one month", "until 1 Dec"). NULL means
    # it runs indefinitely. Past this date the reminder stops and disables itself.
    ends_on = Column(String, nullable=True)      # "YYYY-MM-DD" local

    # What this reminder is actually about, if anything. A reminder with
    # somewhere to point can offer to start the work; one about taking a
    # tablet cannot, and should not pretend otherwise. At most one is
    # meaningful at a time.
    mission_id = Column(Integer, ForeignKey("bat_missions.id", ondelete="SET NULL"), nullable=True)
    habit_id = Column(Integer, ForeignKey("bat_habits.id", ondelete="SET NULL"), nullable=True)

    # A run of occurrences that went out and were never answered. Reset by
    # any answer at all, including "not today": the point is whether the
    # reminder is reaching them, not whether they complied.
    consecutive_ignored = Column(Integer, default=0, server_default="0", nullable=False)
    # Set when that run suspends it. The scheduler stops; Alfred raises it
    # once, as a question rather than another reminder.
    suspended_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="reminders")


class BatReminderLog(Base):
    """One row per reminder occurrence actually sent, for exactly-once firing."""

    __tablename__ = "bat_reminder_log"
    __table_args__ = (UniqueConstraint("reminder_id", "local_date", name="uq_bat_reminder_log_reminder_date"),)

    id = Column(Integer, primary_key=True, index=True)
    local_date = Column(String, nullable=False)  # YYYY-MM-DD in the owner's timezone
    sent_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    # 'done' | 'skipped' | 'snoozed'. NULL means sent and never answered —
    # which is what every row meant before there was anywhere to say otherwise.
    outcome = Column(String, nullable=True)
    responded_at = Column(DateTime, nullable=True)

    reminder_id = Column(Integer, ForeignKey("bat_reminders.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)


class BatAlfredTurnLock(Base):
    """One row per user while a turn of theirs is being processed.

    Telegram updates are handled in parallel threads, so two messages sent
    seconds apart used to run as two concurrent turns: each loaded the
    conversation history without seeing the other, both replied, and both
    could arm the delete-confirmation gate — so the replies answered the wrong
    messages and a YES could confirm something the user never saw. The primary
    key is the owner, so claiming it is a single race-safe INSERT that works
    across workers and on both SQLite and PostgreSQL.

    `claimed_at` exists only so a crashed worker cannot wedge a user forever:
    a lock older than the TTL is treated as abandoned and may be taken.
    """

    __tablename__ = "bat_alfred_turn_lock"

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"),
                      primary_key=True)
    claimed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class BatNudgeLog(Base):
    """One row per proactive check-in sent. `nudge_key` encodes the specific
    occasion (e.g. "countdown:12:7d", "drift:2026-10-08"), so the UNIQUE
    constraint makes each occasion fire exactly once and doubles as the
    cooldown record."""

    __tablename__ = "bat_nudge_log"
    __table_args__ = (UniqueConstraint("owner_id", "nudge_key", name="uq_bat_nudge_log_owner_key"),)

    id = Column(Integer, primary_key=True, index=True)
    nudge_key = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    local_date = Column(String, nullable=False)   # YYYY-MM-DD in the owner's zone
    sent_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    # The words actually sent. Alfred is shown his own recent phrasing before
    # he speaks again, which is what stops the check-ins turning into a
    # fortnightly loop of the same three sentences.
    sent_text = Column(String, nullable=True)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)


class BatAlfredAction(Base):
    """Something Alfred changed, with enough kept to put it back.

    This is what lets him act without asking first: every row can be undone
    from the message that reported it. `before` and `after` hold only the
    fields that moved, because an undo must check the thing still looks the
    way he left it before it touches anything.
    """

    __tablename__ = "bat_alfred_actions"

    id = Column(Integer, primary_key=True, index=True)
    # Everything done in one go shares a batch, so "undo" takes back the
    # whole tidy-up rather than its last line.
    batch = Column(String, nullable=False, index=True)
    origin = Column(String, nullable=False)       # "auto" | "button" | "chat"
    verb = Column(String, nullable=False)         # "move", "done", "drop", ...
    target_kind = Column(String, nullable=False)  # "mission" | "habit"
    target_id = Column(Integer, nullable=False)
    label = Column(String, nullable=False)        # the title, as it was then
    before = Column(String, nullable=False)       # JSON
    after = Column(String, nullable=False)        # JSON
    # The buttons the tap replaced, so undoing it can put them back.
    keyboard_row = Column(String, nullable=True)
    local_date = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    undone_at = Column(DateTime, nullable=True)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)


class BatAlfredStanding(Base):
    """Work he does again and again without being asked again."""

    __tablename__ = "bat_alfred_standing"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    brief = Column(Text, nullable=False)
    weekdays = Column(String, nullable=True)      # "0,3" (Mon=0). NULL = every day
    send_time = Column(String, nullable=False)    # HH:MM, theirs
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)


class BatAlfredJob(Base):
    """One piece of work Alfred was given, from the asking to the result.

    A row rather than a task in memory, because a deploy or a crash halfway
    through must not lose something somebody is waiting for.
    """

    __tablename__ = "bat_alfred_jobs"
    __table_args__ = (UniqueConstraint("once_key", name="uq_bat_alfred_jobs_once_key"),)

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    brief = Column(Text, nullable=False)
    origin = Column(String, nullable=False)       # "asked" | "standing" | "night"
    # queued, running, then one of: done, question, declined, failed, stopped,
    # skipped (he looked for something to do overnight and nothing suited).
    status = Column(String, nullable=False, index=True)
    # Set for work the clock starts, so two ticks cannot start it twice.
    once_key = Column(String, nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    run_after = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)   # said in Telegram
    seen_at = Column(DateTime, nullable=True)        # opened, or put away
    mission_id = Column(Integer, ForeignKey("bat_missions.id", ondelete="SET NULL"), nullable=True)
    # The result. Before the work is done, the version being improved.
    note_id = Column(Integer, ForeignKey("bat_notes.id", ondelete="SET NULL"), nullable=True)
    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)


# ---------------------------------------------------------------------------
# Finance. Three tables and one invariant, in the shape Money Manager proved:
# every record MOVES MONEY BETWEEN ACCOUNTS. There is no fourth record type and
# no bare number with a label — which is what makes a credit-card payment a
# transfer rather than a second expense, and keeps balances derivable from the
# rows instead of stored and drifting.
# ---------------------------------------------------------------------------

class FinanceAccount(Base):
    """Somewhere money sits. Cash, a bank account, a card, a loan."""

    __tablename__ = "finance_accounts"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    # cash | bank | card | savings | investment | loan | insurance | other.
    # Cards and loans are the ones that carry a negative balance honestly,
    # which is the whole reason the group is stored rather than inferred.
    group = Column(String, nullable=False, default="cash")
    currency = Column(String, nullable=False)
    # BigInteger throughout, not Integer: a year of UZS at two minor digits is
    # already 1.5e9, and anything car-sized overflows a 32-bit column.
    opening_balance_minor = Column(BigInteger, nullable=False, default=0)
    # Cards only: the day of the month the statement settles. It is what turns
    # a running card balance into "payable now" versus "outstanding".
    settlement_day = Column(Integer, nullable=True)
    archived = Column(Boolean, default=False, server_default="0", nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="finance_accounts")


class FinanceGoal(Base):
    """Something they are saving for: the car, the wedding, the deposit.

    A goal is a target and a set of accounts that count toward it, and
    nothing else. It holds no balance of its own and moves no money — saving
    toward it is the ordinary act of having more in an account, so there is
    no second ledger to reconcile and no way for the two to disagree.

    The currency is the goal's own, and every account attached to it must
    share it. A target of 18 000 USD set against a som account is the one
    bug this feature can have that nobody would notice: the figures look
    plausible, the progress bar moves, and the answer is nonsense.
    """

    __tablename__ = "finance_goals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    # BigInteger for the same reason accounts use it: a car in som overflows
    # a 32-bit column before anyone has saved anything.
    target_minor = Column(BigInteger, nullable=False)
    currency = Column(String, nullable=False)
    # Optional on purpose. A goal without a date is a perfectly good goal and
    # the commonest kind; demanding one would make people invent deadlines,
    # which is the opposite of the clarity this is for.
    target_date = Column(Date, nullable=True)
    archived = Column(Boolean, default=False, server_default="0", nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="finance_goals")
    accounts = relationship("FinanceGoalAccount", back_populates="goal",
                            cascade="all, delete-orphan")


class FinanceGoalAccount(Base):
    """Which accounts count toward a goal.

    A table rather than a column, because one account can serve two goals and
    one goal can draw on two accounts — and because deleting an account must
    quietly stop it counting rather than leave a stale id in a list.
    """

    __tablename__ = "finance_goal_accounts"
    __table_args__ = (UniqueConstraint("goal_id", "account_id",
                                       name="uq_finance_goal_account"),)

    id = Column(Integer, primary_key=True, index=True)
    goal_id = Column(Integer, ForeignKey("finance_goals.id", ondelete="CASCADE"),
                     nullable=False, index=True)
    account_id = Column(Integer, ForeignKey("finance_accounts.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    goal = relationship("FinanceGoal", back_populates="accounts")


class FinanceCategory(Base):
    """What a movement was for. Two separate trees, income and expense."""

    __tablename__ = "finance_categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    kind = Column(String, nullable=False)          # income | expense
    icon = Column(String, nullable=True)           # an emoji, as the app does it
    # One level deep on purpose: Food > Lunch, not Food > Out > Lunch > Drinks.
    # A deeper tree is a filing problem disguised as a feature.
    parent_id = Column(Integer, ForeignKey("finance_categories.id", ondelete="CASCADE"),
                       nullable=True, index=True)
    archived = Column(Boolean, default=False, server_default="0", nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="finance_categories")
    children = relationship("FinanceCategory", cascade="all, delete-orphan")
    # For reading only; `children` is the side that writes.
    parent = relationship("FinanceCategory", remote_side=[id], viewonly=True)

    @property
    def shown_icon(self) -> str:
        """What to draw beside it. Never empty, unlike `icon`, which is theirs."""
        from services import category_icons
        return category_icons.shown(self)


class BatMaterial(Base):
    """Something finite you are working through: a book, a course, a set of CTFs.

    A habit says you did the thing today. This says how much of a particular
    thing is left — the two answer different questions, which is why the
    count does not live on the habit.

    **Progress is derived, never stored.** It is the opening figure, plus
    what a past habit left behind, plus every amount the linked habit has
    logged since the link. A stored total would be a second source of truth
    that drifts from the days it was built out of, and a reader who cannot
    be argued with by the record is one nobody believes.
    """

    __tablename__ = "bat_materials"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    # Free text, not an enum. Books, courses and labs were the first three;
    # a column that has to be migrated before someone can track a new kind
    # of thing is a column that decides what they are allowed to learn.
    kind = Column(String, nullable=False, default="book")
    author = Column(String, nullable=True)
    # What one of it is called: pages, videos, labs, challenges. Must match
    # the linked habit's unit, or the two are counting different things.
    unit = Column(String, nullable=False)
    # THOUSANDTHS, like the habit amounts this is summed from. NULL length is
    # a real answer — a course that keeps adding videos has no total, and
    # inventing one would put a percentage on a guess.
    total_milli = Column(Integer, nullable=True)
    # What was already done when it was added. "I'm on page 40 of 300."
    opening_milli = Column(Integer, nullable=False, default=0, server_default="0")
    # Settled from a habit at the moment it was DELETED, and nowhere else.
    # Deleting a habit takes its amount rows with it, so the attribution they
    # carried has to be banked first or a year of reading would vanish with
    # the habit. Unlinking needs no settlement: those rows stay.
    carried_milli = Column(Integer, nullable=False, default=0, server_default="0")
    archived = Column(Boolean, default=False, nullable=False, server_default="0")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"),
                      nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="materials")
    habit = relationship("BatHabit", back_populates="material", uselist=False)
    cover = relationship("Attachment", back_populates="material",
                         uselist=False, cascade="all, delete-orphan")


class Attachment(Base):
    """A file kept beside a record. Receipts, to begin with.

    The bytes are not here — `object_key` points at them in the object store,
    and `services/object_store.py` is the only thing that may interpret it.
    Keeping the file out of the database is what lets the store be swapped
    without a migration, and what stops a photo bloating every backup.

    Ownership is answered here, never by the key. A store that decided who
    may read what would be a second permission system, and two permission
    systems eventually disagree.
    """

    __tablename__ = "attachments"

    id = Column(Integer, primary_key=True, index=True)
    object_key = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    # What the person called it. Shown back to them, never used to build the
    # object key: a filename is user input, and user input in a path is how
    # one person's upload lands on another person's object.
    original_name = Column(String, nullable=True)
    caption = Column(String, nullable=True)

    transaction_id = Column(Integer, ForeignKey("finance_transactions.id", ondelete="CASCADE"),
                            nullable=True, index=True)
    # A material's cover. One per material, so uploading a new one replaces
    # the old rather than stacking pictures nobody asked to keep.
    material_id = Column(Integer, ForeignKey("bat_materials.id", ondelete="CASCADE"),
                         nullable=True, unique=True, index=True)
    material = relationship("BatMaterial", back_populates="cover")
    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"),
                      nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class FinanceTransaction(Base):
    """One movement of money. Income, expense or transfer — never anything else.

    The three types constrain the row differently, and `finance_service.
    resolve_posting` is the only place that knows how. Nothing writes one of
    these without going through it.
    """

    __tablename__ = "finance_transactions"

    id = Column(Integer, primary_key=True, index=True)
    kind = Column(String, nullable=False)          # income | expense | transfer
    # The local calendar day the money moved, in the owner's timezone. A date,
    # not a timestamp: "which day did I spend this" has no meaningful clock
    # time, and storing one would invite the naive-UTC bucketing bug again.
    occurred_on = Column(Date, nullable=False, index=True)

    amount_minor = Column(BigInteger, nullable=False)
    currency = Column(String, nullable=False)
    # The rate to the owner's main currency AT THE TIME, stored so that last
    # year's totals do not change every time the exchange rate moves. 1.0 when
    # the account is already in the main currency.
    rate_to_main = Column(Float, nullable=False, default=1.0)
    # Transfers only: what the move itself cost. A card withdrawal with a fee
    # is one movement plus a cost, not two transactions to reconcile by hand.
    fee_minor = Column(BigInteger, nullable=True)

    # expense: from_account only. income: to_account only. transfer: both.
    from_account_id = Column(Integer, ForeignKey("finance_accounts.id", ondelete="CASCADE"),
                             nullable=True, index=True)
    to_account_id = Column(Integer, ForeignKey("finance_accounts.id", ondelete="CASCADE"),
                           nullable=True, index=True)
    # NULL for a transfer: moving your own money between your own pockets is
    # not spending, and giving it a category would double-count it in reports.
    category_id = Column(Integer, ForeignKey("finance_categories.id", ondelete="SET NULL"),
                         nullable=True, index=True)

    note = Column(String, nullable=True)           # the short label: "Taxi", "Orbit"
    description = Column(Text, nullable=True)      # the longer one, rarely used
    # Money Manager's own Tag column, carried through the import. Not a second
    # category: a tag crosses the tree — "work" spans transport, food and tech
    # — which is exactly what one level of categories cannot express.
    tag = Column(String, nullable=True)
    # Content hash of the imported row, so re-importing a file cannot double a
    # ledger. NULL for anything typed in by hand. Unique per owner.
    import_key = Column(String, nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    owner_id = Column(Integer, ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False, index=True)
    owner = relationship("BatAccount", back_populates="finance_transactions")
