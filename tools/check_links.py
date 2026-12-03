#!/usr/bin/env python3
"""Weekly check: every policy link still opens, and flag rules not re-checked for 120+ days.
Prints a Markdown report. Exit 1 if a link is broken or a rule is stale, so GitHub emails the owner."""
import datetime, glob, json, os, sys, urllib.error, urllib.request
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
STALE = 120


def status(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (sds-insurance-rules link check)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return e.__class__.__name__


def main():
    today = datetime.date.today()
    urls, stale = {}, []
    for p in sorted(glob.glob(os.path.join(ROOT, "rules", "*", "*.json"))):
        r = json.load(open(p))
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        urls.setdefault(r["source_url"], []).append(rel)
        age = (today - datetime.date.fromisoformat(r["last_checked"])).days
        if age > STALE:
            stale.append(f"- {rel}: last checked {r['last_checked']} ({age} days)")
    broken = []
    print(f"# Rules link check, {today}\n")
    for u, files in urls.items():
        s = status(u)
        ok = s == 200
        print(f"- {'OK' if ok else 'PROBLEM'} {s} {u} ({', '.join(files)})")
        if not ok:
            broken.append(u)
    if stale:
        print("\n## Rules due for a re-check\n" + "\n".join(stale))
    sys.exit(1 if (broken or stale) else 0)


if __name__ == "__main__":
    main()
