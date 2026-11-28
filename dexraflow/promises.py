"""Promises: what a connected tool says it will do, written so it can be checked.

A promise says: when *this* happens (what goes in), *that* should follow (what comes out)
within a window. Each side is a stream of `(id, time)` pairs a connector can list; the two
sides are matched by id. Nothing else is read, and nothing is written. See docs/promises.md.

A connector declares its promises in a class attribute:

    class AcmeEnrichment(LeadSource):
        promises = (TYPES["contact_enriched"],)

A connector without promises works exactly as before. A promise that is not well formed is
refused when the connector class is defined, with every problem named.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterable

from .capabilities import READ_CONTACTS, READ_REPLIES, READ_SUBMISSIONS

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
MAX_WINDOW = 60 * 24 * 30            # thirty days


class PromiseError(ValueError):
    """A promise declaration is not well formed. The message names every problem."""
    code = "DX101"


@dataclass(frozen=True)
class Side:
    """One side of a promise.

    event    the event in words, as a person would say it: "form submitted"
    counted  how it is counted, in words: "submissions listed by the form tool; the id is the email"
    stream   the name of the (id, time) list a connector supplies for it: "form_submitted"
    needs    the connector capability needed to supply that list, or None
    """
    event: str
    counted: str
    stream: str
    needs: str | None = None


@dataclass(frozen=True)
class Promise:
    """name, what goes in, what should come out, the window, and whether a single miss is normal.

    fuzzy     True when a single missing output is normal (an enrichment tool may find
              nothing). A fuzzy promise is judged on a rate, never item by item.
    min_rate  for a fuzzy promise: the share of inputs that must still come out, above 0 and
              at most 1. Must be None for a promise that is not fuzzy.
    """
    name: str
    goes_in: Side
    comes_out: Side
    window_minutes: int
    fuzzy: bool = False
    min_rate: float | None = None

    @property
    def title(self) -> str:
        return self.name.replace("_", " ")

    def with_window(self, minutes: int) -> "Promise":
        return validate(replace(self, window_minutes=minutes))


# ---------------------------------------------------------------- validation
def _side_problems(side: object, which: str) -> list[str]:
    if not isinstance(side, Side):
        return [f"{which} must be a Side(event, counted, stream, needs), not {type(side).__name__}"]
    out = []
    for field in ("event", "counted"):
        value = getattr(side, field)
        if not isinstance(value, str) or len(value.strip()) < 3:
            out.append(f"{which}.{field} must say in words what it is, not {value!r}")
    if not isinstance(side.stream, str) or not NAME_RE.match(side.stream):
        out.append(f"{which}.stream must be a short name in lower case with underscores, such as form_submitted, not {side.stream!r}")
    if side.needs is not None and (not isinstance(side.needs, str) or not NAME_RE.match(side.needs)):
        out.append(f"{which}.needs must be a capability name such as read_contacts, or None, not {side.needs!r}")
    return out


def problems(p: object) -> list[str]:
    """Every reason this is not a well-formed promise. An empty list means it is one."""
    if not isinstance(p, Promise):
        return [f"a promise must be a Promise(...), not {type(p).__name__}"]
    out = []
    if not isinstance(p.name, str) or not NAME_RE.match(p.name):
        out.append(f"the name must be lower case letters, digits and underscores, such as form_to_contact, not {p.name!r}")
    out += _side_problems(p.goes_in, "goes_in") + _side_problems(p.comes_out, "comes_out")
    if isinstance(p.goes_in, Side) and isinstance(p.comes_out, Side) and p.goes_in.stream == p.comes_out.stream:
        out.append("what goes in and what comes out must be different streams")
    if isinstance(p.window_minutes, bool) or not isinstance(p.window_minutes, int) or not 1 <= p.window_minutes <= MAX_WINDOW:
        out.append(f"window_minutes must be a whole number of minutes from 1 to {MAX_WINDOW}, not {p.window_minutes!r}")
    if not isinstance(p.fuzzy, bool):
        out.append(f"fuzzy must be True or False, not {p.fuzzy!r}")
    elif p.fuzzy:
        if isinstance(p.min_rate, bool) or not isinstance(p.min_rate, (int, float)) or not 0 < p.min_rate <= 1:
            out.append(f"a fuzzy promise needs min_rate, the share that must still come out, above 0 and at most 1, not {p.min_rate!r}")
    elif p.min_rate is not None:
        out.append("min_rate is only for a fuzzy promise; set fuzzy=True or leave min_rate out")
    return out


def validate(p: Promise) -> Promise:
    found = problems(p)
    if found:
        label = getattr(p, "name", None) or "a promise"
        raise PromiseError(f"the promise {label!r} is not well formed: " + "; ".join(found) + ". See docs/promises.md.")
    return p


def validate_all(promises: Iterable[Promise], owner: str = "this connector") -> tuple[Promise, ...]:
    """Validate a connector's promises. They must be a tuple of distinct, well-formed promises."""
    if not isinstance(promises, (tuple, list)):
        raise PromiseError(f"{owner}: `promises` must be a tuple of Promise objects, not {type(promises).__name__}")
    seen = set()
    for p in promises:
        validate(p)
        if p.name in seen:
            raise PromiseError(f"{owner}: the promise {p.name!r} is declared twice")
        seen.add(p.name)
    return tuple(promises)


