# Weekly rule-change alert email

Doctors sign up on sleep-show.com (Kit form, tag **SDS Alerts**, with their state). Each week they get one
email listing insurer rule changes for sleep testing, CPAP and Inspire: a national section plus a "Your state"
section that Kit fills in for each reader. Readers outside the US (Kit `country` field) get a one-line note instead of the state section.

## How a week works

1. **Wednesday 13:00 UTC: page check** (`.github/workflows/weekly-check.yml`, job `watch`).
   `tools/watch_sources.py` reads every official policy page the rules link to and compares it with last week.
   Changed or unreadable pages are listed in a GitHub issue ("Policy pages to review"). The full line-by-line
   differences are in the run's `watch-report` download. Only fingerprints and date phrases are stored in the
   repo (`alerts/watch_state.json`), never policy text.
2. **Review.** For each real change: update the rules file (via `authoring/author_rules.py`) and add an entry to
   `alerts/changes.json` (below), in one pull request. Formatting-only page changes need nothing.
3. **Merging that pull request** (and every Friday at 13:00 UTC) runs `.github/workflows/alert-draft.yml`.
   `tools/build_alert.py` puts every change not yet sent into ONE Kit draft broadcast to the SDS Alerts tag. If
   last week's draft was never sent, it is updated instead of making a second one.
4. **Approve and send in Kit.** For the first 5 weeks Swapnil reviews and sends each draft:
   - Read the draft (Send > Broadcasts).
   - Click **Continue** and set **From address** to **Sleep Doctors Show**. Kit's API can't pick a sender
     name, so every draft the builder creates or updates starts as "The Snooze". Do this after the last
     builder run, just before sending.
   - Schedule it for **Monday 9:00 AM New York time** (the send time; Swapnil 7 Dec).

   A weekly Claude task (Fridays) posts the draft summary in the project; when Swapnil replies "send", Claude
   switches the sender and schedules it for Monday 9:00 AM New York time.

   `"auto_send": true` in `alerts/config.json` would schedule alerts without this check, so they would go out
   as "The Snooze". Keep it off unless that sender name is acceptable.
5. Next run, the builder sees the broadcast was sent and marks those entries `"sent"`.

No unsent changes means no email that week.

## A change entry (`alerts/changes.json`)

```json
{
 "id": "2026-12-08-cigna-hst-age",
 "date": "2026-12-08",
 "insurer": "Cigna",
 "service": "hst",
 "plan_type": "commercial",
 "policy_name": "Home Sleep Testing",
 "policy_number": "CMM-0303",
 "states": ["*"],
 "macs": [],
 "headline": "Cigna now allows home sleep tests from age 13",
 "what_changed": "The minimum age for a home sleep test dropped from 18 to 13.",
 "before": "Age 18 and over",
 "now": "Age 13 and over",
 "effective": "2027-01-01",
 "source_url": "https://www.evicore.com/...",
 "what_to_do": "Policy now requires ..."
}
```

Each change becomes one card in the email (newsletter-issue style, Swapnil 7 Dec):

| Card part | Fields |
|---|---|
| Category tag | `insurer` + `service` |
| Headline | `policy_name` (+ `policy_number` when the policy has one) |
| Body | `what_changed`, `before` → `now`, `effective`, where it applies (from `states`/`macs`), `plan_type` |
| Source | `source_url` (official policy link) |
| What to do | `what_to_do`, after the link, **only when the policy itself states the step**. Word it as the policy's requirement ("Policy now requires ..."). Leave it out otherwise. Swapnil checks it in the Thursday review. |

- Required: `id`, `date`, `insurer`, `service`, `plan_type`, `policy_name`, `what_changed`, `before`, `now`,
  `source_url`. Optional: `policy_number`, `effective` (YYYY-MM-DD), `what_to_do`, `headline` (used only as the
  inbox preview text).
- `service`: `hst`, `in-lab`, `pap`, `hgns`, or `all`.
- `plan_type`: `commercial`, `medicare`, `medicare-advantage`, `medicaid`, or `all`.
- Where it applies: `"states": ["*"]` for every state, or a list of two-letter states (e.g. `["TX"]`), and/or
  `"macs"` for a Medicare local rule (names as in `state_mac.json`, e.g. `"Novitas JH"`). Not both `*` and a list.
- Plain English, numbers stated exactly. Official sources only; no AASM or CPT text.
- `status` and `broadcast_id` are filled in by the builder. Leave them out.

## Files

| File | What it is |
|---|---|
| `config.json` | Kit tag, state field, template, from address, auto-send switch, skills download page |
| `changes.json` | The change log the email is built from |
| `state_mac.json` | Each state's Medicare contractor (CMS "Who are the MACs") and state names |
| `watch_state.json` | Fingerprints of each policy page (written by the Wednesday check) |

## Secrets

`KIT_API_KEY`: Kit API v4 key (Kit > Settings > Developer). Add it under the repository's
Settings > Secrets and variables > Actions. Without it the draft step stops with a clear message.

## Test

`python3 tools/test_alerts.py` (no network needed).
