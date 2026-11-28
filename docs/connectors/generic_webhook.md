# GenericWebhook connector (source)

**Status: experimental.** It passes the contract tests against fixtures. It has not been
confirmed against a real endpoint. Change the status only after a real run.

## What it does

It reads form submissions from any HTTP address that lists them as JSON, for example a
form tool's export address or a webhook collector you run. It polls; nothing is pushed to
it. To have a tool push leads to Dexraflow instead, use the built-in `webhook` source.

The endpoint must answer this request:

```text
GET <GENERIC_WEBHOOK_URL>?since=<ISO 8601>&until=<ISO 8601>[&cursor=<text>]
Authorization: Bearer <GENERIC_WEBHOOK_API_TOKEN>
```

with this shape:

```json
{"items": [{"email": "ada.example@example.com", "submitted_at": "2026-11-24T09:15:00Z",
            "source": "Example form: demo request", "fields": {"company": "Example Co"}}],
 "next_cursor": null}
```

`submitted_at` is ISO 8601 text (no offset means UTC) or a Unix time in seconds or
milliseconds. A row with no email or no readable time is skipped. Paging follows
`next_cursor` until it is empty.

## What it supports and what it does not

| Feature | Supported |
|---|---|
| Read submissions from one JSON address, with cursor paging | Yes |
| Times as ISO 8601 text or Unix seconds or milliseconds | Yes |
| Retry on a rate limit or a temporary failure, with a 30 second timeout | Yes |
| More than one address | No |
| Any answer shape other than the one above | No |
| Writing anything | No. A source never writes. |

## What it promises

See [docs/promises.md](../promises.md).

| Promise | What goes in | What should come out | Window | Fuzzy |
|---|---|---|---|---|
| `form_to_contact` | The endpoint lists a submission | A contact exists for that email in the connected CRM | 15 minutes | No |

## Permissions it needs

| Use | Permission |
|---|---|
| Reading | A token that can read submissions, and nothing else |
| Writing | None. A source never writes. |

There is no vendor: the request and answer above are this connector's own definition.

## Settings

| Variable | What it is |
|---|---|
| `GENERIC_WEBHOOK_URL` | The address that lists submissions |
| `GENERIC_WEBHOOK_API_TOKEN` | A read-only token, sent as a Bearer header |

Switch it on with `sources: [generic_webhook]` in `rules.yaml`.

## Try it on a test endpoint, never on production

1. Point `GENERIC_WEBHOOK_URL` at a test endpoint that holds made-up submissions.
2. Run `dexraflow run --dry-run` and compare the report with what the endpoint holds.

## Checked

- [x] `dexraflow connector check generic_webhook` passes (8 of 8, 28 November 2026)
- [ ] A real run against a live endpoint worked, on (date), by (who)
