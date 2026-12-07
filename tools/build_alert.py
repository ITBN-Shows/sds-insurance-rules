#!/usr/bin/env python3
"""Build the weekly rule-change alert email from alerts/changes.json and save it as a Kit broadcast DRAFT.

Each email has a national section (changes for every state) and a "Your state" section that Kit fills in per
reader from the subscriber's `state` custom field (two-letter code), using Liquid. Readers whose `country`
field is set to anything but "United States" get a one-line note instead. Medicare local changes are
listed under every state their Medicare contractor (MAC) covers (alerts/state_mac.json).

Usage:
  python3 tools/build_alert.py --preview alerts/preview.html   # render only, no Kit calls
  KIT_API_KEY=... python3 tools/build_alert.py --kit            # create or update the Kit draft

With --kit:
  1. Entries already in a broadcast that Kit has since sent (or scheduled) are marked "sent".
  2. All unsent entries go into ONE draft. If last week's draft was never sent, it is updated in place.
  3. Nothing is ever sent unless alerts/config.json has "auto_send": true (then it is scheduled for today
     at auto_send_hour_utc, or one hour from now if that has passed).
  4. alerts/changes.json is rewritten with each entry's status and broadcast id.
Weeks with no unsent entries create no email.
"""
import datetime as dt
import re
import argparse, datetime, html, json, os, sys, urllib.error, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ALERTS = os.path.join(ROOT, "alerts")
KIT = "https://api.kit.com/v4"
SERVICES = {"hst": "Home sleep test", "in-lab": "In-lab sleep study", "pap": "CPAP",
            "hgns": "Inspire implant", "all": "All sleep services"}
PLANS = {"commercial": "Commercial", "medicare": "Medicare", "medicare-advantage": "Medicare Advantage",
         "medicaid": "Medicaid", "all": "All plan types"}


def load(name):
    with open(os.path.join(ALERTS, name)) as f:
        return json.load(f)


def esc(s):
    """HTML-escape and neutralise Liquid tags, so entry text can't break the email."""
    return html.escape(str(s or "")).replace("{{", "{ {").replace("{%", "{ %").replace("%}", "% }").replace("}}", "} }")


def entry_states(e, macs):
    """Two-letter states an entry applies to; ['*'] means every state."""
    states = set(s.upper() for s in e.get("states", []))
    for m in e.get("macs", []):
        if m not in macs:
            raise ValueError(f"{e.get('id')}: unknown MAC '{m}' (see alerts/state_mac.json)")
        states.update(macs[m])
    if "*" in states or not states:
        return ["*"]
    return sorted(states)


def validate(entries, macs, names):
    bad = []
    seen = set()
    for e in entries:
        eid = e.get("id")
        if not eid or eid in seen:
            bad.append(f"entry id missing or repeated: {eid}")
        seen.add(eid)
        for k in ("date", "insurer", "service", "plan_type", "policy_name", "what_changed", "before", "now",
                  "source_url"):
            if not e.get(k):
                bad.append(f"{eid}: missing {k}")
        if e.get("plan_type") and e["plan_type"] not in PLANS:
            bad.append(f"{eid}: unknown plan_type {e['plan_type']} (use one of {', '.join(PLANS)})")
        if e.get("effective"):
            try:
                datetime.date.fromisoformat(e["effective"])
            except ValueError:
                bad.append(f"{eid}: effective must be a date like 2027-01-01")
        if e.get("service") and e["service"] not in SERVICES:
            bad.append(f"{eid}: unknown service {e['service']}")
        if not str(e.get("source_url", "")).startswith("https://"):
            bad.append(f"{eid}: source_url must be an https link to the official policy")
        if "*" in e.get("states", []) and (e.get("macs") or len(e["states"]) > 1):
            bad.append(f"{eid}: use either states ['*'] (every state) or a list of states/macs, not both")
        if e.get("status", "new") not in ("new", "drafted", "sent"):
            bad.append(f"{eid}: bad status {e.get('status')}")
        try:
            for s in entry_states(e, macs):
                if s != "*" and s not in names:
                    bad.append(f"{eid}: unknown state {s}")
        except ValueError as x:
            bad.append(str(x))
    return bad


