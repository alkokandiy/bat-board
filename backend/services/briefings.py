"""What Alfred says in the morning and at night.

Written by this code and never by a model. It used to be a template a model
then rephrased, and the rephrasing is what made it unreadable: two titles
merged into one, "four habits remain" with none of them named, and an offer
at the end that meant nothing. Facts arranged by code cannot be garbled, cost
nothing, and still arrive on a day the AI provider is down.

The test for every line is whether the reader can do something with it. A
line that only proves he was paying attention is left out, and what can be
acted on has a button under it.
"""

from __future__ import annotations

import re
import time as _time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional
from urllib.parse import quote

import httpx
import structlog

import models
from services import (activity, alfred_actions, alfred_buttons, alfred_jobs, autopilot,
                      countdown_service, habit_service)
from services.timezones import user_tz, local_today, local_date, day_bounds_utc

log = structlog.get_logger(__name__)


def _naive(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None)


def _address(user: models.BatAccount) -> str:
    return (getattr(user, "alfred_address", None) or "").strip() or user.username


# --- news ------------------------------------------------------------------
# Google News RSS aggregates reputable outlets, needs no API key, and returns
# "Headline - Publisher" titles with a link. Results are cached briefly so a
# tick that briefs several users on the same topic hits Google once.

NEWS_TTL_SECONDS = 600
MAX_NEWS_TOPICS = 4
NEWS_PER_TOPIC = 5
# In all, not per topic. Six headlines were skipped as a block; three get read.
MAX_HEADLINES = 3
_news_cache: Dict[str, tuple] = {}  # topic -> (fetched_at, [Headline])


@dataclass(frozen=True)
class Headline:
    title: str
    publisher: str
    link: str = ""


def parse_news_topics(raw: Optional[str]) -> List[str]:
    topics = [t.strip() for t in (raw or "").split(",")]
    return [t for t in topics if t][:MAX_NEWS_TOPICS]


def _rss_url(topic: str) -> str:
    # when:1d keeps it to the last day — we want "today's news", not an archive.
    q = quote(f"{topic} when:1d")
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


# Google News mixes articles with video clips, podcasts and live blogs. The
# format prefix is the only reliable marker, and a "Video:" headline in a text
# briefing is noise — there is nothing to read.
_FORMAT_PREFIXES = (
    "video:", "watch:", "watch live:", "live:", "live updates:", "podcast:",
    "listen:", "photos:", "in pictures:", "gallery:", "slideshow:",
    "opinion video:", "wtach:",
)
# Press-release and awards filler that reads as news but tells you nothing.
_FILLER_MARKERS = (
    "earns national recognition", "recognized with industry awards",
    "named to the", "announces the appointment", "wins award",
    "named a leader in", "ranked among", "celebrates",
)


def _is_worth_reporting(title: str) -> bool:
    """Drop clips, galleries and corporate self-congratulation."""
    low = title.strip().lower()
    if any(low.startswith(p) for p in _FORMAT_PREFIXES):
        return False
    # The publisher half is after the last " - "; judge only the headline.
    head = low.rpartition(" - ")[0] or low
    return not any(m in head for m in _FILLER_MARKERS)


def _parse_rss(xml_text: str, limit: int) -> List[Headline]:
    import xml.etree.ElementTree as ET

    found: List[Headline] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return found
    for item in root.iter("item"):
        raw = " ".join((item.findtext("title") or "").split())
        if raw and _is_worth_reporting(raw):
            title, sep, publisher = raw.rpartition(" - ")
            link = (item.findtext("link") or "").strip()
            found.append(Headline(title if sep else raw, publisher if sep else "",
                                  link if link.startswith("https://") else ""))
        if len(found) >= limit:
            break
    return found


def _words(title: str) -> set:
    return {w for w in re.findall(r"[^\W_]+", title.lower()) if len(w) > 3}


def _same_story(a: str, b: str) -> bool:
    """Two outlets, one event. Shared long words, measured on the shorter title."""
    x, y = _words(a), _words(b)
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.5


