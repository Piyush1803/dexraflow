# Inbound webhook (source)

**Status: official.** Maintained in this repository.

## What it supports

| Feature | Supported |
|---|---|
| Accept a lead as JSON from any form tool or automation | Yes |
| A shared secret in the `X-Dexraflow-Secret` header | Yes, required |
| Extra values under `fields`, used when a missing contact is created | Yes, up to 20 |
| The same four checks as a HubSpot form lead | Yes |

## What it does not support

- Leads without an `email`. They are refused.
- Signed payloads from specific vendors. Only the shared secret is checked.
- Bodies over 16 KB, and unknown top-level fields. Both are refused with a clear answer.
- Running by itself. Start the endpoint with `python -m dexraflow.webhook` behind HTTPS.

## Settings

| Variable | What it is |
|---|---|
| `LEAD_WEBHOOK_SECRET` | The shared secret a sender must put in the header |