# Plain Snooze-welcome style (Swapnil, 7 Dec): no bordered cards; those are only for Snooze issues.
FONT = "font-family:Verdana, -apple-system, BlinkMacSystemFont, sans-serif;"
STYLES = {
    "h2": FONT + "font-size:20px;color:#fdf2dc;font-weight:700;line-height:1.5;margin:24px 0 8px",
    "h3": FONT + "font-size:16px;color:#fdf2dc;font-weight:700;line-height:1.5;margin:18px 0 4px",
    "p": FONT + "font-size:14px;color:#999ca7;font-weight:400;line-height:1.5;margin:0 0 8px",
    "a": "color:#fdf2dc;text-decoration:underline",
}


def plain_style(body):
    """Give every h2/h3/p/a the plain style, keeping any extra inline style after it."""
    def fix(m):
        tag, rest = m.group(1), m.group(2) or ""
        extra = re.search(r'style="([^"]*)"', rest)
        rest = re.sub(r'\s*style="[^"]*"', "", rest)
        style = STYLES[tag] + (";" + extra.group(1) if extra else "")
        return f'<{tag} style="{style}"{rest}>'
    body = re.sub(r"<(h2|h3|p|a)(\s[^>]*)?>", fix, body)
    return ('<table cellPadding="0" cellSpacing="0" bgcolor="#010723" style="width:100%;margin:0 auto;'
            'background-color:#010723"><tbody><tr><td align="center" style="padding:0 16px">'
            '<div style="max-width:640px;margin:0 auto;text-align:left">' + body + "</div></td></tr></tbody></table>")


# Newsletter-issue card (Swapnil, 7 Dec): one framed card per change, like The Snooze story cards.
# Tag = insurer + service; headline = policy name and number; body = what changed, before -> now,
# effective date, where it applies, plan type; then the official link; then "What to do" (only when the
# policy itself states the step).
BLUE, NAVY, ORANGE = "#004cf0", "#010723", "#fd4912"
TXT = "font-family:Verdana, sans-serif;font-size:14px;color:#ffffff;line-height:1.5;margin:0"
GAP = '<p style="font-size:14px;line-height:1.5;margin:0">&#8203;</p>'


def bg(c):
    return f"background-color:{c};background-image:linear-gradient({c},{c});"


def white(inner):
    """Keep text white in Gmail dark mode (same trick as the newsletter)."""
    return ('<span class="sds-gmail-screen" style="display:block"><span class="sds-gmail-difference" '
            f'style="display:block">{inner}</span></span>')


def nice_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def where(e, macs, names):
    st = entry_states(e, macs)
    if st == ["*"]:
        return "All states"
    label = ", ".join(names.get(s, s) for s in st)
    if e.get("macs"):
        return f"Medicare region {', '.join(e['macs'])}: {label}"
    return label


def bullet(label, text):
    return ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td width="40" valign="top" align="right" style="padding-right:12px;vertical-align:top;{TXT}">'
            f'{white("&bull;")}</td><td valign="top" align="left" style="vertical-align:top;{TXT}">'
            f'{white(f"<strong>{label}:</strong> {text}")}</td></tr></table>')


