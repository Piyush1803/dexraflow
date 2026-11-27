# HubSpot connector (crm)

**Status: official.** Maintained in this repository.

## What it supports

| Feature | Supported | Needs the scope |
|---|---|---|
| Read contacts created in the period | Yes | `crm.objects.contacts.read` |
| Read owners (your reps' names) | Yes | `crm.objects.owners.read` |
| Read logged calls and meetings as replies | Yes | `crm.objects.contacts.read` |
| Read logged emails as replies | Yes | `sales-email-read` |
| Create a missing contact | Yes, off by default | `crm.objects.contacts.write` |
| Assign or change an owner | Yes, off by default | `crm.objects.contacts.write` |
| Create a reminder task | Yes, off by default | `crm.objects.contacts.write` |

## What it does not support

- Replies made outside HubSpot and never logged there. They look like no reply.
- Form fills HubSpot filed as spam. HubSpot's API does not return them.
- Creating or changing workflows, properties or settings. It never touches them.
- Companies, deals and tickets.
- Checking for an existing reminder task before creating one. After an interrupted run a
  task is therefore never created again without `dexraflow apply <id> --force`.

## Settings

| Variable | What it is |
|---|---|
| `HUBSPOT_ACCESS_TOKEN` | The key of your HubSpot app |
| `HUBSPOT_PORTAL_ID` | Your HubSpot account id |
| `ALLOWED_WRITE_PORTALS` | Account ids Dexraflow may change. Empty means none. |
| `HUBSPOT_APP_DOMAIN` | Optional, for record links. Default `app.hubspot.com`. |

## How it behaves when something fails

- Every call has a 30 second timeout.
- A rate limit or a temporary failure is retried up to four times, waiting as long as
  HubSpot's `Retry-After` header says, or 1, 2 and 4 seconds without one.
- A call that creates a record is repeated only when HubSpot clearly did not act on it.
- `dexraflow doctor` checks the key, the account it belongs to, and each scope the
  switched-on features need. HubSpot reports scopes for private app tokens; for other keys
  the scopes are not checked and a missing one shows up as a blocked action.
