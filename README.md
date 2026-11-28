Catch and fix the demo requests nobody answered. Then improve your setup by asking in plain words.

Works with HubSpot and Slack today. Built by Dexraflow.

<!-- Demo GIF placeholder. Record it with scripts/record-demo.sh, save it as docs/demo.gif, then uncomment:
![dexraflow demo](docs/demo.gif)
-->

# Dexraflow

## Why

- Someone fills in your demo form, and then nothing happens: no contact, no owner, or no reply.
- It is common. In Clay's September 2026 test of 6,346 demo forms, about two-thirds of companies never replied ([source](https://www.clay.com/blog/claygent-experiment-speed-to-lead)).
- Nobody sees it, because every tool involved reports that it is working.

Dexraflow follows each demo request from the form to the rep's reply and acts when it gets stuck.

## Try it in one minute

No accounts and no keys. The demo runs on built-in made-up data.

```bash
pip install git+https://github.com/dexraflow/dexraflow.git
```

```bash
dexraflow demo
```

You will see five demo requests, four of them stuck in different places, and what Dexraflow does about each.
`dexraflow demo --short` shows only the first three steps: report, act, approve and undo.

## Run it on your HubSpot

1. Create a HubSpot private app (or service key) with these scopes.

   | Use | Scopes |
   |---|---|
   | Read-only (`run` reports, `scorecard`, `suggest`) | `crm.objects.contacts.read`, `crm.objects.owners.read`, `forms` |
   | Optional, to read the details of logged emails | `sales-email-read` |
   | Optional, for the look-back audit to see which lost requests became deals | `crm.objects.deals.read` |
   | Writes (assign an owner, create a missing contact, create a task) | `crm.objects.contacts.write` |

   Scope names are from HubSpot's API reference, checked on 24 November 2026. Tasks have no
   scope of their own; HubSpot lists `crm.objects.contacts.write` for creating one.

2. Copy the settings file and fill it in.

   ```bash
   cp .env.example .env
   ```

   Set `HUBSPOT_ACCESS_TOKEN` and `HUBSPOT_PORTAL_ID`. Leave `ALLOWED_WRITE_PORTALS` empty for now.

3. Copy `rules.yaml` from this repository and put your demo form's id under `hubspot_form_ids`.

4. Check the setup. This is read-only: it creates, changes and sends nothing.

   ```bash
   dexraflow doctor
   ```

   Each line says pass, warn or fail, with the cause and the fix. It checks your settings,
   the key, each scope your rules need, Slack, storage and the clock.

5. Run it. Nothing is changed: every rule starts off.

   ```bash
   dexraflow run
   ```

6. When the report looks right, add your portal id to `ALLOWED_WRITE_PORTALS`, list your reps
   under `rotation_owner_ids`, and turn rules on in `rules.yaml` (`suggest` or `auto`).
   Then run `dexraflow run` every hour, for example from cron.

Add `SLACK_WEBHOOK_URL` to get messages in Slack. Without it they are printed to the terminal.

## The four checks

| A demo request is stuck when | Dexraflow's action | Rule in `rules.yaml` | Undo |
|---|---|---|---|
| The form was filled in and there is no contact after 15 minutes | Creates the contact from the form fields | `create_contact` | No |
| The contact has no owner after 30 minutes | Assigns the next rep in your rotation | `assign_owner` | Yes |
| There is no logged reply after 60 minutes | Reminds the owner and creates a task for them | `remind_owner` | No |
| There is still no logged reply after 120 minutes | Tells the manager and reassigns to the next rep | `escalate` | Yes |

The times are yours to change. A reply is an email, call or meeting logged on the contact.

### Commands

```bash
dexraflow run              # follow demo requests and act on the stuck ones
dexraflow run --dry-run    # report only: change, log and post nothing
dexraflow apply <id>       # do a suggested action
dexraflow undo <id>        # put back the previous owner
dexraflow scorecard        # requests, time to owner, time to reply, what was caught
dexraflow audit            # look back 90 days: what was lost before Dexraflow (read-only)
dexraflow suggest          # rule changes proposed from your history (no AI)
dexraflow ask "remind reps after 30 minutes, not 60"
dexraflow connector list   # connectors and their status
dexraflow doctor           # check the setup; read-only
dexraflow report-bug       # a summary that is safe to paste into an issue
```

Something went wrong? Every error has a code, a likely cause and a next step. Look the code
up in [TROUBLESHOOTING.md](TROUBLESHOOTING.md), or add `--debug` to the command.

`suggest` and `ask` both show the exact change to `rules.yaml` first, record it, and can undo
it (`dexraflow suggest undo`, `dexraflow ask undo`). `ask` needs `pip install "dexraflow[ai]"`
and `ANTHROPIC_API_KEY`; everything else works without them.

### Look back: what was lost before you installed it

```bash
dexraflow audit --days 90
```

