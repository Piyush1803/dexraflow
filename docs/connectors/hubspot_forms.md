# HubSpot forms (source)

**Status: official.** Maintained in this repository.

## What it supports

| Feature | Supported |
|---|---|
| Read submissions to the forms listed under `hubspot_form_ids` | Yes |
| Paging through all submissions in the period | Yes |
| The form's fields, used when a missing contact is created | Yes |
| The form's name in the look-back audit, read once per form | Yes. If a name cannot be read, the form's id is shown and the report says why. |

It needs the scope `forms` and the HubSpot connector's settings. It only reads.

## What it promises

See [docs/promises.md](../promises.md).

| Promise | What goes in | What should come out | Window | Fuzzy |
|---|---|---|---|---|
| `form_to_contact` | A listed form is submitted | A contact exists for that email | 15 minutes (`form_to_contact_minutes`) | No |

It also tells the audit what it cannot show: submissions HubSpot blocked as spam.

## What it does not support

- Submissions HubSpot filed as spam. HubSpot's API does not return them.
- Forms that are not listed in `hubspot_form_ids`. With an empty list nothing is read, and
  `dexraflow doctor` says so.
- The form's name in the messages of a run. There every form shows as "HubSpot form". The
  look-back audit does show each form's name.
- Any CRM other than HubSpot. With another CRM connected this source returns nothing.
