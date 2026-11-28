# HubSpot forms (source)

**Status: official.** Maintained in this repository.

## What it supports

| Feature | Supported |
|---|---|
| Read submissions to the forms listed under `hubspot_form_ids` | Yes |
| Paging through all submissions in the period | Yes |
| The form's fields, used when a missing contact is created | Yes |

It needs the scope `forms` and the HubSpot connector's settings. It only reads.

## What it does not support

- Submissions HubSpot filed as spam. HubSpot's API does not return them.
- Forms that are not listed in `hubspot_form_ids`. With an empty list nothing is read, and
  `dexraflow doctor` says so.
- The form's display name. Every form shows as "HubSpot form".
- Any CRM other than HubSpot. With another CRM connected this source returns nothing.
