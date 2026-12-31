# bat-board — the plan

**One document, one numbering.** Every phase this project has had lives
here, 0 to 38, with its status. The reasoning behind phases 0–7 is in
`BEHAVIOUR_PLAN.md`; the reasoning behind 8–25 is below.

Absorbed `ROADMAP.md` on 2026-11-15. That file carried a *second* phase
numbering for the Alfred work (its own "Phase 2–5"), which meant "Phase 4"
could mean image understanding or drag-to-reschedule depending on which
document you had open. Its content is at the end of this file under
*Before phase 0*.

## Status

| Phase | What | Status |
|---|---|---|
| — | Telegram, Alfred tool-calling, multi-provider, BYOK, memory, voice, images, briefings, reminders | done — see *Before phase 0* |
| 0 | Make a miss visible | done |
| 1 | Stop firing into the void | done |
| 2 | Capture time without remembering to | done |
| 3 | Downscale instead of breaking | done |
| 4 | Anchor habits to real time | done |
| 5 | Alfred reads the record | done |
| 6 | Alfred knows what he said | done |
| 7 | "X times per week", and rest as a state | done |
| 8 | Lists | done (2026-11-13) |
| 9 | Sections inside a list | done (2026-11-14) |
| 10–13 | Tags, saved filters, smart lists, calendar subscription | **dropped by the owner, 2026-11-15** |
| 13b | The seven calendar views | done (2026-11-13) |
| 14 | Drag to reschedule | done (2026-11-15) |
| 15 | Multiple reminders per mission | done (2026-11-16) |
| 16–18 | Completion rate headline, focus presets, habit archiving | **dropped by the owner, 2026-11-15** |
| 19 | Per-mission activity | **dropped by the owner, 2026-11-20** |
| 20 | Attachments, starting with receipts | done (2026-12-05) |
| 21 | Themes — John Wick and Winter Soldier | **dropped by the owner, 2026-12-17** |
| 22 | Overtime — the clock does not stop at zero | done (2026-11-13) |
| 23 | The focus timeline strip | done (2026-11-20) |
| 24 | Quantified habit goals | done (2026-12-19) |
| 25 | A habit detail panel | done (2026-11-20) |
| 26 | The ledger | done (2026-11-20) |
| 27 | Alfred can log it, and what he is allowed to say | done (2026-12-06) |
| 28 | Bringing the history in, and getting it out | done (2026-11-29) |
| 29 | Budgets, and the month that starts on payday | **parked by the owner, 2026-12-16** |
| 30 | The predictable half, posted for you | **parked by the owner, 2026-12-16** |
| 31 | Where the money went | done (2026-12-03) |
| 32 | What the next months look like | **parked by the owner, 2026-12-17** |
| 33 | Things you are saving for | done (2026-12-22) |
| 34 | Accounts you can name, and what a card is billing | done (2026-12-17) |
| 35 | Before you commit to it | **parked by the owner, 2026-12-17** |
| 36 | Alfred's financial register | done (2026-12-20) |
| 37 | Alfred reads a receipt | done (2026-12-16) |
| 38 | What Alfred cannot operate yet | done (2026-11-28) |
| 39 | The app has a face | ✅ done 2026-12-16 |
| 40a | Categories you can shape | done (2026-12-04) |
| 40 | Everything recorded can be corrected | ✅ done 2026-12-12 |
| 41 | It feels like an app on the phone | done (2026-12-16) |
| 42 | A day you did and forgot to tap | ✅ done 2026-12-06 |
| 43 | A better model behind Alfred | open — waiting on paid API billing |
| 44 | The library — finite things, moved by a habit | done (2026-12-22) |
| 45 | The brief — home answers "what now", and you can act on it | done (2026-12-25) |
| 46 | One line runs everything — find, go, add, ask | done (2026-12-25) |
| 47 | Places have addresses — reload and back work | done (2026-12-25) |
| 48 | Quiet rows — a mission is a line, not a slab | done (2026-12-25) |
| 49 | Nothing on screen that is not true | done (2026-12-25) |
| 50 | One failed request is not a dead app | done (2026-12-25) |
| 51 | Quiet habits, and focus modes with names | done (2026-12-25) |
| 52 | The signal — push to the phone, rationed | open |
| 53 | The debrief — closing the day, and the week | done (2026-12-25) |
| 54 | It works in the lift — offline reading and queued capture | open |
| 55 | The first ten minutes — a new board that teaches itself | done (2026-12-25) |
| 56 | Money from the line — "3000+5000 lunch cash" | open |
| 57 | Money you can read at a glance — a picture on everything | done (2026-12-25) |
| 58 | Alfred worth reading — short, true, and able to act | done (2026-12-31) |
| 59 | Alfred does the work — in the background, on a schedule, overnight | done (2026-12-31) |

**45 done, 3 open, 4 parked, 9 dropped.** 45 onward is the
master plan of 2026-12-25, at the end of the numbered phases.

---

## The queue

**One thing at a time, in this order.** Agreed with the owner 2026-11-28.
Every open item is below as a single buildable step, so "what is next" is
never a judgement call made twice. Sixteen open phases, eighteen remaining steps — phase
38 splits into six, and steps 8 (phase 28) and 9 (phase 31) are done.

The order follows three rules, and deviates from none of them for taste:
a gap that makes the app *wrong* outranks a gap that makes it *smaller*;
nothing is built on a surface whose data is not yet true; and the dependency
chains below are hard, not preferences.

| # | Step | Why here |
|---|---|---|
| 1 | **38a** — every field he can write, he can read | Alfred writes `notes`, `location` and `subtasks` and cannot read any of them back. Not a missing feature, a wrong answer: he will deny knowing a checklist he wrote himself |
| 2 | **38f** — the work-track drift | One dead mapping and one stale sentence, in the same two files 38a opens. Cheap now, archaeology later |
| 3 | **38b** — the record behind a habit | Rule 4's own subject. He reasons about adherence from a streak number while the record sits behind an endpoint he cannot call |
| 4 | **38c** — the day and the year | Four reads over services that already exist. "What did I actually do yesterday" is the question the app is for |
| 5 | **38e** — what he is working with | He sets up briefings that only arrive over Telegram and cannot tell whether Telegram is linked. One read ends a class of confident wrong answers |
| 6 | **38d** — sections he can see, lists he can tidy | The last of the Alfred reads, and the only one with a write worth gating |
| 7 | **27** — Alfred can log it | Takes the queue-jump the finance order already permits. It is the phase that decides whether the ledger gets *used*, and 37 cannot start without it |
| ~~8~~ | ~~**28** — bringing the history in~~ **done 2026-11-29** | Built out of queue order because the owner sent the export. 403 rows, every month verified against Money Manager's own figures |
| ~~9~~ | ~~**31** — where the money went~~ **done 2026-12-03** | First surface worth building, because 28 just made it honest |
| 10 | **40** — everything recorded can be corrected | A ledger you cannot correct is a ledger you stop trusting, and 416 imported rows have no edit path at all. Straight after 31, because seeing a wrong figure in the pie is how you find out you need this |
| 10b | **39 + 41** — the app has a face, and feels like one on the phone | He uses it on an iPhone every day, and it is currently a desktop site that fits. They share the manifest, so they are one piece of work |
| 10c | ~~39 alone~~ | Half an hour, and it is on his screen every day. Does not wait for anything |
| ~~11~~ | ~~**20** — attachments~~ **done 2026-12-05** | The backups answer came back against the volume, so it went to Cloudflare R2 |
| 11 | **37** — Alfred reads a receipt | Needs 20 for somewhere to keep the image and 27 for the tools to write the row. Riskiest thing in the project; it proposes and never posts |
| 12 | **29** — budgets, and the month that starts on payday | Spend against a budget needs spend worth measuring, which is 28 and 31 |
| 13 | **30** — the predictable half, posted for you | Removes the other half of the logging friction 27 started on |
| 14 | **32** — what the next months look like | Gates 33 and 35; both are arithmetic on this projection |
| 15 | **33** — things you are saving for | The car and the wedding, once there is a surplus figure to divide |
| 16 | **34** — cards, loans, and what you actually owe | Makes net worth a real number rather than a cheerful one |
| 17 | **35** — before you commit to it | What-if over a projection that must already exist |
| 18 | **36** — Alfred's financial register | Last by design: the folklore block has to reason about everything above it |
| 19 | **24** — quantified habit goals | An addition to `minimum_viable`, not a fix to it. Waits because nothing waits on it |
| 20 | **21** — themes | Pure surface, the largest single piece of work here, and the only one that changes nothing a user can act on. Last for exactly that reason |

**The one thing in this queue that is not mine to start.** Step 10 needs a
decision before a line of it is written: Railway backs up Postgres, and a file
volume is a separate story that must be confirmed *before* it holds the only
copy of anything. A receipt the owner cannot get back is worse than no
attachment feature. If the answer is slow in coming, 29 and 30 move up and 20
and 37 wait — the chain tolerates that; nothing else does.

**What this order does not do.** It does not reorder the finance track to put
the enjoyable phases first. 31 and 37 are the two that would demo well, and
both sit behind the import and the volume decision that make them true. It
also does not promise all twenty. Ten of the fifteen open phases were written
in one week; the owner has dropped nine phases after reading them back, which
is the system working. Any step here may be dropped the same way, and dropping
one costs nothing to the steps around it except where a dependency is named.

---

What to build after the behaviour work, in the order worth building it.

Written 2026-11-13, from the owner's TickTick screenshots plus
`reports/TickTick mechanics for bat-board.md` (the habits, focus, reminder
and gamification research done 2026-11-04). The screenshots show the half
that report did not cover: **structure and surface** — the sidebar, lists,
filters, settings, integrations.

---

## The honest starting point

Most of what the screenshots show, bat-board already has — and TickTick
charges for several of them.

| TickTick module | bat-board |
|---|---|
| Habit Tracker | yes, with schedules, rest days, micro-versions, adherence |
| Pomodoro | yes — Focus, with its own median rather than a stock 25 |
| Eisenhower Matrix | yes |
| Calendar | yes, now with a day view |
| Countdown | yes |
| AI | **Alfred** — and a conversational agent over Telegram is a different
  class of thing from a text-completion box |

What bat-board has that TickTick does not: a work track that earns no
points and switches off whole, an assistant that notices a reminder being
ignored, a habit reward that is not a streak, and a rest day.

So this is not a catch-up list. There is exactly **one structural hole**,
and it is wide.

---

## The hole: there is no way to group a mission

A mission has a title, a date, a priority, a free-text `tags` string — and
nothing else. No list, no project, no section. The board is **one flat pile
of 44**, and no amount of sorting or filtering fixes that, because sorting
reorders a pile and filtering hides part of it.

TickTick's entire left rail is the answer to this: **Lists → Sections →
Tags → Filters → Smart Lists.** Five mechanisms, and bat-board had a weak
version of one.

Two of the five were built — lists and sections — and that closed the
hole: the board is no longer one flat pile. The owner dropped the other
three on 2026-11-15, which is a reasonable place to stop. Grouping is what
a pile needed; a second and third way to slice the same missions is what
an app builds when it has run out of problems.

Everything in Part 1 below is that hole. It is also what the owner has been
reporting for days without naming it — "31 with no date", "this look is
none of it and it sucks", 44 rows of equal weight.

---

## Part 1 — Structure (the spine)

### Phase 8 · Lists — **done** (2026-11-13)
A mission belongs to a list: Khorasan, Cybersecurity, Health, Admin. The
sidebar shows them with counts; the missions screen filters to one.

Migration adds `bat_lists` (name, colour, icon, position, archived) and a
nullable `list_id` on `bat_missions`. Nullable because every existing
mission has no list and must keep working — they appear in an **Inbox**
that is "no list yet", not a list of its own.

Alfred gets `list` on create and update, and learns to ask which list a new
mission belongs to when it is obvious he should.

*Why first: nothing else in this document means much while the board is one
pile. A filter over a flat list is still a flat list.*

### Phase 9 · Sections inside a list — **done** (2026-11-14)
The `Getting Started / Feature Modules / Explore More` grouping in the
screenshot. Named by the user, not fixed — TickTick's habit sections are
hard-coded Morning/Afternoon/Evening and that is the wrong call.