def pick_headlines(news: Dict[str, List[Headline]]) -> List[Headline]:
    """One per topic in turn, never the same story twice, three in all."""
    picked: List[Headline] = []
    for depth in range(NEWS_PER_TOPIC):
        for stories in news.values():
            if len(picked) >= MAX_HEADLINES:
                return picked
            if depth < len(stories) and not any(
                    _same_story(stories[depth].title, p.title) for p in picked):
                picked.append(stories[depth])
    return picked


async def fetch_news(topics: List[str]) -> Dict[str, List[Headline]]:
    """Map each topic to a few recent headlines. Never raises; a failed topic
    simply yields no headlines, so news degrades to 'nothing to report'."""
    out: Dict[str, List[Headline]] = {}
    now = _time.time()
    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        for topic in topics:
            cached = _news_cache.get(topic)
            if cached and now - cached[0] < NEWS_TTL_SECONDS:
                out[topic] = cached[1]
                continue
            try:
                resp = await client.get(_rss_url(topic))
                resp.raise_for_status()
                titles = _parse_rss(resp.text, NEWS_PER_TOPIC)
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("briefing_news_fetch_failed", topic=topic, error=str(exc))
                titles = []
            _news_cache[topic] = (now, titles)
            out[topic] = titles
    return out


# --- the facts -------------------------------------------------------------

# A countdown is worth a line on these days and noise on the ones between.
COUNTDOWN_MARKS = (0, 1, 3, 7, 14, 30)
# Past this, a list is a wall; the rest is a count.
MAX_LISTED = 5


@dataclass
class Brief:
    text: str
    keyboard: Optional[dict] = None
    # Overnight work told here, so it is not also sent on its own.
    jobs: List[int] = field(default_factory=list)


def _pending(db, user: models.BatAccount):
    # `is_dismissed` matters: something dropped is not late, and naming it
    # every morning is how he taught people to stop reading.
    return db.query(models.BatMission).filter(
        models.BatMission.owner_id == user.id,
        models.BatMission.status == "pending",
        models.BatMission.is_dismissed.is_(False),
        models.BatMission.due_date.isnot(None))


def gather_briefing_data(db, user: models.BatAccount) -> dict:
    """The day as it stands. Pure reads, in the person's own timezone."""
    tz = user_tz(user)
    today = local_today(user)
    start, end = day_bounds_utc(today, tz)

    # Due dates are calendar dates held at UTC midnight, so they are compared
    # with one, never with the local day's own bounds.
    due_from = datetime(today.year, today.month, today.day)
    rows = (_pending(db, user)
            .filter(models.BatMission.due_date < due_from + timedelta(days=1)).all())
    rows.sort(key=lambda m: (m.due_date, autopilot.rank(m), m.id))

    done = (db.query(models.BatMission)
            .filter(models.BatMission.owner_id == user.id,
                    models.BatMission.status == "completed",
                    models.BatMission.completed_at >= _naive(start),
                    models.BatMission.completed_at < _naive(end))
            .order_by(models.BatMission.completed_at).all())
    habits = db.query(models.BatHabit).filter(models.BatHabit.owner_id == user.id).all()
    events = (db.query(models.CalendarEvent)
              .filter(models.CalendarEvent.owner_id == user.id,
                      models.CalendarEvent.start_time >= _naive(start),
                      models.CalendarEvent.start_time < _naive(end + timedelta(days=1)))
              .order_by(models.CalendarEvent.start_time).all())
    countdowns = (db.query(models.BatCountdown)
                  .filter(models.BatCountdown.owner_id == user.id,
                          models.BatCountdown.target_date >= _naive(start))
                  .order_by(models.BatCountdown.target_date).all())
    focus = (db.query(models.BatFocus.duration_minutes)
             .filter(models.BatFocus.owner_id == user.id,
                     models.BatFocus.start_time >= _naive(start),
                     models.BatFocus.start_time < _naive(end)).all())
    return {
        "today": today, "tz": tz,
        "late": [m for m in rows if m.due_date.date() < today],
        "due": [m for m in rows if m.due_date.date() == today],
        "done": done,
        "habits_left": habit_service.still_to_keep(db, user, habits),
        "events_today": [e for e in events if local_date(e.start_time, tz) == today],
        "events_tomorrow": [e for e in events if local_date(e.start_time, tz) > today],
        "countdowns": [c for c in countdowns
                       if countdown_service.days_remaining_for(c.target_date)
                       in COUNTDOWN_MARKS],
        "focus": sum(int(m or 0) for (m,) in focus),
    }


