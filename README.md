# SDS Insurance Rules

Free, public insurance coverage rules for sleep medicine, maintained by the **[Sleep Doctors Show](https://sleep-show.com)**.

These files are read by two free AI skills from the Sleep Doctors Show:

- **SDS AI Skill - Prior Approvals**: checks a case against an insurer's published rules and drafts the request letter.
- **SDS AI Skill - Denial Appeals**: explains a refusal, what to fix, the deadline, and drafts the appeal letter.

Each skill fetches the latest file from this repository every time it runs. If it can't reach GitHub, it uses the copy bundled inside the skill and tells you that copy's date.

## What's here

| Path | What it is |
|---|---|
| `manifest.json` | List of every rules file, with the date each was last checked |
| `rules/<treatment>/<insurer>.json` | One insurer's rules for one treatment |

Right now this is a **sample only**: Medicare's rules for hypoglossal nerve stimulation (Inspire). More insurers and treatments will be added.

## How each rules file is built

- `source_url`: link to the insurer's or CMS's own published policy. Every rule has one.
- `last_updated`: the date we last checked that rule against the source.
- `criteria`: the coverage rules, written in plain English, with the number the policy uses.
- `documents`: paperwork the insurer expects.
- `notes`: state differences and other things to watch.

## Sources

Official sources only: CMS (Medicare coverage database, LCDs and billing articles), insurers' published medical policies, FDA, and federal regulations. We do not include AASM content, AMA CPT code descriptions, or X12 claim adjustment reason text.

## Important

This is a screening aid, not medical, legal or billing advice. The insurer makes the coverage decision. Always check the linked official policy before you submit. Policies change; check `last_updated`.

Spotted an out-of-date rule? Contact the Sleep Doctors Show.

© Sleep Doctors Show