# ---------------------------------------------------------------- the promise types
# Reuse one of these where it fits. The HubSpot path is the first three. The others are
# here so that a new connector of that kind uses the same name and meaning; no connector in
# this repository declares them yet.
FORM_SUBMITTED = Side("form submitted", "submissions listed by the form tool; the id is the email address, lower case",
                      "form_submitted", READ_SUBMISSIONS)
CONTACT_CREATED = Side("contact created", "contacts the CRM created in the period; the id is the email address, lower case",
                       "contact_created", READ_CONTACTS)
CONTACT_CREATED_BY_ID = Side("contact created", "contacts the CRM created in the period; the id is the contact id",
                             "contact_created_by_id", READ_CONTACTS)
OWNER_ASSIGNED = Side("owner assigned", "contacts whose owner-assigned time is set; the id is the email address, lower case",
                      "owner_assigned", READ_CONTACTS)
REPLY_LOGGED = Side("reply logged", "the first email, call or meeting logged on the contact; the id is the email address",
                    "reply_logged", READ_REPLIES)

TYPES: dict[str, Promise] = {p.name: validate(p) for p in (
    Promise("form_to_contact", FORM_SUBMITTED, CONTACT_CREATED, 15),
    Promise("contact_to_owner", CONTACT_CREATED, OWNER_ASSIGNED, 30),
    Promise("owner_to_reply", OWNER_ASSIGNED, REPLY_LOGGED, 60),
    Promise("contact_enriched", CONTACT_CREATED_BY_ID,
            Side("contact enriched", "contacts the enrichment tool enriched; the id is the contact id",
                 "contact_enriched", "read_enrichments"), 1440, fuzzy=True, min_rate=0.6),
    Promise("signal_to_alert",
            Side("signal above the alert threshold", "signals the tool recorded above its own threshold; the id is the account id",
                 "signal_recorded", "read_signals"),
            Side("alert raised", "alerts delivered to a person or channel; the id is the account id", "alert_raised", "read_alerts"),
            60),
    Promise("enrolled_to_first_touch",
            Side("contact enrolled in a sequence", "enrollments; the id is the contact id", "contact_enrolled", "read_enrollments"),
            Side("first step sent", "first steps sent; the id is the contact id", "first_touch_sent", "read_sends"),
            1440, fuzzy=True, min_rate=0.9),
)}


# ---------------------------------------------------------------- what can be checked
_CRM_FAMILY = ("read_contacts", "read_owners", "read_replies", "read_deals")


def _supplies(connector: object, side: Side) -> bool:
    return side.needs is None or side.needs in (getattr(connector, "capabilities", None) or ())


def _kind(connector: object) -> str:
    mro = {c.__name__ for c in type(connector).__mro__} | {c.__name__ for c in getattr(connector, "__mro__", ())}
    return "crm" if "CRM" in mro else "source" if "LeadSource" in mro else "other"


def coverage(connectors: Iterable[object]) -> list[str]:
    """One sentence for every side of a declared promise that none of the connected
    connectors can supply: "The X connector does not expose Y, so the promise Z was not
    checked." A side that cannot be supplied is never a failure; it is only not checked.
    `connectors` may be classes or instances."""
    tools = [c for c in connectors if c is not None]
    out: list[str] = []
    for owner in tools:
        for p in getattr(owner, "promises", ()) or ():
            for side in (p.goes_in, p.comes_out):
                if any(_supplies(t, side) for t in tools):
                    continue
                expected = owner
                if side.needs in _CRM_FAMILY:                    # a CRM read: the CRM is the tool that should expose it
                    expected = next((t for t in tools if _kind(t) == "crm"), owner)
                sentence = (f"The {getattr(expected, 'name', 'connected')} connector does not expose \"{side.event}\", "
                            f"so the promise \"{p.title}\" was not checked.")
                if sentence not in out:
                    out.append(sentence)
    return out


def tool_notes(connectors: Iterable[object]) -> list[str]:
    """What each connected tool says it cannot show (its `coverage_notes`), in order, once each."""
    out: list[str] = []
    for c in connectors:
        for note in getattr(c, "coverage_notes", ()) or ():
            if note not in out:
                out.append(note)
    return out
