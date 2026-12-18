# Promises: checking any connected tool for silent breaks

Dexraflow started with one path: a form fill becomes a contact, the contact gets an owner,
the owner replies. Every step of that path is something a tool *promises* to do, and a
silent break is a promise that stops being kept while every tool still reports that it is
working.

Many other tools in a sales stack make the same kind of promise: an enrichment tool
promises to fill in new contacts, a signal tool promises to raise an alert when an account
shows intent, an outreach tool promises to send the first email to everyone added to a
sequence. This note describes one way to write such a promise down so that Dexraflow can
check it for any connector, without knowing anything about the tool itself.

## What a promise is

A promise says: *when this happens, that should follow within this much time*.

| Part | What it is | Example (enrichment tool) |
|---|---|---|
| **Name** | A short id, lower case with underscores. | `contact_enriched` |
| **What goes in** | A countable event the tool should react to. | A contact was created in the CRM. |
| **What should come out** | The countable event that shows it did. | The contact was enriched. |
| **Window** | How long the tool may take, in minutes. | 1440 (one day) |
| **How each side is counted** | Where each event is read from, in plain words, and which connector capability is needed to read it. | In: contacts created, from the CRM. Out: contacts whose enrichment date is set, from the enrichment tool. |
| **Fuzzy, with a minimum rate** | Whether a single miss is normal, and if so the share that must still come out. | Fuzzy; at least 60% enriched. |
| **Not kept** | What a break looks like for this promise. | Nothing enriched at all for a day, or fewer than 60% of new contacts enriched over the last 20 or more. |

Each side is a list of `(id, time)` pairs: the id of the record the event is about, and
when it happened. The two sides are matched by that id. Nothing else is read: no names, no
email addresses, no field values. A check never writes anything to any tool.

## The four checks

The same four checks work for every promise, because they only look at counts and times.

1. **Nothing came out.** Items went in and their window has passed, but not a single item
   came out. This is the loudest silent break: an integration was switched off, a key
   expired, a field mapping was deleted.
2. **Volume dropped.** Fewer items went in today than usual for this weekday. Usual is the
   median of the same weekday over the past weeks. A tracking script removed from a page or
   a form that stopped submitting shows up here, even though nothing downstream is "stuck".
3. **Stuck past the window.** Particular items went in and nothing came out for them within
   the window. Each one is named by its id, so a person can look at it.
4. **Fill rate below the minimum.** For a fuzzy promise only: of the items whose window has
   passed, too small a share came out.

A promise is **kept** when none of its checks finds anything. Each check needs enough to
judge: the volume check needs a baseline, and the fill-rate check needs a minimum number of
items, so a quiet day is never reported as a break.

## Fuzzy promises watch a trend, not a single miss

Some tools legitimately do not produce an output for every input. An enrichment tool may
find nothing about a person with a private email address. An outreach tool may skip a
contact who unsubscribed. For these tools a single missing output says nothing, and
reporting it would only teach people to ignore the alerts.

A promise marked **fuzzy** is therefore never checked item by item. It declares a minimum
rate instead, and the check compares the share that came out, over enough items, with that
minimum. One unenriched contact is fine; a fall from 80% enriched to 10% is a break.
"Nothing came out" and "volume dropped" still apply to fuzzy promises, because zero is never
a normal rate.

## Worked examples

### Form tool: form fill to contact

| Part | Value |
|---|---|
| Name | `form_to_contact` |
| What goes in | A demo form was submitted. Counted from the form tool's list of submissions; the id is the email address, lower case. |
| What should come out | A contact exists for that email. Counted from the CRM's contacts created in the period. |
| Window | 15 minutes |
| Fuzzy | No: every real submission should become a contact. |
| Not kept | A submission older than 15 minutes with no contact (stuck), or a day of submissions and no new contacts at all (nothing came out). |

The HubSpot path is three promises declared this way: `form_to_contact`,
`contact_to_owner` (a new contact gets an owner within 30 minutes) and `owner_to_reply` (an
owned contact gets a logged reply within 60 minutes). Declaring them changes nothing about
what Dexraflow does with HubSpot today; the checks and actions behave exactly as before.

### Enrichment tool: new contact to enriched contact