# --- the words -------------------------------------------------------------

def _late_by(mission, today: date) -> str:
    days = (today - mission.due_date.date()).days
    return "1 day late" if days == 1 else f"{days} days late"


def _event_line(ev, tz) -> str:
    at = ev.start_time
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    return f"{at.astimezone(tz).strftime('%H:%M')} {ev.title}"


def _countdown_line(c) -> str:
    days = countdown_service.days_remaining_for(c.target_date)
    return (f"{c.title} is today." if days == 0
            else f"{c.title} is tomorrow." if days == 1
            else f"{c.title} is in {days} days.")


def _numbered(missions, today: date) -> List[str]:
    lines = []
    for i, m in enumerate(missions[:MAX_LISTED], 1):
        late = m.due_date.date() < today
        lines.append(f"{i}. {m.title}" + (f" ({_late_by(m, today)})" if late else ""))
    if len(missions) > MAX_LISTED:
        lines.append(f"And {len(missions) - MAX_LISTED} more on the board.")
    return lines


def _first(missions, today: date) -> str:
    """Which one to begin with, and why. Silent when nothing sets one apart."""
    if len(missions) < 2:
        return ""
    best = min(missions, key=lambda m: (autopilot.rank(m), m.due_date, m.id))
    if best not in missions[:MAX_LISTED]:
        return ""
    if (best.priority or "medium") in ("critical", "high"):
        return f"Start with {missions.index(best) + 1}, you marked it {best.priority}."
    if best.due_date.date() < today:
        return f"Start with {missions.index(best) + 1}, it has waited longest."
    return ""


def _stuck(db, user, late) -> list:
    """Things he has moved as often as he is allowed to. Now it is a question."""
    moved = autopilot.auto_moves(db, user)
    return [m for m in late if moved.get(m.id, 0) >= autopilot.MAX_AUTO_MOVES]


def _overnight(db, user: models.BatAccount) -> list:
    """What he finished in the night and has not told them about yet."""
    return [j for j in alfred_jobs.finished(db, user, unseen=True)
            if j.origin == "night" and j.status == "done" and j.delivered_at is None]


def day_brief(db, user: models.BatAccount, briefing=None, *,
              opening: str = "") -> Brief:
    """Late, due, habits, events: what is asking for the person today.

    Shared by the morning brief and /today, so the two cannot disagree.
    """
    data = gather_briefing_data(db, user)
    today, tz = data["today"], data["tz"]

    def wants(section: str) -> bool:
        return briefing is None or bool(getattr(briefing, f"include_{section}"))

    parts, rows = [opening] if opening else [], []
    missions = data["late"] + data["due"] if wants("missions") else []

    if wants("missions"):
        acts = alfred_actions.recent(db, user, origin="auto", on=today)
        acts = [a for a in reversed(acts) if a.undone_at is None]
        if acts:
            said = [alfred_actions.describe(a, today) for a in acts]
            parts.append("\n".join(f"{line}." for line in said))
            # One undo per batch, or two buttons would do the same thing.
            seen = set()
            rows += [[alfred_buttons.undo(a.id, "Undo my changes")] for a in acts
                     if not (a.batch in seen or seen.add(a.batch))]

    made = _overnight(db, user)
    for job in made:
        parts.append(f"While you slept I did this one: {job.title}. {job.summary or ''}".strip())
        rows.append([alfred_buttons.button("Read it", f"job:read:{job.id}")])

    if missions:
        lines = _numbered(missions, today)
        first = _first(missions, today)
        parts.append("\n".join(lines) + (f"\n{first}" if first else ""))
        stuck = _stuck(db, user, data["late"])
        for i, m in enumerate(missions[:alfred_buttons.MAX_MISSIONS], 1):
            rows.append(alfred_buttons.mission_row(i, m))
        if stuck:
            m = stuck[0]
            parts.append(f"I have moved {m.title} twice already. Do it, drop it, or give it to me?")
            rows.append([alfred_buttons.button("Drop it", f"act:drop:{m.id}"),
                         alfred_buttons.hand_over(m)])
        elif not autopilot.acts_alone(user) and len(data["late"]) > 1 \
                and autopilot.plan_moves(db, user, today):
            rows.append([alfred_buttons.button("Sort the small late ones for me",
                                               alfred_buttons.SORT)])
    elif wants("missions"):
        pick = autopilot.pick_for_today(db, user, today)
        if pick is not None:
            parts.append(f"Nothing is due. If you want one: {pick.title}.")
            rows.append([alfred_buttons.button("Put it on today", f"act:today:{pick.id}")])
        else:
            parts.append("Nothing is due today.")

    if wants("habits") and data["habits_left"]:
        names = [h.name for h in data["habits_left"]]
        parts.append("Habits: " + ", ".join(names) + ".")
        rows += alfred_buttons.habit_rows(data["habits_left"])
    if wants("events"):
        soon = [_event_line(e, tz) for e in data["events_today"]]
        soon += [_countdown_line(c) for c in data["countdowns"]]
        if soon:
            parts.append("\n".join(soon))
    return Brief("\n\n".join(parts), alfred_buttons.keyboard(rows), [j.id for j in made])