def render_card(e, macs, names):
    tag = f"{esc(e['insurer'].upper())} &middot; {esc(SERVICES[e['service']].upper())}"
    head = esc(e["policy_name"]) + (f" ({esc(e['policy_number'])})" if e.get("policy_number") else "")
    rows = [bullet("Before &rarr; now", f"{esc(e['before'])} &rarr; {esc(e['now'])}")]
    if e.get("effective"):
        rows.append(bullet("Effective", esc(nice_date(e["effective"]))))
    rows.append(bullet("Applies in", esc(where(e, macs, names))))
    rows.append(bullet("Plan type", esc(PLANS[e["plan_type"]])))
    body = [f'<p style="{TXT}">{white(esc(e["what_changed"]))}</p>', GAP]
    for r in rows:
        body += [r, GAP]
    body.append(f'<p style="{TXT}">{white("<em>Source:</em> &#128279; " + f"<a href=\"{esc(e['source_url'])}\" target=\"_blank\" rel=\"noopener noreferrer\" style=\"color:#ffffff;text-decoration:underline;font-style:italic\">Official policy</a>")}</p>')
    if e.get("what_to_do"):
        body += [GAP, f'<p style="{TXT};font-size:14px;color:{ORANGE};font-weight:700">WHAT TO DO</p>',
                 f'<p style="{TXT}">{white(esc(e["what_to_do"]))}</p>']
    return (
        '<div style="margin:24px auto 24px auto"><center><table cellPadding="0" cellSpacing="0" '
        f'style="width:100%;margin:0 auto;max-width:640px;{bg(NAVY)}" bgcolor="{NAVY}"><tbody><tr>'
        f'<td width="640" style="border-radius:12px;padding:4px;box-sizing:border-box;{bg(BLUE)}color:#ffffff;" bgcolor="{BLUE}">'
        f'<table width="100%" cellpadding="0" cellspacing="0" border="0" role="presentation" '
        f'style="width:100%;border-radius:0 0 8px 8px;{bg(NAVY)}" bgcolor="{NAVY}"><tr>'
        f'<td style="border-radius:0 0 8px 8px;{bg(NAVY)}color:#ffffff;" bgcolor="{NAVY}">'
        f'<table width="100%" border="0" cellPadding="0" cellSpacing="0" bgcolor="{BLUE}" '
        f'style="{bg(BLUE)}padding:18px;margin:0"><tbody><tr><td width="100%" style="vertical-align:top;{bg(BLUE)}color:#ffffff;" bgcolor="{BLUE}">'
        f'<h3 style="font-family:Verdana, sans-serif;font-size:14px;color:#ffffff;font-weight:700;line-height:1.5;margin:0">{white(tag)}</h3>'
        f'<h2 style="font-family:Verdana, sans-serif;font-size:20px;color:#ffffff;font-weight:700;line-height:1.5;margin-top:14px;margin-bottom:0">{white(head)}</h2>'
        '</td></tr></tbody></table>'
        f'<table width="100%" border="0" cellPadding="0" cellSpacing="0" bgcolor="{NAVY}" '
        f'style="padding:18px;margin:0;border-radius:0 0 8px 8px;{bg(NAVY)}"><tbody><tr>'
        f'<td width="100%" style="border-radius:0 0 8px 8px;vertical-align:top;{bg(NAVY)}color:#ffffff;" bgcolor="{NAVY}">'
        + "".join(body) +
        '</td></tr></tbody></table></td></tr></table></td></tr></tbody></table></center></div>')


NON_US = ("<p>State-by-state changes cover the US only. The changes above are for US insurers and Medicare, "
          "so they may not apply where you work.</p>")
def no_state(url):
    return (f'<p>Tell us your state to see local Medicare and insurer changes: '
            f'<a href="{esc(url)}?email={{{{ subscriber.email_address | url_encode }}}}#update-details">set your state</a> '
            f'(takes 10 seconds).</p>')


def change_state(url):
    return (f'<p style="font-size:12px">Showing changes for {{{{ sds_state }}}}. Wrong state? '
            f'<a href="{esc(url)}?email={{{{ subscriber.email_address | url_encode }}}}#update-details">Update your details</a>.</p>')


GMAIL_CSS = ('<style data-no-inline="true">u + div .sds-gmail-screen{background:#000;mix-blend-mode:screen}'
             'u + div .sds-gmail-difference{background:#000;mix-blend-mode:difference}</style>\n')


