"""Check a promise for silent breaks, from counts and times only.

Each side of a promise is a list of events: `(id, time)` pairs, where the id is the record
the event is about and the time is a timezone-aware datetime. Nothing else is read: no
names, no email addresses, no field values. No check writes anything anywhere.

Four small checks, one function each, then `check()` which runs the ones that apply:

  nothing_came_out   items went in and their window passed, and not one came out
  volume_dropped     fewer items went in on a day than usual for that weekday
  stuck              items past their window with nothing out for them (not for fuzzy promises)
  fill_rate_low      for a fuzzy promise: too small a share came out

A fuzzy promise is never judged item by item (an enrichment tool may legitimately find
nothing); it is judged on its rate, over enough items. See docs/promises.md.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Iterable

from .promises import Promise

Event = tuple[str, datetime]

EARLY = timedelta(minutes=15)       # an output may be stamped a little before its input (clocks, syncs)
MIN_DUE = 3                         # "nothing came out" needs at least this many items past their window
MIN_BASELINE_DAYS = 3               # "volume dropped" needs this many earlier same weekdays ...
MIN_BASELINE = 5                    # ... with a median of at least this many items
DROP = 0.5                          # ... and flags a day below half of that median
MIN_FOR_RATE = 20                   # a fill rate is judged over at least this many items


@dataclass(frozen=True)
class Finding:
    """One way a promise was not kept. `ids` names the items when the check is about items."""
    check: str
    promise: str
    text: str
    count: int
    ids: tuple[str, ...] = ()


def _events(items: Iterable[Event]) -> list[Event]:
    out = []
    for key, at in items:
        if not isinstance(key, str) or not isinstance(at, datetime) or at.tzinfo is None:
            raise ValueError("an event is an (id, timezone-aware time) pair")
        out.append((key, at))
    return out


def _minutes(m: int) -> str:
    return f"{m // 1440} day{'s' if m // 1440 != 1 else ''}" if m % 1440 == 0 else \
        f"{m // 60} hour{'s' if m // 60 != 1 else ''}" if m % 60 == 0 else f"{m} minutes"


def due(promise: Promise, ins: Iterable[Event], now: datetime) -> list[Event]:
    """The inputs whose window has passed."""
    window = timedelta(minutes=promise.window_minutes)
    return [(k, at) for k, at in _events(ins) if at + window <= now]


def answered(promise: Promise, ins: Iterable[Event], outs: Iterable[Event]) -> set[str]:
    """The ids of the inputs that something came out for (an output with the same id, no
    earlier than a few minutes before the input)."""
    outs_by_id: dict[str, list[datetime]] = {}
    for k, at in _events(outs):
        outs_by_id.setdefault(k, []).append(at)
    return {k for k, at in _events(ins) if any(o >= at - EARLY for o in outs_by_id.get(k, []))}


# ---------------------------------------------------------------- the four checks
def nothing_came_out(promise: Promise, ins: Iterable[Event], outs: Iterable[Event], now: datetime) -> list[Finding]:
    """Items went in and their window passed, and not one of them came out."""
    past = due(promise, ins, now)
    if len(past) < MIN_DUE or answered(promise, past, outs):
        return []
    return [Finding("nothing_came_out", promise.name,
                    f"Nothing came out: {len(past)} × {promise.goes_in.event}, and not one {promise.comes_out.event} "
                    f"within {_minutes(promise.window_minutes)}.", len(past))]


def counts_by_day(events: Iterable[Event], tz: timezone = timezone.utc) -> dict[date, int]:
    """How many events there were on each day, in the given time zone."""
    return dict(Counter(at.astimezone(tz).date() for _, at in _events(events)))


def volume_dropped(promise: Promise, counts: dict[date, int], day: date, weeks: int = 4) -> list[Finding]:
    """Fewer items went in on `day` (a finished day) than half the usual for that weekday,
    the usual being the median of the same weekday over the previous `weeks` weeks."""
    earlier = [counts.get(day - timedelta(weeks=w), 0) for w in range(1, weeks + 1)
               if any(d <= day - timedelta(weeks=w) for d in counts)]       # only weeks the history reaches
    if len(earlier) < MIN_BASELINE_DAYS:
        return []
    usual = median(earlier)
    seen = counts.get(day, 0)
    if usual < MIN_BASELINE or seen >= DROP * usual:
        return []
    return [Finding("volume_dropped", promise.name,
                    f"Volume dropped: {seen} × {promise.goes_in.event} on {day:%A %d %b}, against a usual {usual:g} "
                    f"on {day:%A}s.", seen)]


def stuck(promise: Promise, ins: Iterable[Event], outs: Iterable[Event], now: datetime) -> list[Finding]:
    """Items past their window with nothing out for them. Not for a fuzzy promise."""
    if promise.fuzzy:
        return []
    past = due(promise, ins, now)
    done = answered(promise, past, outs)
    waiting = sorted({k for k, _ in past if k not in done})
    if not waiting:
        return []
    return [Finding("stuck", promise.name,
                    f"Stuck: {len(waiting)} × {promise.goes_in.event} with no {promise.comes_out.event} "
                    f"after {_minutes(promise.window_minutes)}.", len(waiting), tuple(waiting))]


def fill_rate_low(promise: Promise, ins: Iterable[Event], outs: Iterable[Event], now: datetime) -> list[Finding]:
    """For a fuzzy promise: the share of items past their window that came out is below
    the declared minimum, over at least MIN_FOR_RATE items."""
    if not promise.fuzzy:
        return []
    past = {k for k, _ in due(promise, ins, now)}
    if len(past) < MIN_FOR_RATE:
        return []
    rate = len(answered(promise, [e for e in _events(ins) if e[0] in past], outs) & past) / len(past)
    if rate >= promise.min_rate:
        return []
    return [Finding("fill_rate_low", promise.name,
                    f"Fill rate low: {rate:.0%} of {len(past)} × {promise.goes_in.event} had a {promise.comes_out.event}, "
                    f"below the expected {promise.min_rate:.0%}.", len(past))]


def check(promise: Promise, ins: Iterable[Event], outs: Iterable[Event], now: datetime,
          counts: dict[date, int] | None = None, day: date | None = None) -> list[Finding]:
    """Every finding for this promise. An empty list means it was kept. The volume check
    runs only when the daily counts and the (finished) day to judge are given."""
    ins, outs = _events(ins), _events(outs)
    found = nothing_came_out(promise, ins, outs, now)
    if not found:                                         # "nothing came out" already says it all
        found += stuck(promise, ins, outs, now) + fill_rate_low(promise, ins, outs, now)
    if counts is not None and day is not None:
        found += volume_dropped(promise, counts, day)
    return found