The audit reads up to a year of demo requests (90 days by default) and shows how many
reached the CRM, got an owner and got a reply, and how many leaked at each step. For every
leaked request it checks what happened next: it later became a deal, it was contacted
another way, or nothing happened. Only the last group is counted as likely lost.

- **It is strictly read-only.** It never creates, changes or sends anything in your CRM or
  in Slack, whatever your write settings are. Nothing leaves your machine and no AI model is
  called.
- **It is resumable.** If it is interrupted, run the same command again and it continues.
- **It seeds your history.** The audited requests are stored locally and marked as
  backfilled, so the scorecard and `suggest` have data from day one. Dexraflow never acts
  on a backfilled request. Use `--no-save` to skip this.
- **Leave out your own addresses.** List your domains under `audit.internal_domains` in
  `rules.yaml`, or pass `--exclude-domain yourcompany.com`.

```bash
dexraflow audit --html report.html --csv followup.csv   # a one-page report, and who to follow up now
dexraflow audit --summary                                # totals only: no names, emails or record ids
dexraflow audit --deal-rate 20% --deal-value 5000        # an estimate, from your own two figures
```

> **`report.html` and `followup.csv` contain contact data** (email addresses and owner
> names). They are written to your machine and nowhere else. Do not commit them or share
> them without thinking about who will read them. `--summary` is the output that is safe to
> share: Dexraflow never sends it anywhere either.

To also see which lost requests later became a deal, add the read scope
`crm.objects.deals.read` to your HubSpot app. It is optional: without it the audit runs and
says that it cannot tell.

What the audit cannot see, and says so in every output: submissions HubSpot blocked as spam
(they are not available through the API, and HubSpot deletes them after 90 days), replies
made outside the CRM and never logged, and leads from forms or tools that are not connected.

### Leads from other form tools

Any tool that can send a web request can send a lead. Start the endpoint with
`python -m dexraflow.webhook` and set `LEAD_WEBHOOK_SECRET`.

```bash
curl -X POST http://localhost:8010/hooks/lead \
  -H "X-Dexraflow-Secret: $LEAD_WEBHOOK_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"email": "ada.example@example.com", "name": "Ada Example", "source": "Typeform: demo request", "submitted_at": "2026-11-27T09:30:00Z", "fields": {"company": "Example Co"}}'
```

`email` is the one required field. A webhook lead goes through the same four checks.

## Safety

- **Writes are off by default.** Every rule starts as `off`, so `run` only reports what it
  would do. `--dry-run` forces that for one run.
- **A write guard sits in front of the CRM.** No write can reach a HubSpot portal that is
  not listed in `ALLOWED_WRITE_PORTALS`.
- **Every action is logged and done once.** Dexraflow never acts twice on the same lead for
  the same check. Owner changes can be undone.
- **A failure never leaves your CRM half-changed.** Every outside call has a timeout and is
  retried on a rate limit or a temporary failure. What still fails is skipped, recorded and
  reported at the end of the run, and the rest continues. An action is recorded as in
  progress before the CRM is touched, so an interrupted run is never repeated blindly.
  If storage is unavailable, a run stops before any write. If Slack is down, CRM actions
  still run and the messages are sent on the next run. Two runs never work at the same time.
- **Secrets are never printed.** Keys and webhook addresses are masked in errors, in
  `--debug` output and in the local log file.
- **What the AI model sees.** `dexraflow ask` sends the model your request, the rule values
  that can be changed, the rules schema, the display names of your sales reps, and scorecard
  totals. It never sends lead or contact data: no emails, names, phone numbers, company
  names, record ids or form answers. A test builds the model's input from realistic data and
  fails if any of that appears.
- **What the AI model can do.** It can propose a change to a field in the rules schema, and
  nothing else. Its answer is validated, shown to you as a before and after, and applied only
  when you answer yes. It is never run as code or as a command.
- **No telemetry and no crash reporting.** Dexraflow sends nothing anywhere except the
  calls you configure: your CRM, your Slack webhook, and the AI provider when you use `ask`.
  The log file stays on your machine.

## What it does not do yet

- Salesforce (in progress) and other CRMs. You can build a connector for your own tool with
  the [connector kit](CONNECTORS.md).
- Say why a lead went missing. It finds the stuck lead and fixes it; it does not yet tell
  you which sync or workflow failed.
- See form fills that HubSpot filed as spam. HubSpot's API does not return them.
- See replies sent from an inbox that is not connected to your CRM. Every message says
  "no logged reply" for that reason.

See [ROADMAP.md](ROADMAP.md).

## Hosted version

If you would rather not run this yourself, Dexraflow offers a hosted version with a live
dashboard and scheduled checks. See [dexraflow.com](https://www.dexraflow.com).

## Contributing and licence

A new CRM connector, a new form source or a new check is one new file. To connect a tool
of your own, with or without a coding agent, follow [CONNECTORS.md](CONNECTORS.md). For
everything else start with [CONTRIBUTING.md](CONTRIBUTING.md), and report security problems
as described in [SECURITY.md](SECURITY.md).

Released under the [MIT licence](LICENSE).