def render(entries, cfg, macs, names, skills, today):
    national = [e for e in entries if entry_states(e, macs) == ["*"]]
    by_state = {}
    for e in entries:
        st = entry_states(e, macs)
        if st != ["*"]:
            for s in st:
                by_state.setdefault(s, []).append(e)
    n = len(entries)
    subject = f"Sleep insurance rule changes: {n} update{'s' if n != 1 else ''} this week"
    preview = (entries[0].get("headline") or f"{entries[0]['insurer']}: {entries[0]['what_changed']}") if entries else ""
    cards = []

    def card(e):
        cards.append(render_card(e, macs, names))
        return f"@@CARD{len(cards) - 1}@@"
    field = cfg["kit_state_field"]
    out = [
        '<p>Hi{% if subscriber.first_name != blank %} {{ subscriber.first_name }}{% endif %},</p>',
        "<p>Here's what changed this week in insurer rules for sleep testing, CPAP and Inspire. "
        "Every item links to the insurer's own published policy.</p>",
        '<h2 style="margin:24px 0 4px">All states</h2>',
    ]
    out += [card(e) for e in national] or ["<p>No national changes this week.</p>"]
    out.append('<h2 style="margin:24px 0 4px">Your state</h2>')
    out.append(f'{{% assign sds_state = subscriber.{field} | strip | upcase %}}')
    out.append('{% assign sds_country = subscriber.country | strip %}')
    out.append('{% if sds_country != blank and sds_country != "United States" %}')
    out.append(NON_US)
    out.append("{% else %}")
    upd = cfg.get("update_details_page", "https://sds-test.carrd.co/")
    local = [e for e in entries if entry_states(e, macs) != ["*"]]
    if local:
        # Each local change is written once and shown to readers whose state is in its list.
        all_states = sorted(by_state)
        out.append(f'{{% assign sds_changed = "{",".join(all_states)}" | split: "," %}}')
        for i, e in enumerate(local):
            out.append(f'{{% assign sds_e{i} = "{",".join(entry_states(e, macs))}" | split: "," %}}')
            out.append(f"{{% if sds_e{i} contains sds_state %}}")
            out.append(card(e))
            out.append("{% endif %}")
        out.append("{% if sds_state == blank %}")
        out.append(no_state(upd))
        out.append("{% else %}{% unless sds_changed contains sds_state %}")
        out.append("<p>No changes for your state this week.</p>")
        out.append("{% endunless %}")
        out.append(change_state(upd))
        out.append("{% endif %}")
    else:
        out.append("{% if sds_state == blank %}")
        out.append(no_state(upd))
        out.append("{% else %}")
        out.append("<p>No changes for your state this week.</p>")
        out.append(change_state(upd))
        out.append("{% endif %}")
    out.append("{% endif %}")
    out += [
        '<h2 style="margin:24px 0 4px">Check a case against the new rules</h2>',
        f'<p>Our free AI skills already use the latest rules: <strong>Prior Approvals</strong> checks a case and '
        f'drafts the request letter, and <strong>Denial Appeals</strong> explains a refusal and drafts the appeal. '
        f'<a href="{esc(skills["prior-approvals"]["download"])}">Get the latest downloads</a> '
        f'(Prior Approvals v{esc(skills["prior-approvals"]["latest"])}, '
        f'Denial Appeals v{esc(skills["denial-appeals"]["latest"])}).</p>',
        '<p style="font-size:12px">This is a plain-English summary from the Sleep Doctors Show, not legal, '
        "medical or billing advice. The insurer decides coverage; always check the linked policy. "
        f"Week of {(today + dt.timedelta(days=(7 - today.weekday()) % 7)).isoformat()}.</p>",
    ]
    content = plain_style("\n".join(out))
    for i, c in enumerate(cards):
        content = content.replace(f"@@CARD{i}@@", c)
    return subject, preview, GMAIL_CSS + content


