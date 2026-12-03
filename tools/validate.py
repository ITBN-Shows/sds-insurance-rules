#!/usr/bin/env python3
"""Check every rules file: valid JSON, required keys, each criterion has a source link and date,
every field a criterion uses has a question, and index.json lists every file. Exit 1 on any problem."""
import glob, json, os, sys
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REQ = ["fetch_check", "schema_version", "file_updated", "last_checked", "service", "insurer_id", "insurer",
       "policy", "policy_date", "source_url", "questions", "criteria", "documents", "notes", "disclaimer"]
OPS = {">=", "<=", ">", "<", "between", "is_true", "is_false", "any_of", "all_of", "count_true", "manual"}


def fields(c, acc):
    if c["op"] not in OPS:
        raise ValueError(f"unknown op {c['op']}")
    if c["op"] in ("any_of", "all_of"):
        for x in c["conds"]:
            fields(x, acc)
    elif c["op"] == "count_true":
        acc.update(c["fields"])
    elif c["op"] != "manual":
        acc.add(c["field"])


def main():
    bad = []
    idx = json.load(open(os.path.join(ROOT, "rules", "index.json")))
    listed = {f["path"] for f in idx["files"]}
    for p in sorted(glob.glob(os.path.join(ROOT, "rules", "*", "*.json"))):
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        try:
            r = json.load(open(p))
            miss = [k for k in REQ if k not in r]
            if miss:
                bad.append(f"{rel}: missing {miss}")
            if r.get("fetch_check") != idx["fetch_check"]:
                bad.append(f"{rel}: wrong fetch_check")
            for c in r["criteria"]:
                if not c.get("source_url", "").startswith("https://") or not c.get("last_updated"):
                    bad.append(f"{rel}: criterion {c.get('id')} lacks source_url/last_updated")
                used = set()
                fields(c, used)
                for f in used - set(r["questions"]):
                    bad.append(f"{rel}: field {f} has no question")
            if rel not in listed:
                bad.append(f"{rel}: not listed in rules/index.json")
        except Exception as e:
            bad.append(f"{rel}: {e}")
    for f in listed:
        if not os.path.exists(os.path.join(ROOT, f)):
            bad.append(f"index lists missing file {f}")
    print("\n".join(bad) if bad else f"OK: {len(listed)} rules files valid")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