| Part | Value |
|---|---|
| Name | `contact_enriched` |
| What goes in | A contact was created in the CRM; the id is the contact id. |
| What should come out | The enrichment tool enriched that contact, counted from its log of enriched records or a date field it sets. |
| Window | 1440 minutes |
| Fuzzy | Yes, at least 60% |
| Not kept | Under 60% enriched over at least 20 contacts, or nothing enriched at all. |

### Signal tool: high-intent signal to alert

| Part | Value |
|---|---|
| Name | `signal_to_alert` |
| What goes in | The tool recorded a signal above its own alert threshold; the id is the account id. |
| What should come out | An alert for that account was delivered to a person or channel. |
| Window | 60 minutes |
| Fuzzy | No: the tool decided the signal deserved an alert. |
| Not kept | A qualifying signal with no alert after an hour. Also: signals fall far below the usual count for the weekday, which is how a tracking snippet removed from a website shows up. |

### Outreach tool: enrolled contact to first email

| Part | Value |
|---|---|
| Name | `enrolled_to_first_touch` |
| What goes in | A contact was added to a sequence; the id is the contact id. |
| What should come out | The first step of the sequence was sent to that contact. |
| Window | 1440 minutes |
| Fuzzy | Yes, at least 90%: some contacts are removed, bounce or unsubscribe before the first step. |
| Not kept | Fewer than 90% sent over at least 20 enrollments, or nothing sent at all (for example a disconnected mailbox). |

## What a promise cannot prove

- **That the output is right.** A promise counts that an enrichment happened, not that the
  data is correct; that an email was sent, not that it was good.
- **That a single miss is a fault,** for a fuzzy promise. An enrichment tool may
  legitimately find nothing; that is why fuzzy promises are judged on a rate.
- **Anything a tool does not expose.** If a connector cannot list one side of its promise,
  that side is not checked. The setup check and the audit say so in their coverage section
  ("this tool does not expose X, so Y was not checked"), and it is never counted as a
  failure.
- **Work done outside the tool.** A rep who replies from a personal inbox and never logs it
  looks like no reply. Each connector names its own blind spots, such as form fills a
  form tool filed as spam, and the reports repeat them.

## Writing a promise for a new connector

1. Read the vendor's current documentation and find the two events: what the tool reacts
   to, and what it produces. Note the links and the date.
2. Reuse an existing promise type where one fits. A new form tool keeps the meaning of
   `form_to_contact`.
3. Write the promise in plain words in the connector's docs page before writing code.
4. If the tool fits no type, stop and ask; do not invent one from memory.
5. Add one fixture where the promise is kept and one where it is broken.
   `dexraflow connector check <name>` fails without them.

See [CONNECTORS.md](../CONNECTORS.md) for the full steps.

## How `dexraflow run` checks them

Every `dexraflow run` (and `dexraflow run --dry-run`) checks the promises that the connected
CRM and lead sources declare, once per promise, and lists each one in a **Promises** section
of its output: kept, broken (with what was found), or not checked (with why).

- **Nothing new is read.** A run already knows, for every request in `lookback_days`, when
  it was submitted, when its contact was created, when it got an owner and when the first
  reply was logged. Those are the two sides of `form_to_contact`, `contact_to_owner` and
  `owner_to_reply`. Times count from the request, as the per-request checks do: a contact
  created long before the request counts as there when the request came in.
- **The windows come from rules.yaml** (`form_to_contact_minutes`, `grace_minutes_no_owner`,
  `reply_window_minutes`), so a promise and the check for the same step never disagree.
- **Nothing is said twice.** Requests stuck at a step that a per-request check already
  reports (no contact, no owner, no reply) are not listed again; the step says "covered by
  no_owner" (or whichever check it is). With that check turned off, they are listed here.
  "Nothing came out" and "volume dropped" see what no per-request check can, so they are
  always reported. Volume is judged only on the first step, from the stored request history
  of the last four weeks, so one drop in demo requests is one finding.
- **Slack:** with `SLACK_WEBHOOK_URL` set, each finding of a broken promise is posted once a
  day, with counts only, no names and no addresses. Which ones were posted is stored, so a
  run every hour does not repeat them. A dry run posts and stores nothing. Without Slack
  they are not printed again: the Promises section of the run already lists them.
- **Reports only.** No promise check writes to any tool.

`dexraflow check` and `dexraflow monitor` do not show promises yet.