`bat_sections` (list_id, name, position) and a nullable `section_id`.

### Phases 10–13 · Dropped by the owner (2026-11-15)

Tags promoted out of the comma-separated string, saved filters,
configurable smart lists, and subscribing to a real calendar. All four
were planned, none are wanted.

Recorded rather than deleted so they are not proposed again as if they
were an oversight. They were considered and declined; the board already
groups by list and section, which was the part that mattered.

---

## Part 2 — The calendar is half a product

### Phase 13b · The seven calendar views *(done, 2026-11-13)*

From the owner's second and third batches of screenshots. The useful
finding was that TickTick's seven views are **three shapes**, not seven
features:

| shape | views |
|---|---|
| hours × N days | Day, Multi-Day (3), Week |
| day cells | 2 weeks, 3 weeks, Month |
| a list of what exists | Agenda |
| twelve mini grids | Year |

So bat-board has one `TimelineView` taking a list of days, one grid whose
day list changes, `AgendaView`, and `YearView`. Writing seven components
would have been seven places for the same off-by-one.

Decisions worth keeping:

- **Navigation moves by the unit the view is made of** — a month in the
  grid, a fortnight in 2 weeks, a day in Day, a year in Year. Stepping a
  month while looking at three days is a different screen, not the next.
- **One anchor date** drives every view. Month owning `year`/`month` while
  the others each kept a date would be two sources of truth for "where am
  I looking".
- **The heading names what is on screen** — `9–15 Nov`, `Next 30 days`,
  `2026` — never always a month.
- **The year heatmap takes two numbers, not one.** `minutes` is effort and
  `done` is output (missions completed plus habits kept). A day of three
  hours with nothing finished is a real day and so is the reverse; one
  blended number hides both, and the tooltip reports them apart.
- **Four bands, not a gradient.** A continuous scale invites comparing two
  days that differ by four minutes.
- Agenda **leaves empty days out**. An agenda of empty days is the thing
  it exists not to be.

`GET /api/stats/year?year=` returns the heatmap sparsely — only days with
something in them — and is fetched only while the year is on screen.

### Phase 14 · Drag to reschedule — **done** (2026-11-15)
In the month grid and the day view. The day view already has the hour rows;
rescheduling a mission is currently a date picker, which is correct but
slow for the one operation a calendar exists to make fast.

Two rules live on the server, so a drag and Alfred cannot disagree about
what a move means. **An event keeps its length** — the end moves by the
same delta, because a drag means "later", not "shorter", and setting the
start alone would silently shorten a meeting or be refused for ending
before it begins. **A mission keeps its time of day** and only its date
text is replaced, with no timezone conversion: converting on the way in
and slicing on the way out is how a mission dropped on Friday lands on
Thursday.

The date picker and the edit dialog stay. Drag works with neither a
keyboard nor a touchscreen, so it can never be the only way to move
something.

---

## Part 3 — Things that are due

Carried from the TickTick report, still unbuilt, ordered by value:

### Phase 15 · Multiple reminders per mission — **done** (2026-11-16)
"1 day ahead, and again on the day."

The premise as written here was wrong, and worth correcting rather than
deleting: a reminder could already point at a mission — `mission_id` has
been on `bat_reminders` for ages. What it could not do was take its *date*
from that mission. It fired at a clock time the user typed, so the link was
decorative, and Phase 14 turned that into a defect you could cause with a
flick of the wrist: drag a mission to next week and its warning still went
off on the old day, about work that was no longer due.

So reminders gain the recurrence `relative`: `offset_days` of notice, at
the reminder's own `send_time`, with the date read off the mission on every
tick. Nothing about the date is stored, so there is nothing to go stale —
reschedule the mission and every warning on it moves, with no second write
to get wrong. "A day ahead and again on the day" is two rows, offset 1 and
offset 0, which is what `mission_id` always allowed and nothing used.

Days rather than minutes on purpose. Counting back from the due *moment*
sounds more precise and is worse where it matters: a mission due Friday
23:59 with a day's notice would ring on Thursday at 23:59. The cost is
that "30 minutes before this meeting" is not expressible — timed warnings
belong to calendar events, not missions.

Two things it deliberately does not do. A warning is never sent about a
mission that is completed, dismissed, or has no due date, because a
notification about finished work is how someone learns to ignore the rest
of them. And a *fixed-time* reminder pointing at a mission still does not
move: "08:00 daily" means 08:00, whatever the mission does.

Reminders have no web API — they are created through Alfred over Telegram
and nothing in `frontend/` mentions them. This phase therefore lands in
`services/scheduler.py`, `services/briefing_service.py` and Alfred's
tools, with no UI. A reminders panel in the web app would be a separate
piece of work, and a larger one than this was.

### Phases 16–18 · Dropped by the owner (2026-11-15)

Completion rate as the headline number, named focus presets, and habit
archiving with streaks derived from the log.

Recorded rather than deleted so they are not proposed again as if they
were an oversight.

One of the three is worth a note for whoever reads this next. Phase 18
carried a real correctness point inside a feature nobody asked for:
streaks are a stored counter, and a stored counter drifts across
backfills and devices. If a streak is ever seen to be wrong, that is the
cause, and deriving it from the check-in log is the fix — as a bug fix,
not as this phase.

---

## Part 4 — Surface, last

### Phase 19 · Per-mission activity
bat-board already writes `BatLog` for everything. Surface it on the mission:
created, rescheduled four times, 2h40m focused. "Postponed six times" is a
fact about a mission worth seeing.

### Phase 20 · Attachments ✅ done 2026-12-05

**Cloudflare R2, not a Railway volume.** The open question in the note below
was backups, and the answer turned out to settle it the other way: Railway's
volume backups are opt-in, their own docs call the feature "still under
development", and wiping a volume wipes its backups with it. R2 is built for
this, costs nothing at one person's volume of receipts, and survives anything
happening to Railway. The owner chose it on 2026-12-04 and set up the bucket
and token himself; the app reads four `R2_*` variables and is simply dormant
without them.

**The requests are signed by hand**, in `services/object_store.py`. The usual
client for the S3 API is boto3 — about eighty megabytes of dependency for
four operations, on a project that already keeps its image slim. Signature V4
is a published, stable algorithm, and the implementation is checked against
**two of AWS's own test vectors**: the signing-key derivation, and a
canonical-request hash. Both are hash outputs, so a match is evidence rather
than a tautology.

Decisions worth keeping:

- **The store knows nothing about users.** Ownership is a database question,
  answered in `attachment_service` before a key reaches the store. A store
  that decided who may read what would be a second permission system, and two
  permission systems eventually disagree.
- **Receipts are served through the app, never from the bucket.** Public
  access is off, so a receipt is unreachable by anyone not signed in as its
  owner — including by someone who guesses a key. The browser cannot put a
  bearer token on an `<img src>`, so the page fetches the bytes and hands
  them over as an object URL, and revokes it on unmount.
- **A photo is re-encoded on the way in**, capped at 2000px on the long edge.
  That keeps a 5 MB phone photo under a few hundred KB, and it **strips the
  EXIF — which on a phone includes the GPS coordinates of where the photo was
  taken.** Nobody attaching a receipt is consenting to store their location.
  The orientation flag is applied to the pixels first, or every portrait
  photo would be stored on its side.
- **The object key is generated, never derived from the filename.** A
  filename is user input, and user input in a path is how one person's upload
  lands on another person's object.
- **Bytes first, then the row.** A row written before the upload succeeds
  points at nothing, which to its owner is indistinguishable from a lost
  receipt. Deleting goes the other way — row first — so no request can find a
  key whose object is already gone.
- **Deleting a transaction removes its receipts through the service, not
  through the database's CASCADE.** A CASCADE would drop the rows and leave
  the files in the bucket for ever, unreferenced and quietly paid for.

The ledger carries an `attachment_count` per row, filled by one batched
query, so the paperclip can be drawn without a request per row.

Verified by 53 backend tests (15/15 mutations caught) and 16 frontend
(10/10). Migration 038 is additive and reversible, proven up, down and up.

### Phase 20 · Attachments
Alfred already handles images over Telegram; missions cannot hold one.

### Phase 21 · Themes — John Wick and Winter Soldier
**Dropped by the owner, 2026-12-17** — "i can be batman all day."

Kept here for the reasoning, because the scope line was right and may be
worth something if the question ever returns. The colour half was always
cheap: the palette was unified on 2026-11-04, so three atmospheres are a
swap of `:root` values. The expensive half was the app's own **vocabulary**
— "Missions", "Bat Points", "The Recruit", every empty state and heading
moved behind a lookup keyed by theme. That is a string-indirection refactor
across nearly every component, it adds nothing the user can *do*, and it
taxes every phase after it, because each new feature then needs three
spellings of every word it introduces.

If the look is ever wanted again, build **colours only** and leave the
words alone: roughly a day, and it carries no ongoing cost. The scope line
that made the original safe still holds — a theme changes the app's own
surface, never anything the user wrote, and never Alfred, whose voice is
derived from `reports/Human behaviour science for Alfred.md` and must not
be re-skinned into a performance.

### Phase 23 · The focus timeline strip — **done** (2026-11-20)
The right-hand panel draws the day as blocks against a 24-hour scale, with
a line at now. This is recommendation 3 of the TickTick report and the
passive half of the capture fix: unlogged time shows as a visible hole,
which invites backfill without a nag.

`GET /api/focus/day` returns each block already placed on a 0–1440 scale.
The placement is the server's job, not the browser's: these columns are
naive UTC and the day is the user's own, so which date a 23:30 block
belongs to depends on who is looking.

Three decisions the tests pin down. A block crossing midnight appears on
**both** days as the part that happened on each, while `minutes` stays the
whole session, so the bar and the number never quietly disagree. An
unfinished session is drawn up to now but **no further than
`STALE_FOCUS_HOURS`** from its start — the scheduler already closes a
session left open that long as abandoned, and without the cap a tab closed
last week painted itself across every day since. And **work time is named**
rather than dropped into "unassigned": the work track earns no points and
nothing here touches points, but an unlabelled block is exactly the hole
this strip exists to make visible.

The strip sits full width below the timer rather than in the right-hand
column — twenty-four hours squeezed into a third of the page is unreadable.

### Phase 24 · Quantified habit goals — **done** (2026-12-19)

A habit can ask for an amount rather than a tick: five pages, 2.5 km, eight
glasses. `goal`, `step`, `unit` and `entry_mode` on the habit; the amounts
themselves in `bat_habit_amounts`, keyed on the user's own local day
(migration 041, additive and reversible).

**The one rule everything else follows from.** Partial progress is
first-class in the RECORD and worth nothing in the SCORE. Two of five pages
is a true fact about the day, is drawn on the card and on the chart, and is
not a kept day: no completion row, no points, no streak. That is why the
amounts live in their own table rather than as a column on
`habit_completion_logs` — a completion row means one kept occasion to
adherence, the run, the calendar and the history alike, and a half-done row
sitting among them would be counted as kept by every one of those that
forgot to filter it out. Two tables makes it true by construction instead
of by vigilance.

**The reward is flat.** A kept occasion pays `HABIT_REWARD`, once, whatever
the number. Pricing points by the size of the amount would pay a person for
rounding up, which is the one thing a record must never reward — the same
argument that took the streak and the adherence multipliers off this reward
already, and the same argument as rule 5.

**Nothing downstream learned that quantities exist.** Logging an amount
writes its row and then reconciles that occasion's completions to whatever
the total now justifies, through the ordinary completion rows. A tap on a
counting habit is an amount, not a check-in. Removing a check-in takes the
day's amounts with it and settles the occasion against what is left, rather
than emptying a week because one of its days was undone.

**Correcting a number works because nothing is cached.** Kept occasions are
derived from the total alone — `completions_for(total, goal, target)` — so
`set` on a day takes a wrongly-typed 50 back out as cleanly as it put it
in, points included. `best_streak` is never lowered.

**Thousandths of a unit, never a float.** These columns are summed, and a
month of floats added up reads 46.99999999999999. Rounded rather than
truncated on the way in, because `1.001 * 1000` is `1000.9999999999999` and
shaving it would make a goal fractionally harder to reach than the person
was told.