def night_brief(db, user: models.BatAccount, briefing) -> Brief:
    data = gather_briefing_data(db, user)
    today, tz = data["today"], data["tz"]
    parts, rows = [f"Evening, {_address(user)}."], []

    did = []
    if briefing.include_missions and data["done"]:
        did.append(f"{len(data['done'])} done")
    if briefing.include_focus and data["focus"]:
        did.append(f"{data['focus']} minutes of focus")
    if did:
        parts.append("Today: " + ", ".join(did) + ".")
    elif briefing.include_focus and activity.looks_like_an_untracked_day(
            activity.observed_day(db, user, today)):
        parts.append("You were busy today but nothing is logged. "
                     "Tell me what you did and I will add it.")

    still = data["late"] + data["due"] if briefing.include_missions else []
    if still:
        parts.append("Still open:\n" + "\n".join(_numbered(still, today)))
        rows += [alfred_buttons.mission_row(i, m)
                 for i, m in enumerate(still[:alfred_buttons.MAX_MISSIONS], 1)]
    if briefing.include_habits and data["habits_left"]:
        parts.append("Habits left: "
                     + ", ".join(h.name for h in data["habits_left"]) + ".")
        rows += alfred_buttons.habit_rows(data["habits_left"])
    if briefing.include_events and data["events_tomorrow"]:
        parts.append("Tomorrow:\n" + "\n".join(
            _event_line(e, tz) for e in data["events_tomorrow"]))
    if len(parts) == 1:
        parts.append("Nothing left open.")
    return Brief("\n\n".join(parts), alfred_buttons.keyboard(rows))


def render_news(news: Optional[Dict[str, List[Headline]]]) -> str:
    """The headlines as published, each a link. Never reworded: a shortened
    headline becomes a claim no outlet made."""
    lines = []
    for h in pick_headlines(news or {}):
        # Brackets would end the link early.
        title = h.title.replace("[", "(").replace("]", ")")
        named = f"[{title}]({h.link})" if h.link else title
        lines.append(f"{named} ({h.publisher})" if h.publisher else named)
    return "News:\n" + "\n".join(lines) if lines else ""


async def build_briefing(db, user: models.BatAccount,
                         briefing: models.BatBriefing) -> Brief:
    if briefing.kind == "night":
        brief = night_brief(db, user, briefing)
    else:
        today = local_today(user)
        if briefing.include_missions:
            autopilot.run(db, user, today)
        brief = day_brief(db, user, briefing, opening=(
            f"Morning, {_address(user)}. {today.strftime('%A, %-d %B')}."))
    topics = parse_news_topics(briefing.news_topics) if briefing.include_news else []
    if topics:
        block = render_news(await fetch_news(topics))
        if block:
            brief.text += f"\n\n{block}"
    return brief


# --- reminders -------------------------------------------------------------

def render_reminder(user: models.BatAccount, reminder: models.BatReminder) -> str:
    """Their own words, first thing on the lock screen."""
    return f"⏰ {reminder.message}"