class Kit:
    def __init__(self, key):
        self.key = key

    def call(self, method, path, body=None, missing_ok=False):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(KIT + path, data=data, method=method, headers={
            "X-Kit-Api-Key": self.key, "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": "sds-insurance-rules alert builder"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if missing_ok and e.code == 404:
                return {}
            raise SystemExit(f"Kit API {method} {path} failed: {e.code} {e.read()[:500]!r}")

    def status(self, bid):
        try:
            return self.call("GET", f"/broadcasts/{bid}", missing_ok=True)["broadcast"]["status"]
        except KeyError:
            return "missing"  # deleted in Kit: its entries go into a new draft

    def save(self, bid, body):
        if bid:
            return self.call("PUT", f"/broadcasts/{bid}", body)["broadcast"]["id"]
        return self.call("POST", "/broadcasts", body)["broadcast"]["id"]


def send_time(cfg, now):
    if not cfg.get("auto_send"):
        return None
    t = now.replace(hour=cfg.get("auto_send_hour_utc", 14), minute=0, second=0, microsecond=0)
    if t <= now:
        t = now + datetime.timedelta(hours=1)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(kit, changes, cfg, macs, names, skills, now):
    """Update statuses from Kit, then create/update one draft. Returns (broadcast_id or None, log lines)."""
    log = []
    entries = changes["entries"]
    status_cache = {}
    for e in entries:
        bid = e.get("broadcast_id")
        if e.get("status") == "drafted" and bid and kit:
            if bid not in status_cache:
                status_cache[bid] = kit.status(bid)
            if status_cache[bid] in ("completed", "sending", "scheduled"):
                e["status"] = "sent"
                e["sent_on"] = now.date().isoformat()
                log.append(f"{e['id']}: sent in broadcast {bid}")
    todo = [e for e in entries if e.get("status", "new") != "sent"]
    if not todo:
        log.append("No unsent changes: no email this week.")
        return None, log
    subject, preview, content = render(todo, cfg, macs, names, skills, now.date())
    if not kit:
        return None, log + [f"Preview only: {len(todo)} changes. Subject: {subject}"]
    drafts = [b for b in status_cache if status_cache[b] == "draft"]
    bid = drafts[0] if drafts else None
    body = {
        "subject": subject, "preview_text": preview, "content": content,
        "description": f"SDS rule-change alert {now.date().isoformat()}. BEFORE SENDING: Continue > From address > Sleep Doctors Show",
        "public": False, "published_at": None, "send_at": send_time(cfg, now),
        "email_template_id": cfg["kit_email_template_id"], "email_address": cfg["kit_from_address"],
        "subscriber_filter": [{"all": [{"type": "tag", "ids": [cfg["kit_tag_id"]]}], "any": None, "none": None}],
    }
    bid = kit.save(bid, body)
    for e in todo:
        e["status"] = "drafted"
        e["broadcast_id"] = bid
    log.append(f"{'Scheduled' if body['send_at'] else 'Draft saved'}: broadcast {bid}, {len(todo)} changes. "
               "Review it in Kit under Send > Broadcasts. Before sending, click Continue and set "
               "From address to Sleep Doctors Show (Kit resets it to The Snooze on every API save).")
    return bid, log


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", action="store_true", help="create/update the Kit draft (needs KIT_API_KEY)")
    ap.add_argument("--preview", help="write the email HTML (all unsent entries) to this file")
    ap.add_argument("--check", action="store_true", help="only validate alerts/changes.json")
    a = ap.parse_args(argv)
    cfg, changes, mac = load("config.json"), load("changes.json"), load("state_mac.json")
    names = mac["state_names"]
    skills = json.load(open(os.path.join(ROOT, "rules", "index.json")))["skill_versions"]
    bad = validate(changes["entries"], mac["macs"], names)
    if bad:
        print("Problems in alerts/changes.json:\n- " + "\n- ".join(bad))
        return 1
    if a.check:
        print(f"OK: {len(changes['entries'])} change entries valid")
        return 0
    now = datetime.datetime.now(datetime.timezone.utc)
    if a.preview:
        todo = [e for e in changes["entries"] if e.get("status", "new") != "sent"]
        subject, preview, content = render(todo, cfg, mac["macs"], names, skills, now.date())
        with open(a.preview, "w") as f:
            f.write(f"<!-- Subject: {html.escape(subject)} | Preview: {html.escape(preview)} -->\n{content}\n")
        print(f"Preview written to {a.preview}: {len(todo)} changes")
    if a.kit:
        key = os.environ.get("KIT_API_KEY")
        if key:  # read-only check, so every run shows whether the key works
            acct = Kit(key).call("GET", "/account").get("account", {})
            print(f"Kit API key works (account: {acct.get('name', '?')}).")
        pending = [e for e in changes["entries"] if e.get("status", "new") != "sent"]
        if not pending:
            print("No changes waiting to be emailed: nothing to draft.")
            return 0
        if not key:
            print("KIT_API_KEY is not set: add it under the repo's Settings > Secrets and variables > Actions.")
            return 1
        bid, log = run(Kit(key), changes, cfg, mac["macs"], names, skills, now)
        print("\n".join(log))
        with open(os.path.join(ALERTS, "changes.json"), "w") as f:
            json.dump(changes, f, indent=1)
            f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