Alfred gets `log_habit_amount`, behind the same wrong-record guard as a
check-in, and is told in the tool's own description never to call a day
done before the goal is reached.

Two things found and fixed while verifying this in a browser, neither of
them phase 24:

- **The Focus screen showed a session length of 21 beside a clock reading
  25:00.** The length and the countdown were initialised from two separate
  literals and only one of them heard about the user's own median. They are
  one constant now, the median goes through the setter that moves both, and
  it never reaches into a session already running. Four tests asserted the
  old mismatch and were encoding the bug.
- **The length box clamped on every keystroke**, so 25 to 40 was impossible
  by typing: the box had to pass through "4", which was snapped to the
  five-minute floor before the second digit landed. The floor now applies
  when typing stops, an emptied box reverts rather than falling to 5, and
  out-of-range says so in words while you type.

And the flip clock was rebuilt in machined metal — brushed striations, a
bevel lit from above, steel hinge pins — plus a font fix: it named Share
Tech Mono, which phase 41 stopped downloading, so every digit had been
falling back to the device's default monospace.

**Not done here:** no "at most" mode (a habit to do *less* of must still be
inverted by hand), and no quantity on a focus session.

---

#### The original note

The Create Habit dialog's "Reach a certain amount": `5 Pages/Day`, a
unit, a step, and **When checking: Auto / Manual / Complete all**. The
habit detail panel then shows monthly completion in that unit and a
daily-goals chart.

Worth having, and the report already specified the model (`goal`, `step`,
`unit`, boolean or numeric). Note that bat-board's `minimum_viable` is
the better half of the same idea — shrinking the goal beats tracking
fractions of it — so quantities are an addition, not a replacement.

### Phase 25 · A habit detail panel — **done** (2026-11-20)
Monthly check-ins, total, check-in rate, current streak and a month
calendar. bat-board held all of this already and showed almost none of it:
a habit row had a number and a bar over a log going back to the day it
started.

`GET /api/habits/{id}/history?month=YYYY-MM` returns the month day by day
in **five** states, and the distinctions are the substance:

- `rested` is **not** `missed`. A planned rest leaves the denominator
  rather than entering it as a miss, so resting cannot lower the rate —
  there is a test that says exactly that. A calendar drawing the two the
  same would re-tell the person the one thing the rest day exists to stop
  saying.
- `not_due` is not a miss either. A weekly habit is not failing on the
  other six days.
- `upcoming` is not a miss. Opening November on the 20th must not paint
  the rest of the month red.
- `check_in_rate` is **null, never 0**, when nothing has been due yet. 0%
  is a verdict, and a habit that has not been asked for anything has not
  failed.

`HabitCompletionLog` has no owner of its own — it hangs off the habit — so
the habit is resolved against the owner first and every row read through
that. Check-ins are bucketed into the user's local day, the same way the
check-in was recorded.

### Smaller, worth taking

- **A focus note** on the session — "what do you have in mind?" — which
  is also the obvious place to ask what the unlogged time was.
- **Icon or emoji per habit**, and per list when lists arrive. Cheap,
  and a board of twenty identical rows is harder to scan than it needs
  to be.
- **Habit sections**, same mechanism as mission sections (Phase 9).
- **A start date** on a habit, so adherence does not count days before
  it existed.

### Refused, from this batch

- **"Goal Days: 21 days"** in the dropdown. AGENTS.md rule 4 bans the
  21-day habit myth outright, and shipping it as a preset would teach it.
  A horizon is fine — 7, 30, 100, custom — but not that number.
- **Pomo count as a headline.** "Today's Pomo: 1" counts bells, not work.
  bat-board already leads with minutes and should keep doing so; a count
  of completed timers rewards starting them, which is the behaviour that
  produced a 25-session total against 8 hours.
- **A badge for the goal-days streak.** Same objection as the 3/7/21
  ladder already refused.

---

## What not to copy, and why

- **Premium gating.** Half the screenshots are an upsell. There is one user
  per deployment and nothing to upsell.
- **Sharing, members, assignees.** bat-board is a personal life OS. Every
  query is scoped by `owner_id` and should stay that way.
- **Zapier / IFTTT / Slack.** Alfred over Telegram already is the
  integration surface, and a conversational one is better than a webhook.
- **Leaderboards and social comparison.** Already refused in the TickTick
  report, for reasons the evidence supports.
- **The 3/7/21 badge ladder.** Embeds the 21-day myth this codebase bans
  (AGENTS.md rule 4).
- **Constant Reminder / DND bypass.** Escalation is precisely what produced
  the ignored-medicine month.
- **A general AI chat box.** Alfred is not a chat box and should not be
  flattened into one.

## One worth stealing that is not in the screenshots' spirit

**An MCP server for bat-board.** TickTick ships one, and the owner works in
Claude Code every day. A small MCP over the existing services would let an
assistant read and write the board directly from the editor — the same
tools Alfred already has, exposed on a second surface. Cheap, because
`services/alfred_tools.py` is already the tool layer; it would need an auth
story of its own.

---

## How to build it

One phase at a time, each shippable on its own, in the order above unless
something urgent cuts in. Every phase: additive migration, tests that fail
before the change, mutation-check the ones that matter, merge to `main`
and watch it deploy.

Phases 8 and 9 are the spine and were built in that order, because
sections need lists to live in. 10–13 were the rest of that plan and the
owner dropped them; the spine stops at sections.

---

## 19 and 20, revisited 2026-11-20

**19 — Per-mission activity: dropped.** The owner read it back and did not
want it. He is right: a per-mission audit log is written constantly and read
almost never, and "what happened to this mission" is already answerable from
the mission itself, the logs feed and Alfred's memory. Not an oversight — a
decision, and not to be re-proposed.

**20 — Attachments: unblocked, and re-scoped to receipts first.**

The old note said Railway's filesystem is ephemeral, so there was nowhere to
put a file. That conflated two things: the container's own disk is ephemeral,
but a **mounted Railway volume is not**, and the project already runs one —
`postgres-volume`, attached to the database service. Volumes mount to any
service and survive deploys. Hobby allows 5 GB and ten volumes per project,
resizable live, at roughly $0.15/GB/month against $5 of included usage. At
~200 KB a photo that is tens of thousands of receipts, so storage is not the
constraint it was assumed to be.

Two constraints that are real, and belong in the phase rather than in a
footnote:

- **A volume pins its service to one replica.** Nothing today needs more, and
  the scheduler's multi-worker safety is unaffected — but scaling out later
  means moving to object storage, so the upload path should go through one
  service function rather than being scattered, to keep that a swap.
- **Backups are the open question.** Postgres gets Railway's backups; a file
  volume is a separate story and must be confirmed BEFORE it holds the only
  copy of anything. A receipt the user cannot get back is worse than no
  attachment feature.

**Receipts first, because finance gave this a reason to exist.** The app this
project is replacing puts a camera on its expense form. A photo of the receipt
attached to the transaction is the use with real pull; attachments on missions
and notes follow the same machinery once it works.

---

## The work track, removed 2026-11-21

The owner stopped using it and asked for it gone from bat-board and from
Alfred both. Three tables, the routes, the panel, the twelve Alfred tools and
the on/off switch are all deleted; migration 036 drops the rest.

Two things were protected on the way out, and both are worth remembering
because they are the general shape of removing a domain here:

- **Focus hours survived.** `bat_focus` rows could carry a `work_task_id`, and
  those sessions are real hours somebody sat through. Dropping the column
  leaves every row intact with its minutes; nothing cascaded. The migration
  was tested by seeding a 120-minute work session and checking it still
  existed afterwards.
- **`signal-work` is a colour, not the feature.** It is used by habits,
  missions, countdowns, StatTile and Button. A find-and-delete on "work"
  would have broken half the interface.

One rule changed rather than disappearing: a focus session on a work task
earned **no** points, deliberately. With no such thing as a work session, all
sessions now earn in the ordinary way. Nothing was awarded retroactively.

---

# The finance track — phases 26 to 36

Added 2026-11-20 on the owner's brief: log income and outgoings with mechanics
matching **Money Manager** (Realbyte), let Alfred see the picture, and let him do
the planning arithmetic — a car, a wedding, "what can we do with what we have".

The research is `reports/Personal finance mechanics for bat-board.md`, and it is
the source of truth the way the behaviour report is for habits. Read it before
starting any phase here. Four things in it are not negotiable later, because they
are baked into the stored rows: **money is an integer of minor units, never a
float**; **one resolver owns the posting invariant**; **the exchange rate lives
on the transaction**; **the period start day is a setting, not the 1st**.

Two new project rules come with this track, and belong in `AGENTS.md` when
phase 26 lands:

- **Money earns no Bat Points.** The same boundary as the work track, for a
  sharper reason — paying for logging rewards logging over accuracy, and paying
  for spending gamifies money. Points are written in exactly three services
  (mission, habit, focus). Finance must not become a fourth, and a test asserts
  it.
- **Finance is switchable off, and off means off.** `finance_enabled` copies
  `work_enabled` exactly: tri-state, NULL resolving to "on if they already have
  finance data", destroying nothing when switched off.

---

## 26 — The ledger ✅ done 2026-11-20

The foundation, and the only phase that is hard to change afterwards.

Shipped with one refusal worth recording: **a transfer between two different
currencies is rejected rather than booked.** One row carries one amount, so the
sum that leaves is not the sum that arrives, and guessing would invent money at
the far end. It needs a second amount and its own rate — a change to the row,
not a patch to the check. Everything else in this phase is as described below.

**Accounts** with a group (cash, bank, card, savings, investment, loan,
insurance, other), each with its own currency and an opening balance.
**Categories** in two separate trees, income and expense, with parent/child and
a shipped preset set that is fully editable. **Transactions** of exactly three
types — income, expense, transfer — each one *moving money between accounts*,
which is what makes a transfer not an expense and a credit-card payment not a
purchase.

Balances are derived by summing signed effects, never stored as a column that
can drift out of agreement with the rows that produced it.

`finance_service.resolve_posting` is the single home of the invariant, in the
spirit of `mission_service.resolve_placement`: expense wants a from-account and
an expense category; income wants a to-account and an income category; a
transfer wants two distinct accounts and no category. Every writer — router,
Alfred tool, importer — goes through it. Ownership goes through a resolver like
`list_service.resolve`, which is the only thing stopping a transaction being
filed against another user's account.

UI: an accounts screen with balances by group, an entry form, a transaction
list. Deliberately plain; the reports come later.

**Done when** a person can record their real month and the balances match their
real accounts, and a cross-user isolation test exists for every finance table.

## 27 — Alfred can log it, and what he is allowed to say ✅ done 2026-12-06

Marked done on 2026-12-12, having shipped with the tools themselves: the
owner logged a day's spending in Telegram without opening the app, which
is this phase's own "done when", and the boundary went out in the prompt
beside them. The row in the table had simply never been moved.

The phase that decides whether the ledger gets used. A finance tracker dies of
entry friction, and this project's advantage over Money Manager's three taps is
that "spent 45k on lunch" in Telegram is fewer.

Tools: log an expense, income and transfer; list recent transactions; report
balances. Deletes go through the existing confirmation gate. Everything gated by
`finance_service.is_enabled` through the existing `work_blocked` pattern.

Shipping with it, not after it, because the moment Alfred can see money the
boundary matters:

- **He sees aggregates by default, not rows.** Totals, category sums, balances,
  surplus — not every merchant and amount. Alfred's context reaches an LLM
  provider that may be a third party under the user's own key.
- **The advice boundary in the prompt.** He does arithmetic on the user's own
  numbers. He does not advise on products, markets, instruments, loans or
  currencies, and says plainly that this one deserves a person.

**Done when** the owner can log a day's spending in Telegram without opening the
app, and the prompt work is reviewed by hand rather than generated.

## 28 — Bringing the history in, and getting it out ✅ done 2026-11-29

Built against the owner's real export — 411 rows, 20 June to 29 November —
and verified the only way that means anything: the totals it produces were
checked against the figures Money Manager itself displayed, month by month.
All six months matched to the som, 403 transactions created, nothing failed.

Three things about the format were found by reading a real file rather than
assumed, and each would have been a silent corruption:

- **Blank cells are absent from the XML, not empty.** A row with no
  subcategory simply has no cell for that column, so a positional reader
  slides every later value one place left — the amount lands in Currency and
  the kind lands in Amount. Everything is indexed by column reference.
- **A transfer is exported as TWO rows**, out of one account and into the
  other, same instant and amount. Imported naively that is two transactions
  and a ledger with money invented in it. The OUT row becomes the transaction;
  the IN row is the same movement seen from the far end and is skipped.
- **The last column repeats the header "Accounts" while holding the amount.**
  Trusting a header name would file every row against an account called
  "5000". The counterpart account comes from the Category column, where the
  format actually puts it.

Idempotent by content hash (migration 037), including an occurrence counter so
two genuinely identical purchases in the same second both import while the
same file twice adds nothing. The preview writes nothing and is shown first.

**One honest gap, surfaced in the interface rather than left to be
discovered:** the export carries transactions, not opening balances, so
accounts begin at zero and balances are the sum of the imported flows. Anyone
with money before the file begins sets an opening balance afterwards.

Export is CSV, and deliberately in major units with the currency beside them:
that file is for people and other programs, not for re-entry into the
minor-unit arithmetic the ledger uses internally.

### Original plan

Early on purpose. Every report, budget and projection downstream is only as
interesting as the history behind it, and the owner has years of it in Money
Manager. Importing turns phase 31 from a demo into something true on the day it
ships.

Money Manager's Excel export in, mapped onto accounts, categories and the three
record types, with a dry-run that reports what it would create and what it
cannot match before writing anything. CSV and Excel out, because export is a
first-class feature in a product holding somebody's ledger, not a courtesy.

**Done when** a real export file lands as rows whose totals match the source
file, and a second import of the same file creates nothing new.

## 29 — Budgets, and the month that starts on payday — PARKED

**Parked, not dropped, on 2026-12-16.** The owner does not want a budget
right now. Shelved whole and ready to pull off the shelf when he says so —
so nothing below is deleted, and nothing elsewhere should be built to
assume a budget exists.

Worth knowing when it comes back: the hard half is already in the codebase
and shipped for other reasons. `period_start_day` is on the account,
`period_window` and `current_window` are in `finance_service`, and Alfred
already answers "this month" through them. What is missing is a budget
table, the payday setting in front of a person, and the bars.


A monthly budget per category, with weekly and annual periods, and spend against
it. The period start day is a per-user setting resolved through
`services/timezones.py` — salary dates are what make a budget match a life, and
naive "this month" is the same bug this project already hit with naive "today".

**Carry-over is the one deliberate step past the parity target**: Money Manager
does not have it and its users keep asking. Unspent budget rolling forward,
opt-in per budget, off by default.

**Done when** a budget whose month starts on the 25th reports the right window
in any timezone.

## 30 — The predictable half, posted for you — PARKED

**Parked, not dropped, on 2026-12-16.** It automates the half of logging
that is knowable in advance, and the owner's outgoings are not predictable
at the moment — so it would automate almost nothing. He expects to want it
when that changes. Shelved whole; nothing below is deleted.

The design holds whenever it comes back, and the hard part is unchanged:
scheduling rides on the existing minute tick, which can fire on two workers
at once, so posting goes insert-first against a UNIQUE constraint. A salary
posted twice is a corrupted ledger whose first symptom is a balance nobody
can explain.


Salary, rent, subscriptions, loan instalments — recurring transactions and
automatic transfers on a configurable frequency. This removes the half of the
logging that is knowable in advance, which is the other half of the friction
problem.

Scheduling rides on `POST /api/internal/cron/tick` and the existing insert-first
exactly-once pattern on a log table with a UNIQUE constraint. A salary that
posts twice because two workers ticked together is a corrupted ledger whose
first symptom is a balance nobody can explain.

**Done when** a recurring record fires once under repeated ticks and concurrent
workers, proven by a test that ticks twice.

## 31 — Where the money went ✅ done 2026-12-03

The reporting surface, and with phase 28 behind it, immediately meaningful: by
category with drill-down into subcategories, by month, in and out as cash flow,
and a calendar of daily totals. The focus timeline strip from phase 23 is the
house precedent — the gaps and the spikes are the point.

**Done when** the figures reconcile against the transaction list, and spending
with no category is labelled rather than folded anonymously into a total.

Delivered as a **Stats** tab beside Daily, Calendar, Monthly and Summary.

The one decision worth recording: **the breakdown is the server's, and only the
server's.** The Summary tab previously computed its own category totals from
the rows on screen — a second implementation of the same arithmetic, which
would have drifted the first time a currency rate or a subcategory was rolled
differently in one place than the other. That block is gone;
`finance_service.category_report` is the single answer, and a test asserts its
total equals the ledger header's `expense_minor` for the same window.

The rest follows from that:

- **A subcategory is counted in its parent and nowhere else at the top level.**
  The parent line answers "how much on food", opening it answers "on what",
  and a test proves the top-level lines sum to the total rather than to double
  it. Rows filed on the parent itself appear as a child line beside its real
  children, because otherwise the children do not add up to the parent and
  nobody can tell why.
- **Spending with no category is a named line**, `Uncategorised`, never folded
  into an anonymous remainder. An unlabelled fifth of a month is the most
  useful thing the screen can say. (This is what survives of the original
  clause about work spending; the work track was removed in phase 27.)
- **Shares are of the window's own total**, so they sum to 100% and never
  argue with the header. A mutation that divides by a neighbouring figure is
  caught by a test on a total that does not divide evenly.
- **The trend strip uses the owner's budget month**, through a new
  `finance_service.period_window` that is the backend twin of the frontend's
  `monthWindow`. Two definitions of "November" would be two different reports.
  Both bars share one scale across the twelve months; scaling each month to
  itself makes every month the same height and says nothing.
- Transfers are in no breakdown and no total, as everywhere else.

Verified by 19 backend tests (9/9 mutations caught) and 13 frontend ones
(8 mutations), on top of the existing suites: 1022 backend, 466 frontend.

## 32 — What the next months look like — PARKED

**Parked, not dropped, on 2026-12-17.** Wanted — it is the projection the
rest of the money track leans on — but it needs history worth projecting
from. A median over periods that are known to be atypical is wrong in a way
that is hard to see from the figure itself, and a projection nobody can
check is worse than none. Unpark it once there are complete, ordinary
periods to take medians of. Nothing else should assume it exists meanwhile.

Projection, and the first phase where the honesty rules bite. **Medians of
complete periods, never means** — one hospital bill or one bonus destroys a mean
and the person then disbelieves the whole report, correctly. A **range, not a
point**, and the number of periods it rests on stated on the figure. The house
precedent is `focus_service.suggested_focus_minutes`: the user's own median,
never a constant.

No return assumptions, no inflation guesses, no borrowed rules of thumb. Their
numbers or nothing.

**Done when** a projection from four logged months says so on its face.

## 33 — Things you are saving for

Done 2026-12-22. The last open phase.

A goal is a target and the accounts that count toward it, and nothing else. It
holds no balance of its own and moves no money: saving toward a goal is the
ordinary act of having more in an account, so there is no second ledger to
reconcile and no way for the two to disagree. Deleting one takes nothing with
it, and the confirmation says so rather than reciting the generic "cannot be
undone", which beside a pile of savings says something false.

The research gives this feature its ceiling: a goal's defensible promise is
*clarity*, not that naming one makes anybody save. So the arithmetic is the
whole feature, and nothing in the UI claims otherwise.

### The honest half

A progress bar is what everybody builds and the least useful thing on the
card. `verdict` is the valuable part: what a chosen date demands each month,
*and how many of their recent months actually reached it*. "Needs 15 130 000,00
a month — not once in the last 6" is a different answer from "cleared in 5 of
6", and the required figure alone cannot tell them which one they are looking
at. Three layers, each appearing only when it can be honest — progress always,
`pace` when there are enough complete months, `verdict` only with a date.

### What the "done when" was pointing at

**Done when a goal in a different currency from the main one is right**, and
"right" means never mixing units:

- The currency is fixed at creation and an account in another one cannot be
  attached — it is refused, not silently dropped, because a progress figure
  quietly missing an account is the bug nobody would catch.
- The currency is not editable afterward, so the accounts cannot drift away
  from it.
- Progress is still exact for such a goal, since both sides are in the same
  units.
- But `pace` returns `other_currency` instead of a number of months. How long
  a som surplus takes to become dollars depends on a rate nothing in the
  ledger knows, and a date made of a guessed rate is worse than no date.
  `money_shape` refuses the same thing for the same reason.

### Shared, not duplicated

`money_shape.complete_periods` was extracted so the saving rate, the buffer
and the verdict all read "a month I can read" the same way — the running
period excluded, unlogged periods excluded, medians never means. Two
definitions would eventually disagree in front of the user.

Alfred gets `list_goals`, `create_goal`, `update_goal` and a
confirmation-gated `delete_goal`, calling the same service as the web — he is
handed real money and never minor units, as everywhere else in the money track.

### Not done here, and why

**No contribution log.** A goal watches accounts rather than recording
payments into itself. A separate record of "what I put toward the car" would
be a second ledger, and the first question anybody would ask is why it
disagrees with the account.

**Done when** a goal in a different currency from the main one is right —
`tests/test_saving_goals.py`, which holds the refusal, the fixed currency, the
exact progress and the withheld pace.

---

## 34 — Accounts you can name, and what a card is billing ✅ done 2026-12-17

Renamed on the way in. The phase was written as "cards, loans, and what you
actually owe"; the owner asked for the cards and said plainly that loans
machinery would be noise for someone who does not borrow, and that it would
distract from what is actually in hand. That is the right call and it is
rule 1 in miniature — the `loan` group stays, because other people have
loans, but nothing in the UI pushes anybody toward one, and with no loan
accounts the liabilities figure is simply the cards.

What the audit found, which changed the shape of the work: **accounts could
only be created through the API.** There was no UI at all — no create, no
rename, no archive — so the names the app shipped with were permanent.
`settlement_day` had been stored since migration 035 and read by nothing.

- **`update_account` / `remove_account`.** Rename, re-file, correct the
  opening balance, set or clear the settlement day, put away. A rename
  sweeps nothing: records point at the account by id, so every past row
  reads the new name the moment it changes.
- **The currency is frozen once anything is recorded on it.** A transaction
  has no currency of its own — it is read from the account the money lands
  in — so changing it would relabel every past amount in silence: the same
  figures, a different currency, with nothing in the record to show it.
  Editable while the account is still empty.
- **Removal says which of the two things it did**, the same pattern as
  categories: an account with records is archived, never deleted, because
  its rows would otherwise vanish from totals that already include them.
  The count is on screen before the button is pressed, and the button says
  "Put away" rather than "Delete" when that is what it will do.
- **`card_statement`.** Payable is the billed figure less what has been paid
  off since, not the raw statement total — a screen still demanding the full
  bill after you have paid it is wrong in the direction that makes people
  pay twice. Spending since the cut is counted separately: netting the two
  lets this month's groceries cancel last month's bill and reports both as
  settled. The day is capped at 28, so no statement silently skips February.
- **"On hand".** Cash and bank only. Net worth answers "how am I doing";
  this answers "what can I spend", and the two stop being the same number
  the moment a card or a deposit exists. Savings are yours, but counting
  them as spendable is how a month's budget eats next year's deposit.
- **The opening balance is typed as money**, through the same parser as the
  amount field, with a leading minus for a card that begins owing. The first
  draft asked for minor units, which is how somebody books a hundredth of
  what they meant.

Not done here: Alfred cannot create or rename an account. That belongs with
36 and 38, which are about his coverage.

**Done when** a card's payable figure matches a real statement. — met;
proved by tests that place spending either side of the cut, pay part of the
bill, and check the two figures stay apart.

## 35 — Before you commit to it — PARKED

**Parked, not dropped, on 2026-12-17.** It is a what-if layered on phase 32,
so it cannot say anything truer than the projection underneath it. Parked
with 32 and unparks with it.

"What can we do with what we have." A what-if over the projection: add a
commitment, a one-off purchase or a change in income, and see the shape it makes
— including the month a balance goes negative. Saved scenarios, compared side by
side, and never written to the ledger.

