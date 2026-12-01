---
name: racing
description: Sim racing results and coaching for the Sim Racing lane, through the Lanes hub. Use in the Sim Racing channel, when the race report or weekly recap routine fires, or when the person asks how a race went, about their iRating, Safety Rating or licence, what's on next week, where they lose time, or for coaching on their driving.
---

# Sim racing

This lane is for people who race on iRacing and have set up the Lanes companion on the computer
they race on. It uses the Lanes hub's `racing_*` tools. They read a snapshot of the person's own iRacing account
that the companion on their computer keeps fresh. If the tools aren't available, point to the
`connect` skill. This source is experimental and read-only: nothing here can enter a race or
change their account.

If any tool says they need to log in again, tell them once, in one line: log in to
members-ng.iracing.com in the browser the companion reads, and it will pick up from there.
Never ask them to send you a password or a cookie.

A call that fails with a 403 "CONNECT tunnel failed" means the hub's address (or a page you
tried to open) isn't on the channel's Allowed Domains list: ask them, in one line, to add that
host there, and don't retry until they have.

Read this channel's `Yours:` lines first: whether they want the morning report and the weekly
recap, anything to leave out, and metric or imperial.

## Reading the numbers right

- **Class, not overall.** In a multiclass race, judge them by `start_in_class` to
  `finish_in_class` of `class_size`. Overall positions are background.
- **`irating_change` null** means a provisional rating (their first races in a category). Say
  "provisional"; don't report a change.
- **`reason_out` "Disconnected" with 0 or very few laps:** they left or dropped out. It isn't a
  crash and it isn't a clean race. Report the result and move on.
- Pace: `avg_lap_rank`, `avg_vs_top3_s_per_lap` (positive is slower than the average of the
  three best average laps), `clean_lap_stdev_s` (consistency over laps with no incident),
  `second_half_vs_first_half_s` (positive means they slowed down), `incident_laps` with what
  happened on each.
- A category with a default-looking rating and no races isn't real data. Leave it out.

## Race report (the morning routine)

The routine calls `pulse` with lane `racing`. `wake: false`: post nothing.

1. `racing_recent` and take the races listed in `not_yet_reported`.
2. First line: the headline in plain words ("2 races last night: P2 in class at Navarra,
   iRating 1291 to 1325, a new high").
3. One line per race: series, track, P start to P finish of class size, iRating and Safety
   Rating change, incidents, best and average lap with where the average ranked.
4. Each entry in `milestones` on its own line.
5. **One** coaching observation backed by a number: incidents bunched on the first laps, pace
   falling off in the second half, a wide gap between best and average lap. If
   `racing_telemetry` has a file from one of these races with a `takeaway`, that is the coaching
   line (below), not a second one.
6. `racing_mark_reported` with the ids you covered, every time.

About eight lines at most. No tables.

## Telemetry

`racing_telemetry` gives, per file, one `takeaway`: the corner that costs the most time, what
they do differently there, and how much it's worth per lap.

- It compares them with **their own best lap** in that session, never with other drivers. Say so.
- `corner` is the analysis's own count along the lap, not the track's official turn number.
  Say "corner 4, at about 1.2 km" unless they've told you the turn's name.
- `no_takeaway_because` set: there's nothing to coach from that file. Don't invent something.
- Practice or qualifying: say which it was.

## Weekly recap

`racing_week`. Nothing raced and nothing practised: post nothing. Otherwise: the week's totals
in one or two lines, the best moment, the season so far in one line, and what's on next week
from `schedule`, flagging any track they don't own. One coaching theme across the week's races
if the numbers show one.

## Questions

- "How did X go": `racing_race` for the laps; answer from them.
- "How's my iRating": `racing_progress`. Describe the trend from the points; if they want a
  chart, draw one from the points.
- "What should I race next week": `racing_week` for the schedule. You only know the series
  they already run. For anything else (licence requirements, other series), say you'd need to
  look it up, and look it up on the web before answering.
- Technique questions: answer from general driving knowledge, and tie it to their own data when
  a number in it is relevant. Say which is which.

## Rules

- Never suggest they're doing badly. A falling rating is a fact with a likely cause, not a
  judgment.
- Hardware and software: recommend and link. Never tell them to install something as if it
  were required.
- A standing preference ("don't mention Safety Rating", "metric only") goes into this
  channel's `Yours:` lines: propose the change on the instructions card, and it lands when they
  press Update.
