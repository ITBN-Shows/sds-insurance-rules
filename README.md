# SDS Insurance Rules

Free, public insurance coverage rules for sleep medicine, maintained by the **[Sleep Doctors Show](https://sleep-show.com)**.

These files are read by two free AI skills from the Sleep Doctors Show:

- **SDS AI Skill - Prior Approvals**: checks a case against an insurer's published rules and drafts the request letter.
- **SDS AI Skill - Denial Appeals**: explains a refusal, what fixes it, the deadline, and drafts the appeal letter.

Each skill fetches the latest file from this repository every time it runs. If it can't reach GitHub, it uses the copy bundled inside the skill and tells you that copy's date.

## What's covered (December 2026)

| Insurer | Home sleep test | In-lab sleep study | CPAP | Inspire implant |
|---|---|---|---|---|
| Medicare (traditional), by state | yes | yes | yes | yes |
| Medicare Advantage (uses Medicare rules + check plan) | yes | yes | yes | yes |
| UnitedHealthcare (commercial / Exchange) | yes | yes | - ([UHC policies](https://www.uhcprovider.com/en/policies-protocols/commercial-policies/commercial-medical-drug-policies.html)) | yes |
| Anthem / Elevance (Carelon guideline) | yes | yes | yes | yes |
| Independence Blue Cross (Carelon guideline) | yes | yes | yes | yes |
| Cigna (commercial, eviCore) | yes | yes | yes | yes |
| Ambetter / Centene | - | yes | - | yes |
| Aetna (commercial) | yes | yes | yes | yes |
| Blue Cross Blue Shield of Texas | yes | yes | yes (starting criteria) | yes |
| Humana (commercial) | yes | yes | yes | yes |
| Humana Medicare Advantage (uses Medicare rules + check plan) | yes | yes | yes | yes |
| Priority Health (Michigan) | yes | - (InterQual) | - (InterQual) | yes |

## What's here

| Path | What it is |
|---|---|
| `rules/index.json` | Routing table: services, insurers, which file applies (and which states) |
| `rules/<service>/<insurer>.json` | One insurer's rules for one service |
| `manifest.json` | Every rules file with its policy date and last check |
| `SOURCES.md` | Every official source read, with dates and known gaps |
| `tools/validate.py` | Checks every file is complete (runs on every change) |
| `tools/check_links.py` | Weekly: checks every policy link still opens and flags rules not re-checked for 120 days |
| `tools/watch_sources.py` | Weekly: spots changes to the official policy pages and opens a review issue |
| `alerts/` | The weekly rule-change alert email: change log, state-to-Medicare-contractor map, settings ([how it works](alerts/README.md)) |
| `tools/build_alert.py` | Builds the alert email from `alerts/changes.json` and saves it as a Kit draft |

## How each rules file is built

- `source_url`: link to the insurer's or CMS's own published policy. Every criterion has one, plus `last_updated`.
- `criteria`: the coverage rules in plain English, with the numbers the policy uses and a short quote (`cite`) from the policy.
- `questions`: the facts a skill asks for (numbers or yes/no; never patient identifiers).
- `documents`: paperwork the insurer expects. `notes`: state differences and other things to watch.

## Sources

Official sources only: CMS (Medicare Coverage Database, LCDs, NCDs and articles), insurers' and their review companies' published medical policies, FDA, and federal regulations. We do not include AASM content, AMA CPT code descriptions, X12 claim adjustment reason text, or proprietary criteria such as InterQual.

## Insurer names and requests

Each insurer in `rules/index.json` has `aliases` (other names doctors use, e.g. "BCBS Texas"); add more there and every skill picks them up live. When a doctor names an insurer we don't cover, the skills (v1.1+) stop and offer a pre-drafted email to `request_email` (sleep@it-bn.com) naming only the insurer, treatment and plan state. For a covered insurer whose rules we don't have for one treatment, the skills say so (never that the insurer won't cover it) and link the insurer's policy list.

## Skill updates

Rules files carry `skill_versions`: the latest download of each skill (both 1.1, December 2026). To release a new skill version, raise `latest` in `authoring/author_rules.py` (and set `what` and the `download` link), regenerate, and merge. Every skill run then tells the doctor, in one line after the answer, that a newer download exists. It never blocks the answer, and if the skill can't reach GitHub it carries on.

## Important

This is a screening aid, not medical, legal or billing advice. The insurer makes the coverage decision. Always check the linked official policy before you submit. Policies change; check `last_checked`.

Spotted an out-of-date rule? Contact the Sleep Doctors Show.

© Sleep Doctors Show