**Done when** a scenario can be run, kept and discarded without touching a
single real row.

## 36 — Alfred's financial register

Done 2026-12-20. Specified as a ban list and rejected as one: read on its own,
"the 50/30/20 rule, the latte factor, six months of expenses..." says Alfred
may never give anyone a rule, which is the opposite of what the evidence
supports. The research pass that followed is in §4a–4d of
`reports/Personal finance mechanics for bat-board.md`; three findings changed
the shape of the phase.

**A derived rule is the opposite of folklore.** Drexler, Fischer & Schoar's
Dominican Republic RCT found that rule-of-thumb training improved financial
practices, record quality and revenues where standard accounting training did
not, with the largest gains among those who started worst. Simple rules are
not the failure mode; *recited* ones are. So the ban is now "never give a rule
you did not derive", and the phase had to supply the means to derive one.

**A buffer should be computed, not recited.** JPMorgan Chase Institute found
over 60% of families could not absorb a simultaneous income dip and spending
spike, and argued explicitly that a rule-of-thumb savings strategy "may
actually leave families with an inadequate cash buffer", proposing a monthly
stress test instead. That is arithmetic on a ledger.

**Attention displaces.** Drawing attention to overdraft costs cut overdraft
probability ~3.7pp through *reduced spending* (Stango & Zinman) — but a
comparable nudge cut card late fees 13% while 31% of those who avoided them
overdrew a current account instead (Medina). A lone flagged figure moves the
cost rather than removing it.

### What shipped

`services/money_shape.py` — the stress test, on the person's own complete
budget months. Medians never means; the running period excluded; periods with
nothing logged excluded, because an unrecorded month is indistinguishable from
a free one and would otherwise cast most of the votes for a median of zero;
and a hard floor of three periods below which it returns a count and nothing
quotable. It reports the worst spending met by the leanest earnings as a
*construction*, labelled as one, beside the worst month that actually happened
— both, so neither carries the other's weight. `spike_ratio` is the derived
rule in one number. Reached by Alfred as `get_money_shape`, gated with the
rest of the finance tools.

`alfred_principles.MONEY_FOLKLORE` and `MONEY_JUDGEMENT` — the rules, beside
the habit myths so one test holds both, composed into the existing
`alfred_agent.MONEY_BOUNDARY`, which already reaches only a user whose finance
track is on. Four judgement rules: never flag one number without what paying
it does to the rest; the goal is theirs to name; describe, do not diagnose, in
its ledger form; and say how many months a figure rests on.

`alfred_sees_rows` (migration 042) — the aggregates-or-rows setting, in
Settings under Money. **Its default inverts the report's recommendation on
purpose.** The report wanted aggregates by default; `list_transactions` has
been live since the ledger existed, and silently withdrawing it from someone
who asked for nothing is what rule 3 forbids. NULL therefore means rows
allowed, and the setting takes them away. The gate covers exactly
`list_transactions` — the harm named is sending a merchant-by-merchant list to
a provider. `update_transaction` is deliberately left available, because its
id can only come from a row Alfred created in that conversation, so it
enumerates nothing, and removing it would mean a receipt he had just misread
could not be corrected.

### Not done here, and why

**No finance nudges.** The spec asked for them inside the existing nudge
budget and quiet hours. The obvious one — "you have spent more than usual this
month" — is precisely the single flagged figure that Medina's 31% says moves a
cost somewhere else, and §3 already establishes that reminder effects fade.
Building the thing this phase's own rule forbids would be incoherent, so the
deliverable is the boundary rather than new messages. `services/nudges.py` is
untouched and mentions money nowhere. If finance nudges are ever wanted, the
rule above is the specification: whatever is flagged carries the whole
position with it.

**No `get_money_shape` in the web UI.** It is Alfred's tool for now. The Stats
page already shows the monthly strip it reads from, and a second place for the
same figures to disagree is worth avoiding until someone asks for one.

**Done when** the folklore block is enforced by a test, as the habit myths
are — `tests/test_alfred_money_register.py`, which holds both the ban and the
derived-rule allowance, since dropping either half turns this into the wrong
feature: all prohibition, or all confidence.

---

## 37 — Alfred reads a receipt — DONE 2026-12-16

The owner's idea, 2026-11-21, and the best argument yet for attachments:
photograph a cheque or a receipt, and Alfred reads it, works out what it was,
and **asks before writing anything**.

"Shall I put 120 000 down as Health, out of the card?" — then it is one word
from him and the row exists, with the photograph attached to it.

Depends on **20** for somewhere to keep the image and **27** for the tools
that write a transaction. The image understanding already exists; it shipped
before phase 0.

Four things this must get right, because an agent that writes money rows off
a photograph is the riskiest thing in the project:

- **It proposes, it never posts.** Everything inferred from an image goes
  through a confirmation gate, even though creating a transaction is not
  destructive. The existing gate covers deletes because they cannot be undone;
  this needs it for a different reason — the figure was *guessed from a
  picture*, and the person is the only one who can say it is right. A wrong
  row in a ledger is worse than no row, because every total after it is wrong
  too and nobody knows why.
- **It says what it could not read.** A blurred total, a cut-off line, two
  plausible numbers — it names the uncertainty instead of picking. The
  existing honesty floor already forbids confident guessing; this is that rule
  applied to arithmetic.
- **It goes through `resolve_posting` like everything else.** Rule 5. An
  inferred row obeys the same invariant as a typed one.
- **A cheque is the most sensitive image in the app.** It can carry an account
  number, a name, a signature. The photograph is sent to an LLM provider that
  may be a third party under the user's own key, so this needs saying plainly
  in the interface before the first upload — not buried in a setting. The
  default stays what phase 27 sets: Alfred sees aggregates, and a receipt is
  shown to him only when the user hands him one.

**Done when** a photographed receipt becomes a correct row that the owner
approved, and a deliberately unreadable one produces a question rather than a
number.

### What shipped, 2026-12-16

`read_receipt` reads the picture and calls `receipt_service.propose`, which
writes nothing: it stages the row behind the same gate as the deletions and
returns the question. The gate guards a delete because it cannot be undone,
and guards this because the figure was inferred from an image. A proposal
stands for thirty minutes.

All four requirements above hold, and each has a test that fails without it:

- **It proposes, never posts.** YES is answered by the gate, never by the
  model. That nearly shipped broken — the gate recognised only `delete_*`,
  so a yes fell through to the model, which would then have been free to
  narrate a row that did not exist.
- **It names what it could not read.** An unreadable total produces no
  proposal at all; everything else named in `could_not_read` is declared in
  the question as the reader's own reckoning rather than the paper's.
- **`resolve_posting` decides the shape**, before the person is asked — a
  proposal the ledger would refuse means approving something that then
  fails, detached from the decision that caused it. A receipt is never a
  transfer.
- **The disclosure is made once**, in the conversation where the image is
  handed over, and before the proposal rather than after it. Recorded in
  `receipt_notice_at` (migration 040, nullable, reversible).

The image is taken from the turn, never from the model's arguments: naming
an image is how a model files one it was not handed. It is stored
unattached and bound to the row on YES, through the owner check — never by
id alone.

Sixteen deliberate breaks, sixteen caught.

### Found on the way

Two test files were asking the machine what day it was while the code asked
the user. The habit back-dating file failed every night between local
midnight and UTC midnight, and one money test failed for the same window —
the naive-today bug, inside the tests written to prevent it.

---

## 39 — The app has a face ✅ done 2026-12-16

**Rewritten on 2026-12-16.** As first written this phase was the icon and the
manifest — and both shipped inside **41**, which needed them to be installable
and built them early. Rather than tick off work already done, the owner asked
for what he had actually been describing: the app looking like itself rather
than like a desktop app shrunk down.

The first job was finding out what was still true. Several of the complaints
behind this phase had already been fixed and the screenshots predated the
fixes: the Money → Stats screen already had the donut, the ranked list with
its colour swatches and bars, and the twelve-month strip already sat folded
away at the bottom; Summary already read **Accounts**, under Assets,
Liabilities and Net. Rebuilding any of that would have been motion, not work.
**Three things were genuinely wrong.**

### The companion got out of the way

A 56px circle pinned to the bottom-right corner covers whatever is in that
corner, and every screen puts something different there: an amount in the
stats list, the bin on a ledger row, the third soundtrack. It cannot be moved
somewhere harmless, so it moves with you — tucked away while you scroll down
a list, back as soon as you scroll up. Going down is reading; coming back up
is looking for a control. It listens to `main`, which is what actually
scrolls, and only past a threshold, or the small bounce from a tap near the
edge of a list makes it flicker.

### The headline became a headline

The three figures at the top of Money were **11px** — smaller than the row
amounts beneath them, so the summary read as a footnote to its own ledger.
They were that small because a month in som spells out to eleven characters
and three of those do not fit across 375px. `formatCompact` shortens them on
a phone only — 2,9M · 5,1M · −2,2M — so they can be the size they deserve,
with the exact figure on the element and the arithmetic in the rows below.

It rounds, so it is only ever used where the exact figure is also on screen:
**a rounded number must never be the only answer a ledger gives.** It counts
in minor units rather than whole ones, or a million minor units of a
two-decimal currency — ten thousand — would print as "1M". And below a
million nothing is shortened, because "9 400" is already short and "9,4K" is
a worse way to say it.

The two spellings are not a Tailwind `sm:` pair. They are *text*: rendering
both and hiding one with CSS leaves the hidden one in the accessibility tree,
and a screen reader reads the month's spending out twice, in two different
ways. One is rendered, chosen by a media query.

### The mark got a source it is possible to edit

The debt from 41, and the one thing the original phase said not to do:
*"SVG first so it stays sharp and stays editable, rather than a PNG nobody
can change."* It shipped as four PNGs drawn by a script in a temp folder.

The mark itself was redrawn on 2026-12-17 to the oval emblem, from a
reference the owner supplied, and **traced rather than drawn by eye**: the
outline is the reference's own contour, intersected with its mirror so the
wings are identical, simplified to 93 points. Its construction is the
opposite way round to what it looks like — a *filled* yellow ellipse with a
*black* bat over it. The yellow "ring" is the ellipse showing past the
wings, which is why it thins towards the top and bottom; drawing it as a
stroked ring with a yellow bat inside cannot produce that. The ellipse keeps
the emblem's 1.806 ratio, so a square tile has a band of plate above and
below. The mark is DC's, which is fine for the owner's own use and is not
something to put on anything published commercially.

`public/icons/bat.svg` is now the source **and** the favicon — one file that
is sharp in a tab at 16px and at any size a browser asks for, instead of a 16
and a 32 that go stale separately. `scripts/make_icons.py` rasterises the
sizes iOS and Android still need as PNG, and it **parses the SVG** rather
than holding the numbers a second time: two copies of a drawing drift the
first time one of them is edited, and this drawing already drifted twice
while it was being made. Three of the four regenerated files came out
pixel-identical to what shipped; the 180px one differs on 0.57% of its
pixels along one curve, where the old script truncated its ellipse bounds to
integers and the SVG keeps them exact.

**Done when** the companion never covers what you are reading, the summary is
the biggest thing in the summary, and the mark can be changed by editing one
file. `mobile.test.js` holds all three: **22 mutations, 22 caught.**

**Not done, and deliberately:** Liquid Glass, per the withdrawal under 41.

## 40a — Categories you can shape ✅ done 2026-12-04

Pulled out of 40 and built first, because the gap it closed was not a missing
convenience: **there was no way to create a category at all.** Every category
in the app had arrived through the Money Manager import, which is why a meal
had nowhere to go — the old app's set had no breakfast or lunch in it, and
nothing in bat-board could add one.

Three pieces:

- **A starter set**, `services/finance_defaults.py`: 68 lines, each with its
  own emoji, one level deep. The top level is the shape of a household's
  outgoings rather than anyone's taste; the second level only goes as deep as
  a question somebody actually asks — "how much on food" and "how much of
  that was groceries rather than eating out" lead to different decisions,
  "how much on Tuesdays" leads nowhere. Meals are split out deliberately:
  breakfast, lunch and dinner are the rows typed several times a day, and
  their rhythm is the spending pattern most people can change the week they
  see it. Planting is idempotent and matches on name within a kind, so
  someone arriving from another app ends with one Food that has meals under
  it, never two Foods.
