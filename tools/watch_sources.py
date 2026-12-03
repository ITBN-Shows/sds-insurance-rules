#!/usr/bin/env python3
"""Weekly: spot changes to the official policy pages our rules come from.

Fetches every link the rules use (each file's source_url, each criterion's source_url, links in by_state notes,
and each insurer's policy list), turns it into plain text (PDFs via pypdf), and compares a fingerprint with
last week's (alerts/watch_state.json). It also pulls out version and date phrases ("effective", "revised",
"version") so a reviewer can see at a glance what moved.

Outputs:
  alerts/watch_state.json      fingerprints and date phrases only (no policy text: the repo is public)
  <cache>/<id>.txt             last text of each page, kept in the GitHub Actions cache to make diffs
  <report>                     Markdown report of changed / failed pages with short diffs (workflow download)
  <issue>                      the same without the diffs, for a public GitHub issue
Exit 0 always; the number of changed pages is printed as `changed=N` for the workflow.
The first run (or a newly added link) just records a baseline.
"""
import argparse, datetime, difflib, glob, hashlib, html, io, json, os, re, sys, urllib.error, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
STATE = os.path.join(ROOT, "alerts", "watch_state.json")
SIGNAL = re.compile(r"(?i)\b(?:effective|revised|revision|reviewed|updated|version|last review(?:ed)?|publish(?:ed)?)"
                    r"\b[^.\n]{0,40}?(?:\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2}|"
                    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2},? \d{4}|v?\d+\.\d+(?:\.\d+)*)")
URL = re.compile(r"https://[^\s)\"'<>]+")


def collect_urls():
    urls = {}
    def add(u, where):
        u = u.rstrip(".,;")
        urls.setdefault(u, set()).add(where)
    for p in sorted(glob.glob(os.path.join(ROOT, "rules", "*", "*.json"))):
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        r = json.load(open(p))
        add(r["source_url"], rel)
        for c in r.get("criteria", []):
            if c.get("source_url"):
                add(c["source_url"], rel)
        for note in list(r.get("by_state", {}).values()) + list(r.get("notes", [])):
            for u in URL.findall(note):
                add(u, rel)
    idx = json.load(open(os.path.join(ROOT, "rules", "index.json")))
    for k, ins in idx["insurers"].items():
        if ins.get("policy_index"):
            add(ins["policy_index"], f"index:{k}")
    return {u: sorted(w) for u, w in sorted(urls.items())}


def to_text(raw, ctype):
    if raw[:5] == b"%PDF-" or "pdf" in ctype:
        from pypdf import PdfReader  # installed by the workflow
        reader = PdfReader(io.BytesIO(raw))
        text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
    else:
        s = raw.decode("utf-8", "replace")
        s = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>", " ", s)
        s = re.sub(r"(?s)<!--.*?-->", " ", s)
        s = re.sub(r"(?i)<(br|/p|/div|/li|/h\d|/tr)\b[^>]*>", "\n", s)
        text = html.unescape(re.sub(r"<[^>]+>", " ", s))
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (sds-insurance-rules weekly policy check)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(), r.headers.get("Content-Type", "")


def signals(text):
    seen = []
    for m in SIGNAL.finditer(text):
        s = re.sub(r"\s+", " ", m.group(0)).strip()
        if s not in seen:
            seen.append(s)
        if len(seen) >= 8:
            break
    return seen


def short_diff(old, new, limit=30):
    d = [ln for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
         if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    more = len(d) - limit
    d = [ln[:220] for ln in d[:limit]]
    if more > 0:
        d.append(f"... {more} more changed lines")
    return d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.path.join(ROOT, ".watch-cache"))
    ap.add_argument("--report", default=os.path.join(ROOT, "watch_report.md"))
    ap.add_argument("--issue", default=os.path.join(ROOT, "watch_issue.md"),
                    help="short version for a public GitHub issue: links and dates only, no policy text")
    a = ap.parse_args(argv)
    os.makedirs(a.cache, exist_ok=True)
    state = json.load(open(STATE)) if os.path.exists(STATE) else {"pages": {}}
    today = datetime.date.today().isoformat()
    urls = collect_urls()
    changed, failed, new = [], [], []
    for url, where in urls.items():
        uid = hashlib.sha1(url.encode()).hexdigest()[:16]
        prev = state["pages"].get(url)
        try:
            raw, ctype = fetch(url)
            text = to_text(raw, ctype)
        except Exception as e:  # noqa: BLE001 - report every failure, keep going
            failed.append((url, where, f"{e.__class__.__name__}: {e}"[:200]))
            if prev:
                prev["last_error"] = today
            continue
        digest = hashlib.sha256(text.encode()).hexdigest()
        cache_file = os.path.join(a.cache, uid + ".txt")
        old_text = open(cache_file).read() if os.path.exists(cache_file) else None
        sig = signals(text)
        entry = {"id": uid, "hash": digest, "checked": today, "signals": sig, "used_by": where,
                 "changed": prev.get("changed") if prev else today}
        if not prev:
            new.append(url)
        elif prev["hash"] != digest:
            entry["changed"] = today
            diff = short_diff(old_text, text) if old_text is not None else ["(no saved copy of last week's text to compare)"]
            changed.append((url, where, prev.get("signals", []), sig, diff))
        state["pages"][url] = entry
        with open(cache_file, "w") as f:
            f.write(text)
    for url in list(state["pages"]):
        if url not in urls:
            del state["pages"][url]
    state["last_run"] = today
    with open(STATE, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")
    out = [f"# Policy page check, {today}", "",
           f"{len(urls)} pages checked: {len(changed)} changed, {len(failed)} could not be read, {len(new)} new baselines.", ""]
    if changed:
        out += ["## Changed since last week", "",
                "Review each one: if a rule changed, update the rules file AND add an entry to alerts/changes.json.", ""]
        for url, where, old_sig, sig, diff in changed:
            out += [f"### {url}", f"Used by: {', '.join(where)}", ""]
            if old_sig != sig:
                out += [f"- Dates/versions before: {'; '.join(old_sig) or 'none found'}",
                        f"- Dates/versions now: {'; '.join(sig) or 'none found'}"]
            out += ["", "```diff"] + diff + ["```", ""]
    if failed:
        out += ["## Could not read", ""] + [f"- {u} ({', '.join(w)}): {err}" for u, w, err in failed] + [""]
    with open(a.report, "w") as f:
        f.write("\n".join(out))
    short, in_diff = [], False
    for ln in out:
        if ln.startswith("```"):
            in_diff = not in_diff
            continue
        if not in_diff:
            short.append(ln)
    short.append("Line-by-line differences are in the workflow run's `watch-report` download.")
    with open(a.issue, "w") as f:
        f.write("\n".join(short))
    print("\n".join(out[:4]))
    print(f"changed={len(changed)}")
    print(f"failed={len(failed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