- **A grid picker** in place of the dropdown. A dropdown of sixty categories
  is a list read one line at a time through a slot one line high, and it is
  the slowest step in recording anything. A grid gives every option a fixed
  position, so finding one becomes recognition rather than reading — which is
  also why every default has an emoji. Tapping a parent opens its children in
  place, and **the parent stays choosable there**: "Food" is a complete answer
  when you have not decided whether it was lunch or a snack, and forcing a
  subcategory means inventing one.
- **A manager** to add, rename, re-emoji, move and remove, at both levels.

Two rules are load-bearing in the backend, both the owner's:

- **A rename reaches every past record for free.** A transaction points at its
  category by id, so changing the name changes what every past record says it
  was for, with nothing to sweep. Eram becomes Eramm everywhere, including in
  last year's report.
- **Delete never deletes.** `DELETE` archives, so a record filed under a
  removed category keeps reading its name and icon for ever, and the category
  still appears in reports covering the months it was used. Removing the row
  would blank what a past expense was for, and that is recoverable from
  nowhere. Putting a parent away takes its children with it.

Verified by 28 backend tests (10/10 mutations caught) and 29 frontend
(12/12 mutations).

## 40 — Everything recorded can be corrected ✅ done 2026-12-12

416 transactions were imported and **not one of them can be changed**. Nor can
a category be renamed, given a different icon, or merged with another. The
only edit the ledger currently offers is deletion, which is not an edit.

A ledger you cannot correct is a ledger you stop trusting the moment it is
wrong once, and it will be wrong — a mistyped amount, a purchase filed under
the wrong category, a date a day out.

**Every field of a transaction**: date, amount, kind, account (both sides on a
transfer), category, note, description. Imported rows and typed rows alike —
there is no second class of record here.

**Categories**: rename, change the icon, move a subcategory to a different
parent, archive, and **merge**. Merge earns its place from the real data: the
imported set has `Other` in both trees plus `Unknown`, and nothing can tidy
that today.

Four things this must get right:

- **Editing goes through `resolve_posting`**, like every other writer. Rule 5.
  Changing an expense into a transfer rearranges which account fields are set,
  and that invariant has exactly one home.
- **An edited imported row keeps its `import_key`.** Re-importing the same
  file then skips it rather than restoring the old values: the person's
  correction wins over the file, which is the only defensible order. Worth a
  test, because the opposite is a silent revert.
- **Renaming a category does not rename it in Money Manager**, and the
  importer matches by name. Tested rather than assumed: re-importing the SAME
  file after a rename recreates nothing, because every row is skipped by its
  key and the category path is never reached. The old name comes back only
  when a LATER export contains NEW rows filed under it — which, for a category
  still in use, is the next export. Say that at the point of renaming: the
  rename holds, and the old name may reappear beside it after the next import.
- **A record keeps its category name for ever, whatever happens to the
  category.** The owner's rule, 2026-12-03, and it decides the design.

  Renaming needs nothing: a transaction stores `category_id` and the name is
  read live, so renaming ERAM to ERAMM shows ERAMM on all 416 past records at
  once, with zero rows updated. That already works.

  Deleting is the problem. `category_id` is `ON DELETE SET NULL`, so a delete
  today strips the name off every record that used it. The fix is **not** to
  copy the name onto each transaction — that is a second source of truth, and
  it would make rename and delete behave inconsistently with each other.

  Instead: **a category in use is archived, never deleted.** The row survives,
  so the name survives on every record that points at it; it simply stops
  appearing in pickers. `archived` is already on the table. A category with
  **no** transactions is genuinely deleted, because a typo nobody used should
  not clutter the list for ever.

  The interface says which of the two happened and why, rather than offering
  a "delete" that quietly means something else. Merge is how you actually get
  rid of a used category: move its records to another, then the empty one
  deletes for real.

**Tags are a new column.** Money Manager exports a Tag field, the importer
currently drops it because the owner's export has none, and he has asked for
it. Additive migration, nullable, and the importer starts carrying it.

**Done when** a transaction can be corrected in every field, a category
renamed and merged, and a re-import of the same file leaves every correction
standing.

### What shipped, 2026-12-12

All of it, plus one thing that was not in the plan.

Every field of a record is editable from a pencil on its row, through the
same form that creates one — a separate edit screen is how the two drift
until one allows a shape the other refuses. The edit goes through
`resolve_posting`, so turning an expense into a transfer rearranges the row
as a whole rather than field by field, and the currency is re-derived from
the account the money ends up in. `import_key` is left alone, so a
re-import of the same file skips the corrected row instead of restoring the
file's version.

Categories gained **merge** and a removal that says which of the two things
it did. "In use" asks about the whole branch: a parent with nothing filed
directly under it but a year of it under its children is archived, not
deleted. Alfred got `update_transaction` — a correction rather than a
delete-and-relog, which would take the receipt photo with it.

The tag column arrived with migration 039, additive and reversible, and the
importer carries it now.

**Not in the plan, found on the way.** The guess-and-arm interlock that
stops Alfred acting on the wrong record compares titles fuzzily, and a money
record has no title — its label is mostly boilerplate. "expense of 6000.00
UZS — Bus" scored 0.67 against "income of 78000.00 UZS — Parents", clearing
the 0.6 bar. The guard would have waved through a correction, or a delete,
aimed at the wrong row. `titles_match` now treats differing numbers as
differing items, which reads just as true of a title: "Chapter 3" is not
"Chapter 8".

---

## 41 — It feels like an app on the phone ✅ done 2026-12-16

The owner uses bat-board as a web app on an iPhone. It is currently a desktop
site that happens to fit. Asked for on 2026-12-03, including Apple's **Liquid
Glass** look.

### What is actually wrong today, counted rather than guessed

- **`index.html` has nothing.** No `viewport-fit=cover`, so `env(safe-area-inset-*)`
  reads as **zero** and the notch and home bar are simply ignored. No
  standalone meta, no status-bar style, no `theme-color`, no manifest, no icon.
- **Nine controls appear only on hover**, across missions, habits, notes,
  countdowns, finance, stats, lists and Alfred. There is no hover on a
  touchscreen: those controls are invisible or need a phantom first tap. The
  delete button on a money row is one of them.
- **Six uses of `h-screen` / `100vh`.** The iOS URL bar makes `vh` wrong by
  about 60px, so the layout is cut off or scrolls when it should not. `dvh`
  is the fix.
- **Inputs below 16px.** Safari zooms the page when focusing an input whose
  font-size is under 16px, and does not zoom back out. Several forms do this.
- **Thirty-five responsive class usages in the whole app**, and a sidebar that
  assumes a mouse.
- Four Google font families on a phone connection.

### Liquid Glass: asked for, then dropped

The owner asked for Apple's Liquid Glass look and then withdrew it on
2026-12-03: **"at least try best mobile experience UI and UX, not liquid
required."** So this phase is about the experience, not the finish.

The research is kept because it is what makes the withdrawal sensible rather
than a retreat. **Refraction — the convincing part of real Liquid Glass — does
not work in Safari.** On the web it needs an SVG `feDisplacementMap` fed into
`backdrop-filter: url(#…)`, and **only Chromium applies it**. On the device
this is actually for it does nothing, so the honest ceiling was always blur,
saturation and a specular rim: glassmorphism, not Liquid Glass.

If any of it is wanted later, Apple's own rule applies and is the one most
web imitations break: **glass belongs to the navigation layer floating above
content, never to content itself.** The bar, the header and sheets — never
cards, the ledger or the calendar. A trap worth keeping too: never put
`url()` and `blur()` in the same `backdrop-filter`, because Firefox drops the
whole declaration.

One trap worth recording: never put `url()` and `blur()` in the same
`backdrop-filter` declaration. Firefox drops the entire value.

### The work

- **The shell.** `viewport-fit=cover`, `apple-mobile-web-app-capable`,
  `black-translucent` status bar, `theme-color` matching the app background
  (Safari tints the status bar from what is near the top — a mismatch shows a
  bright bar), safe-area padding via `env()`, `dvh` throughout, and
  `overscroll-behavior` so the page does not rubber-band behind a sheet.
- **The layout.** The sidebar becomes a **bottom tab bar** on phones, because
  the top of a tall screen is out of thumb reach. Panels go full-bleed. Wide
  tables become stacked rows. Modals become **bottom sheets** with a drag
  handle, which is what an iPhone user expects a dialog to be.
- **Touch.** No control that exists only on hover. Minimum 44×44pt targets.
  16px minimum on every input. Momentum scrolling, and no tap-highlight
  flash.
- **Finish.** Plain, fast and legible. A translucent bar is welcome where it
  costs nothing, but nothing here depends on an effect, and no frame is
  spent on one.

**Done when** it can be used one-handed on a phone, nothing hides behind the
notch or the home bar, no input zooms the page, and every control reachable
by mouse is reachable by thumb.

Shares the manifest and icons with **39**, so they are built together.

### What shipped

The audit above held, with three corrections found by measuring rather than
reading: the bottom tab bar **already existed** (it needed the safe-area
inset and real targets, not building); `font-mono` is used 282 times and
there is no `mono` key in the Tailwind config, so **Share Tech Mono was
downloaded on every page load and never applied**; and Exit appeared twice,
in the header and as an eighth tab on a bar already sharing 375px.

- **The shell.** `viewport-fit=cover`, `theme-color`, the Apple standalone
  meta, a manifest and a drawn icon set. Four font stylesheets became one,
  three families, and the weights Inter actually uses — no visual change,
  one round trip instead of four.
- **`dvh` everywhere**, including the three splash screens.
- **Safe areas on the shell**, not on `main`. See the trap below.
- **Touch.** The eight hover-only controls get a `can-hover:` variant, so
  they hide only where a mouse exists. Targets grew in the shared
  primitives rather than in forty call sites: `IconButton` 28 → 40,
  `Button` and `Segmented` to 44 and 36 below `sm`, the ledger row's three
  actions to 44 tall, the arithmetic chips from **32×20** — the smallest
  controls in the app, on the one feature built for a phone — to 44×40.
  The mission checkbox keeps its 20px box and takes the tap out to 44 with
  a pseudo-element, so the hit area grows and the layout does not move.
- **Dialogs are bottom sheets** below `sm` and centred cards above it.
- **Rows restack.** A ledger row gave a quarter of its width to the
  category and squeezed the note to "Gro…"; the category now joins the
  account on the second line. A mission's five actions take their own row,
  so the title stops wrapping to three lines.

### The trap this phase is really about

`.px-safe` and `p-4` set the same two properties. Which wins is decided by
**stylesheet order, not class order** — the custom utility did, and `main`
rendered with **zero horizontal padding** at every width. It looked
deliberate, which is why nothing caught it. The insets moved to the shell,
which has no padding of its own.

jsdom applies no Tailwind, so no rendering test can see a CSS conflict.
`frontend/src/__tests__/mobile.test.js` reads the source instead: it fails
the build if a safe-area utility ever lands on an element that also sets
that padding, if a `vh` unit returns, if a control hides behind hover
alone, if an input drops below 16px, or if a dialog stays centred on a
phone. It found a live second instance of the same bug the day it was
written. Sixteen deliberate mutations, sixteen caught.

**Liquid Glass stays out**, per the withdrawal above.

The manifest and icons are built, so **39** inherits them.

### What came back from the phone, 2026-12-16

Shipped, then used on a real iPhone, which found what an emulated 375px
viewport had not: **the screens I changed were verified and the rest of
the app was not.** Seven faults, two of them mine from this phase.

- **Playing a track hid every way out.** The soundtrack bar was `fixed
  bottom-0` at `z-[999]` — exactly where the tab bar is. It now stacks
  above the bar at `z-30`, under the dialogs. This was also what made
  Profile look like it would not scroll.
- **Notes could not be opened.** Two panes side by side need two panes'
  worth of width; the 320px list took the screen and the editor sat off
  the right edge, so tapping a note highlighted it and nothing happened.
  One pane at a time below `sm`, with a way back.
- **Habits opened on an empty form.** Stacked, the "New ritual" panel came
  before the habits, so the screen for keeping habits showed a form and
  made you scroll past all of it. Reversed below `lg`.
- **The habit card collapsed.** Its text column had `min-w-0` and no
  `flex-1`, so the buttons took what they liked and the text wrapped one
  word per line, with CHECK IN landing on the title.
- **Mission cards became slabs — mine.** Moving the actions to their own
  row stopped the title wrapping and cost a row; with the time chips on a
  third row, every card was four rows of chrome around one line. Chips and
  actions now share a row, rendered ONCE and lifted to the card's
  top-right on a desktop. Two copies had broken eleven tests and would
  have had a screen reader announce every action twice.
- **The Lists rail cost 240px** before the first mission, on the screen
  whose job is showing missions. It folds to one row saying where you are.
- **The calendar was unreadable.** Seven columns on 375px gives each day
  45px, so every title rendered as "n…". Eight view options ran off the
  strip, and the three past "3 weeks" — Month, Year, **Agenda** — could
  not be reached. A phone now starts on the agenda, which answers the
  question a phone is asking; every other view is one tap away.
- Money's figures no longer collide: real seven-figure amounts wrapped
  mid-number, which is the one thing a number must never do.

The Picker is clamped to the viewport as well. It took its width and
position from its trigger, which is only safe while the trigger is inside
the screen.

`mobile.test.js` grew the rules these imply: nothing permanent may sit at
the bottom edge or outrank the overlays, habits come before the form, and
Notes shows one pane at a time. **Twenty mutations, twenty caught** — one
survived first time because the Notes check matched the editor pane
instead of the list.

**Still open, and not a bug:** the Money and Stats screens work on a phone
now but still look like a desktop app shrunk down. That is **39**, and it
is the next thing worth doing.

---

### Order worth building it in

**Superseded by *The queue* at the top of this file, which carries the whole
order across every track.** Nothing below changed — the finance phases keep
exactly this sequence inside it; the queue only says where the Alfred and
surface work falls around them, and takes the queue-jump this section already
allowed for 27.

26 is done. The owner confirmed the order on 2026-11-21:
**28 (import) → 31 (Stats) → 20 (receipts) → 29 (budgets)**, with 27 free to
jump the queue if logging by chat is wanted before logging by form.

28 goes first because nothing after it is *true* until the real months are
loaded — the pie and the budget are demos until then. 37 waits for 20 and 27,
since it needs both a place to keep the image and the tools to write the row.
32 must precede 33 and 35, which are both arithmetic on the projection.

---

## 38 — What Alfred cannot operate yet — **done** (2026-11-28)

All six parts shipped across four commits on 2026-11-28 and the row above was
never ticked; found still marked open on 2026-12-19 and corrected after
checking each sub-phase against the live registry rather than the history.

One deliberate departure from the spec below: **there is no `get_sections`
tool.** `get_lists` returns each list's sections with it, because he needs
both in the same breath to file anything, and a second round trip to learn
the shape of a board he has just been told about is a round trip for nothing.
The clause's intent — that he never discovers a section by guessing its name —
holds.


Audited 2026-11-28 against the live registry: `alfred_tools.py` carries 56
tools — 20 reads, 29 writes, 7 behind the delete gate — over missions, habits,
focus, notes, calendar, countdowns, briefings, reminders, nudges and his own
memory. The holes are not where they look. He is not short of *verbs* — he is
short of **reads**, and the board has grown three areas since his tools were
last extended.

Three findings shape the order below.

**He can write fields he cannot read back.** `create_mission` and
`update_mission` accept `notes`, `location` and `subtasks`; `_mission_dict`
returns none of them. So he will put a checklist on a mission and then, asked
what is left on it, have nothing to look at — and the honesty floor leaves him
saying he cannot see it. `create_note` accepts `tags`; `_note_dict` drops them.
This is the worst class of gap in the project, because every other rule tells
him to fetch fresh and he physically cannot.

**The newest surfaces have no tool at all.** The finance track (phase 26) is
invisible to him, which phases **27**, **36** and **37** already cover — nothing
about money is planned here, and the order in those phases stands. But the
habit record (phase 25), the focus day strip (phase 23) and the year view all
shipped with endpoints and no tool: `GET /api/habits/{id}/history`,
`GET /api/focus/day`, `GET /api/stats/day`, `GET /api/stats/year` and
`GET /api/stats/focus/sessions` are all things the app can show and he cannot.
Rule 4 is the sting: the one source of truth about how a habit is *actually*
going is the record, and he is reasoning from a streak number instead.

**Lists and sections are half-wired.** He can create a list and a section and
file a mission into either by name, but he cannot list the sections that exist,
rename anything, recolour a list, or reorder either. He discovers sections only
by guessing a name at `_section_id_from_name`.

---

**38a — every field he can write, he can read.** `_mission_dict` gains
`notes`, `location`, `subtasks`, `focus_minutes` and `completed_focus_sessions`;
`_note_dict` gains `tags`. Add `get_mission` for one mission in full, since a
board with four hundred rows should not have to come back whole to answer a
question about one of them. Add `reopen_mission`: the service function has
existed since the start and no tool reaches it, so "I ticked that by mistake"
is currently something he must refuse. First, because it is the gap
that makes him look like he is lying.

**Done when** a test walks every write tool's schema, and asserts that each
field it accepts appears in the read tool for that kind — the same
generated-not-hand-written discipline as `CAPABILITY_GROUPS`, so the next field
added cannot reopen this hole. Plus a test that a reopened mission does not
re-award its points.

**38b — the record behind a habit.** `get_habit_history` over
`habit_service.history` (a month, day by day, with `before`, `rested` and
`not_due` intact) and `get_habit_rest_days`. The states must survive the trip
to him: a tool that flattens `rested` into `missed` would have him re-tell
somebody the exact thing a rest day exists to stop saying.

**Done when** he can answer "how has that habit actually been going?" from the
record rather than the streak, and a test asserts `rested`, `before` and
`not_due` days are never reported as misses.

**38c — the day and the year.** `get_focus_day` (`focus_service.day_timeline`),
`list_focus_sessions` (`/api/stats/focus/sessions`), `get_day_stats` and
`get_year_activity`. Four reads, one PR, all over services that already exist
and are already scoped by `owner_id`.

**Done when** "what did I actually do yesterday?" is answered from the timeline,
and the suggested-session-length rule still holds — these tools report the
user's own figures and no stock number enters anywhere.

**38d — lists and sections he can see and tidy.** `get_sections` (optionally for
one list), `update_list` (name, colour) and `rename_section`. `delete_list` and
`delete_section` go in `DESTRUCTIVE_TOOLS` behind the existing confirmation
gate, and their confirmation text must say what happens to the missions inside:
deleting a list sets its missions' `list_id` to NULL, which is the Inbox, not
oblivion — and the section goes with it. Reordering stays out: dragging is a
mouse gesture, and "put Health third" is not a sentence anyone says.

**Done when** he can show the shape of a board without guessing a section name,
and a test asserts the delete confirmations name the Inbox consequence and that
neither delete touches another user's rows.

**38e — what he is working with.** He sets up briefings and reminders that only
arrive over Telegram, and cannot check whether Telegram is linked — the prompt
tells him to warn about it and gives him no way to know. Add `get_setup_state`:
Telegram linked or not, their timezone and form of address, which tracks are
switched on (`finance_service.is_enabled`, tri-state), and whether a provider
key is configured. One read, no writes.

**Done when** "will that reach me?" has a true answer, and a test asserts the
tool returns no key material and no key fragment — rule 6.

**38f — the drift, both ways.** `_confirmation_template` in `alfred_agent.py`
still maps `delete_work_task` to "work task": a leftover from the track removed
on 2026-11-21 (rule 2). Dead rather than dangerous, since no such tool exists to
arm it, but it is the one place in the codebase that still believes in the work
track. The prompt's own inventory sentence — "it holds missions, habits, focus
sessions, notes, countdowns, calendar events, and logs" — omits lists, sections,
briefings and reminders, which he has had tools for since phase F.
`board_search` searches five kinds and will need a sixth when 27 lands; note it
there rather than here.

**Done when** no reference to the work track survives outside this plan's own
history, and the hand-written sentence either lists what `capability_summary`
generates or stops enumerating at all.

---

**Gaps found and deliberately left open**, so nobody closes them later thinking
they were missed:

- **No finance write path to `points` or `bat_level`, ever.** Rule 5. When 27
  gives him transaction tools they must not touch either column, and the
  existing test that asserts only mission, habit and focus write them is the
  thing that keeps 38 honest too.
- **No `reset_points` tool.** The prompt already names it as something not done
  in bat-board; it stays a Profile-page affair, as does unlinking Telegram and
  changing a password.
- **No tool resets `best_streak`.** Rule 4 says it must never be reset, and a
  tool that could would make it a matter of asking nicely.
- **Nothing in `admin.py` becomes a tool.** Disabling and deleting other users
  is an operator action, and giving an LLM a path to it for one user's
  convenience is not a trade worth making.
- **Deletes stay behind the gate and stay one-per-call.** The gate is
  deterministic and holds one pending action per user on purpose; widening it to
  "delete the lot" to save round trips would trade the only interlock there is
  for typing speed. The prompt already tells him six deletions are six calls.
- **No tool writes an activity log entry.** `POST /api/logs` exists, but the log
  is a record of what happened, and an agent that can write it can write a
  history that did not.

---


## Master plan, 2026-12-25 — phases 45 to 56

Written after using the whole app as a new account: signing up, then two
months of invented data, every screen, desktop and phone.

**The verdict.** The capability is there; the operation is not. Everything
could be done and nothing was *offered*. Home was the clearest case: three
second-hand clocks and a set of totals, and not one thing you could act on.

**What a Batcomputer would actually be like.** Not yellow, and not a costume.
Four behaviours, and they are the test for anything added from here on:

1. **It briefs you.** You sit down and it already knows what is next.
2. **It is run from one place.** You say it; you do not go looking for the
   screen that does it.
3. **The signal means something.** It is lit when something is late or due
   today, and dark otherwise. An alarm that is always on is decoration.
4. **It never bluffs.** No "ENCRYPTED", no "SYSTEM ONLINE". The theme is in
   how it behaves; a false readout is where it turns into fancy dress.

**What the walkthrough found**

| Where | What was wrong | Phase |
|---|---|---|
| Home | Nothing could be ticked, kept or added. Habits were counted as "left" on days they did not ask for anything | 45 |
| Everywhere | No search, no shortcut, no way to add a thing without finding its screen first | 46 |
| Everywhere | A reload lost your place and went home; Back left the app | 47 |
| Missions | 13 missions rendered 156 buttons | 48 |
| Missions | List names cut to "Univers" beside empty space | 48 |
| Shell, sign-in | Readouts that were never true | 49 |
| Habits | A three-times-a-week habit was labelled "once a week" | 49 |
| Boot | One failed request of three replaced the whole app with an error wall | 50 |
| Phone | Eight tabs in 375px, and home reachable only by knowing the wordmark is a button | 45 |
| Local setup | Parallel requests shared one SQLite connection and corrupted each other. Production is on Postgres and was never affected | 50 |
| Focus | The four clock faces are labelled N, F, B, M | 51 |
| Habits | The form for making a habit takes a third of the screen permanently | 51 |

**45 — The brief.** Home becomes a list of what is asking for you now: late,
due today, habits still to keep, with the control for each on its row, and an
undo. Beside it, today's events and your countdowns in days. The signal is lit
or dark by rule 3. *Done when* a normal day can be run without leaving home.

**46 — One line runs everything.** Ctrl/Cmd+K, `/`, or the button in the
header. It finds missions, habits, notes and library items, goes to any
screen, adds a mission with a date said in words, and hands the rest to
Alfred. Words are only read as a date at the END of the line, and what was
understood is shown before anything is saved.

**47 — Places have addresses.** A hash per screen. Never lets Back walk out
of a running focus session — including one opened straight from its address,
where there is nothing of ours behind it to go back to.

**48 — Quiet rows.** Complete, focus and edit stay on the row; the rest is
one tap further. Nothing removed. Alfred's floating button went to the header
for the same reason: wherever it was pinned, it covered a control.

**49 — Nothing that is not true.** The false readouts go. Screens are called
what they are.

**50 — One failed request is not a dead app.** What loaded is shown; what did
not is named, with a retry.

**51 — Quiet habits, named faces.** Phase 48 applied to habits: the row says
what is asked and how far along it is, the form opens when asked for, and the
clock faces get their names. An end date can now be taken off as well as
set; clearing it used to be ignored without a word.

**52 — The signal.** Web push to the installed app, for the reminders and
briefings that today only Telegram can deliver. Goes through the existing
nudge budget and quiet hours; no new kinds of message. Needs a VAPID key pair
in the environment and a decision about which messages prefer which channel.

**53 — The debrief.** One screen at the end of the day: what was done, what
was left, and one tap to move each leftover to tomorrow, a day, or nowhere.
Weekly, the same over seven days. Reports the record; never grades it. A
habit promised so many times a week has not missed any particular day, so a
single day says nothing of it. "Tomorrow" is the server's, never the device's.

**54 — Offline.** The last board readable without a connection, and captures
queued until there is one. Capture only: an offline edit to money or a habit
can conflict, and a conflict there is a wrong number.

**55 — The first ten minutes.** An empty board that offers three first moves
instead of a column of zeros.

**56 — Money from the line.** An amount typed first is a spend, through
`finance_service.resolve_posting` like every other writer, shown in full
before it is saved.

**57 — Money at a glance.** Every record, category and account has a picture,
large enough to find by. One nobody chose is worked out from the name, then
from the parent, then a plain tag (`services/category_icons.py`), and is never
stored: theirs always wins. Cents are shown only when there are any, a sign
says in or out as well as the colour, and the week figures have headings.

**The order.** 45–50 together, because the brief, the line and the addresses
are one change to how the app is held. Then 51, 53, 55, 56, and 52 and 54 last,
since both add infrastructure.

## Before phase 0 — the Alfred build (2026-10, absorbed from ROADMAP.md)

All done. Kept because the constraints below still bind, not for the
history.

| What | Status |
|---|---|
| Telegram link + webhook, Alfred tool-calling, multi-provider, BYOK, self-managed memory | done |
| Security/points audit, multi-user, per-user timezone and form of address | done |
| Focus session `mode` column and "by mode" stats | done (migration 013) |
| Telegram voice messages | done |
| Image understanding (Telegram photos) | done |
| Focus-week chart and daily-brief card images | done |
| Image *generation* | deferred — chart visuals cover the stated use cases; AI-generated images only via a BYOK key |
| Daily briefings and reminders | done (migration 014) |

### Constraints from that work that still apply

- **Capability flags live in `services/llm_providers/capabilities.py`**:
  `supports_audio_input`, `supports_vision_input`,
  `supports_image_generation`. Reuse them rather than inventing new names.
- **One worker in production** (`WEB_CONCURRENCY`, default 1) — but every
  periodic design must still be safe at any worker count: DB-backed
  counters, unique constraints, and a cron endpoint instead of an
  in-process scheduler. They are correct at one worker and allow scaling.
- **Timezones** come from `bat_account.timezone`, never a per-feature
  default, and never a hard-coded city.
- **Form of address** is `bat_account.alfred_address`, falling back to the
  username. Never a hard-coded name.
- **Failed turns** (a transcript or image that could not be processed) are
  kept out of the model's context, like any other failed turn —
  `FAILED_TURN_REPLIES` in `alfred_agent.py`.

### Scheduling, for the operator

`POST /api/internal/cron/tick` is pinged every minute by an external cron
and guarded by `X-Cron-Secret` (compared with `secrets.compare_digest`).
`services/scheduler.py` fires each due item **at most once per local day**,
inside a 3-hour window, in each user's own timezone; the two insert-first
logs (`bat_briefing_log`, `bat_reminder_log`) are what make it
exactly-once. The Railway cron setup steps are in the README.

---

## 42 — A day you did and forgot to tap ✅ done 2026-12-06

He read four pages yesterday and again today, tapped today, and the calendar
said he had missed yesterday. Nothing he could do about it: the only witness
to yesterday was an app that was wrong, with no way in to say so.

Shipped: tap a past day in the habit month grid to check in, tap a done day
to take it back, tomorrow refused. The streak is a cache of the completions,
so anything that edits the past replays the run from the record rather than
nudging the number — the live check-in path, which walks forward one
occasion at a time, is untouched. `best_streak` is raised and never lowered.
Back-dating earns the flat reward; taking it back returns it; points never
go below zero.

---

## 43 — A better model behind Alfred

Alfred runs on **`gemini-3.1-flash-lite`**, the smallest tier Google sells.
Two of the mistakes in the 6 December conversation were careless-reading
errors — a coat filed under Food — and a larger model makes fewer of those.
The rest were the tools' fault and were fixed in their own change: no tier
would have stopped him reading out an unlabelled integer that the tool
offered as the only number in the response. **The tier raises the floor; the
tools set the ceiling.** This phase is worth doing, and worth doing after
the tool work rather than instead of it.

### What this does NOT need

A **Gemini / Google AI Pro subscription, student offer included, does not
come with API access.** Checked 2026-12-06: the plan's raised limits apply
inside the Gemini app and the AI Studio web interface, and Google bills and
manages direct API use separately. Buying the subscription would improve the
chat on google.com and change nothing at all about Alfred, who reaches the
API with a key. The route to a better model here is **paid API billing on
the AI Studio project**, which is a different purchase.

### The work, in order — and the order is the point

The owner's standing rule, and it is a good one: **pair it first, then move.**
Changing `model_name` in Profile is one field and takes a second, which is
exactly what makes it dangerous.

1. **Add the capability row before anything else.**
   `services/llm_providers/capabilities.py` keys on `(provider, model)` and
   an unknown pair falls to `SAFE_DEFAULT`, which is every capability
   `False`. Tool calling survives — it is sent regardless — but **photo
   reading and voice notes would stop working silently**, with no error and
   nothing in the log. Verify each flag against Google's own model page, not
   from memory: a wrong `True` makes Alfred promise what the model cannot do.
2. **Then switch the model in Profile**, and check in this order: a plain
   question, a question that needs a tool, a photo, a voice note.
3. **Drop the temperature.** `services/llm_providers/gemini.py` hard-codes
   `0.7` for chat. For a butler reading a ledger back, lower is better — the
   figure should be the one in the row, not a plausible neighbour. This is
   code, not settings, and worth doing in the same change.
4. **Re-run the Alfred money conversation** from the 6 December screenshots
   as an acceptance check: the month's total, today's expenses, "for what",
   and logging an expense with a category. Every one of those was wrong once.

### Worth taking while in there

`supports_search_grounding` is declared `True` for the Gemini model and is
**never wired into the call**. A capability already paid for and unused.
Out of scope for the switch itself; its own small change.


## 44 — The library: finite things you are working through ✅ done 2026-12-22

A habit answers "did I do it today". It cannot answer "how much of *this* is
left". Those are different questions, which is why the count does not live on
the habit and why a material is not a habit with a target.

A **material** is something finite: a book in pages, a course in videos,
training in labs, a hundred CTFs in challenges. `kind` and `unit` are free
text on purpose — a column that must be migrated before somebody can track a
new kind of thing is a column that decides what they are allowed to learn.

**Progress is derived, never stored**, like the ledger's balances. It is the
opening figure plus every habit amount that says it went toward this material.

**The attribution is on the amount row**, written when it is logged and never
changed. A date cursor was tried first and is wrong: it cannot tell "before
the link" from "after it" within a single day, so unlinking and relinking
counted the same pages twice. The row knowing its own destination makes that
impossible — and makes unlinking lose nothing, because the rows keep pointing
where they always did.

The rules, all the owner's own and all enforced by a test that fails without
them:

- **A material moves ONLY through its habit.** There is no way to type a
  number into a book. A second input would let the two disagree, and then
  neither is true.
- **Overshoot counts.** Five pages against a two-page goal is five pages, and
  amounts keep adding after the goal is met. `percent` stops at 100 because a
  book that is 110% read is a sentence with no meaning; `done` keeps the real
  figure.
- **A linked habit cannot be deleted.** Unlink first. Deleting it would take
  its amount rows — and their attribution — with it.
- **Deleting a habit banks what it contributed** into `carried_milli` first,
  grouped by material, since a habit may have worked through several in turn.
  This is the only place that figure is ever written.
- **Deleting a material keeps the days somebody worked on it.** The habit's
  record of having read is not the book's to take away (`ON DELETE SET NULL`).
- **A finished material stays in the library** and takes no new habit.
  Finishing is the end of the work, not the start of more of it.
- **Only a quantified habit counting the same unit may link**, one to one in
  both directions.
- **An unknown length is a real answer.** No total means no percentage and no
  remaining, rather than a percentage of a guess.
- **The library writes no points.** Rule 5 holds: three services, and this is
  not a fourth. The habit already paid for the reading; paying again for the
  pages would pay twice for one act and quietly reward picking short books.

Found while building, both by a test rather than after: the relink
double-count above, and that the web API's habit-delete endpoint deleted the
row inline instead of calling the service — so every rule the service enforced
applied to Alfred and not to the app. That endpoint now goes through the
service.

Alfred reads both ends: a habit says what it is working through, a material
says which habit moves it. `delete_material` is behind the confirmation gate
with the title guard, like every other delete.

Migration 044, additive and reversible. Cover pictures reuse the attachment
store; a material whose cover fails to upload is still a material, because the
record must never depend on a bucket being configured.

---

## 58 — Alfred worth reading *(done, 2026-12-31)*

He had become noise. The reasons are in `reports/Making Alfred worth reading.md`;
the short version is that he wrote too much, decided too little, and could say
something was done when it was not.

- **Unasked messages are written by code.** The brief names what is late and
  due, numbered, with a button for each. Three headlines at most. One check-in a
  day, only for something the brief did not already cover.
- **Buttons instead of questions.** Done, tomorrow, drop, tick, Yes/Keep on a
  delete, "In an hour" on a reminder, "Try again" when the provider was down.
  Whatever a tap changed, the same button undoes.
- **He may act alone, if told to.** `alfred_acts`, off by default: up to two
  small late missions a day, always told, always undoable. Migration 045.
- **He sees the board before he answers** (`alfred_snapshot`), counted by code.
- **A claim is checked against what ran** (`alfred_reply`). Saying "done" with no
  change behind it goes back to him once.
- **Bigger jobs fit.** 60 changes a turn instead of 8, and what did not fit is
  said. A weekly event covers every week up to its end date.
- **Instructions cut by about half**, with a test on the size.
- **Web search** where the person's own Gemini key allows it. It is a separate
  request that carries only the query. A key without it is tried once and then
  left alone for six hours.

Not done: search for the other providers, and undo for things he created (that
is the delete button's job).

---

## 59 — Alfred does the work *(done, 2026-12-31)*

Phase 58 made him pleasant to read. He still only looked after the list. Now
something on it can be handed to him: research, a comparison, a draft, a study
sheet, practice questions, a plan.

- **Handing over:** ask in chat, "Let Alfred do it" on a mission, or "Alfred,
  you do it" in Telegram on one that keeps being put off. Any mission may be
  handed over. If it needs hands or a phone call he says so.
- **Coming back:** a note in the "From Alfred" category, a message in Telegram,
  and a card on Home. "Make it shorter" does it again and keeps the old version.
  If he needs one fact he asks one question, answerable in both places.
- **Regular work:** "every Sunday at 19:00 plan my week". Stopped in Profile.
- **Overnight:** `alfred_overnight`, off by default. One mission a night, only
  writing, research or planning, told in the morning brief. Nothing suitable
  means no message.
- **How it runs:** a row in `bat_alfred_jobs`, claimed with one conditional
  UPDATE after the tick has answered. A provider failure is retried three times,
  a job cut off by a deploy is picked up again, and work the clock starts has a
  unique key so two ticks cannot start it twice. 12 a day, 2 on the free tier.
- **What he may touch** is a list in code: reading the board without money, and
  web search. Nothing he reads can make him change, send or delete anything.

Migration 046, additive and reversible.

Not done: files as results, and reading a page the person links to.
