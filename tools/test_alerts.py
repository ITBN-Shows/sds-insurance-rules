#!/usr/bin/env python3
"""Offline tests for the alert email builder and the policy page watcher. Run: python3 tools/test_alerts.py"""
import datetime, json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_alert as B  # noqa: E402
import watch_sources as W  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MAC = json.load(open(os.path.join(ROOT, "alerts", "state_mac.json")))
CFG = json.load(open(os.path.join(ROOT, "alerts", "config.json")))
SKILLS = json.load(open(os.path.join(ROOT, "rules", "index.json")))["skill_versions"]
NOW = datetime.datetime(2026, 12, 8, 13, 0, tzinfo=datetime.timezone.utc)


def entry(i, **kw):
    e = {"id": f"e{i}", "date": "2026-12-07", "insurer": "Cigna", "service": "hst",
         "headline": f"Headline {i}", "what_changed": "Age limit moved from 18 to 13.",
         "plan_type": "commercial", "policy_name": f"Home sleep testing {i}", "policy_number": "CMM-0303",
         "before": "Age 18+", "now": "Age 13+",
         "what_to_do": "Use the new form.", "source_url": "https://www.evicore.com/x.pdf", "states": ["*"]}
    e.update(kw)
    return e


class FakeKit:
    def __init__(self, statuses=None):
        self.statuses = statuses or {}
        self.saved = []

    def status(self, bid):
        return self.statuses.get(bid, "missing")

    def save(self, bid, body):
        self.saved.append((bid, body))
        return bid or 555


class TestBuild(unittest.TestCase):
    def test_mac_map_covers_every_state_once(self):
        seen = [s for v in MAC["macs"].values() for s in v]
        self.assertEqual(len(seen), len(set(seen)))
        for s in ["TX", "FL", "NY", "CA", "OH", "DC", "PR"]:
            self.assertIn(s, seen)
        self.assertEqual(set(seen) - set(MAC["state_names"]), set())

    def test_mac_map_matches_rules_lcd_groups(self):
        # The Medicare home test rules list each LCD's states; each group must sit inside one MAC's states.
        r = json.load(open(os.path.join(ROOT, "rules", "hst", "medicare.json")))
        by_contractor = {}
        for st, note in r["by_state"].items():
            if st != "*":
                by_contractor.setdefault(note.split("(")[1].split(",")[0], set()).add(st)
        names = {"WPS": "WPS", "First Coast": "First Coast", "Palmetto GBA": "Palmetto", "CGS": "CGS", "Novitas": "Novitas"}
        for contractor, states in by_contractor.items():
            covered = set().union(*[set(v) for k, v in MAC["macs"].items() if k.startswith(names[contractor])])
            self.assertTrue(states <= covered, (contractor, states - covered))

    def test_entry_states_expands_mac(self):
        self.assertEqual(B.entry_states({"macs": ["WPS J8"]}, MAC["macs"]), ["IN", "MI"])
        self.assertEqual(B.entry_states({"states": ["tx"], "macs": ["CGS J15"]}, MAC["macs"]), ["KY", "OH", "TX"])
        self.assertEqual(B.entry_states({"states": ["*"]}, MAC["macs"]), ["*"])

    def test_validate_flags_problems(self):
        bad = B.validate([entry(1), entry(1, source_url="http://x", service="dental", macs=["Nope"])],
                         MAC["macs"], MAC["state_names"])
        text = " ".join(bad)
        for want in ["repeated", "https", "unknown service", "unknown MAC"]:
            self.assertIn(want, text)
        self.assertEqual(B.validate([entry(1)], MAC["macs"], MAC["state_names"]), [])
        self.assertIn("both", " ".join(B.validate([entry(1, macs=["WPS J8"])], MAC["macs"], MAC["state_names"])))

    def test_render_has_national_and_state_blocks(self):
        es = [entry(1), entry(2, insurer="Medicare", states=[], macs=["Novitas JH"]), entry(3, insurer="BCBS Texas", states=["TX"])]
        subject, preview, html = B.render(es, CFG, MAC["macs"], MAC["state_names"], SKILLS, NOW.date())
        self.assertIn("3 updates", subject)
        self.assertEqual(preview, "Headline 1")
        self.assertIn("{% assign sds_state = subscriber.state | strip | upcase %}", html)
        self.assertIn('{% assign sds_changed = "AR,CO,LA,MS,NM,OK,TX" | split: "," %}', html)
        self.assertIn('{% assign sds_e0 = "AR,CO,LA,MS,NM,OK,TX" | split: "," %}', html)
        self.assertIn('{% assign sds_e1 = "TX" | split: "," %}', html)
        self.assertEqual(html.count("Home sleep testing 2"), 1)  # each change written once
        local = html.split("Your state")[1]
        self.assertNotIn("Headline 1", local)  # national items are not repeated per state
        self.assertIn("{% unless sds_changed contains sds_state %}", local)
        self.assertEqual(html.count("{% if"), html.count("{% endif %}"))
        self.assertIn("sleep-show.com", html)

    def test_non_us_readers_get_a_note(self):
        es = [entry(1), entry(2, states=["TX"])]
        _, _, html = B.render(es, CFG, MAC["macs"], MAC["state_names"], SKILLS, NOW.date())
        local = html.split("Your state")[1]
        self.assertIn('{% if sds_country != blank and sds_country != "United States" %}', local)
        self.assertIn("cover the US only", local)
        self.assertLess(local.index("cover the US only"), local.index("Home sleep testing 2"))
        self.assertEqual(html.count("{% if"), html.count("{% endif %}"))

    def test_render_with_only_national(self):
        _, _, html = B.render([entry(1)], CFG, MAC["macs"], MAC["state_names"], SKILLS, NOW.date())
        self.assertIn("{% if sds_state == blank %}", html)
        self.assertIn("No changes for your state this week.", html)

    def test_update_details_link(self):
        _, _, html = B.render([entry(1), entry(2, states=["TX"])], CFG, MAC["macs"], MAC["state_names"], SKILLS,
                              NOW.date())
        link = "?email={{ subscriber.email_address | url_encode }}#update-details"
        self.assertIn("set your state", html)
        self.assertIn("Update your details", html)
        self.assertIn(link, html)
        self.assertNotIn("reply to this email", html)

    def test_card_fields(self):
        e = entry(1, effective="2027-01-01")
        _, _, html = B.render([e, entry(2, what_to_do="", states=["TX"])], CFG, MAC["macs"], MAC["state_names"],
                              SKILLS, NOW.date())
        for want in ["CIGNA &middot; HOME SLEEP TEST", "Home sleep testing 1 (CMM-0303)", "Age 18+ &rarr; Age 13+",
                     "January 1, 2027", "All states", "Plan type:</strong> Commercial", "Official policy",
                     "WHAT TO DO", "Texas"]:
            self.assertIn(want, html)
        self.assertEqual(html.count("WHAT TO DO"), 1)
        self.assertNotIn("@@CARD", html)
        self.assertIn("missing before", " ".join(B.validate([entry(1, before="")], MAC["macs"], MAC["state_names"])))

    def test_text_is_escaped(self):
        e = entry(1, what_changed="<script>x</script> {{ subscriber.email_address }} {% if %}")
        _, _, html = B.render([e], CFG, MAC["macs"], MAC["state_names"], SKILLS, NOW.date())
        self.assertNotIn("<script>", html)
        self.assertNotIn("{{ subscriber.email_address }}", html)
        self.assertNotIn("{% if %}", html)

    def test_draft_lifecycle(self):
        ch = {"entries": [entry(1)]}
        kit = FakeKit()
        bid, log = B.run(kit, ch, CFG, MAC["macs"], MAC["state_names"], SKILLS, NOW)
        self.assertEqual(bid, 555)
        self.assertIsNone(kit.saved[0][0])
        body = kit.saved[0][1]
        self.assertIsNone(body["send_at"])  # draft only
        self.assertEqual(body["subscriber_filter"][0]["all"][0], {"type": "tag", "ids": [CFG["kit_tag_id"]]})
        self.assertEqual(ch["entries"][0]["status"], "drafted")
        # Next week: not sent yet, one more change -> same draft updated with both
        ch["entries"].append(entry(2))
        kit2 = FakeKit({555: "draft"})
        B.run(kit2, ch, CFG, MAC["macs"], MAC["state_names"], SKILLS, NOW)
        self.assertEqual(kit2.saved[0][0], 555)
        self.assertIn("2 updates", kit2.saved[0][1]["subject"])
        # Swapnil sent it -> marked sent, nothing left, no new draft
        kit3 = FakeKit({555: "completed"})
        bid, log = B.run(kit3, ch, CFG, MAC["macs"], MAC["state_names"], SKILLS, NOW)
        self.assertIsNone(bid)
        self.assertEqual(kit3.saved, [])
        self.assertTrue(all(e["status"] == "sent" for e in ch["entries"]))

    def test_deleted_draft_gets_recreated(self):
        ch = {"entries": [dict(entry(1), status="drafted", broadcast_id=777)]}
        kit = FakeKit({777: "missing"})
        bid, _ = B.run(kit, ch, CFG, MAC["macs"], MAC["state_names"], SKILLS, NOW)
        self.assertIsNone(kit.saved[0][0])
        self.assertEqual(bid, 555)

    def test_auto_send_off_by_default(self):
        self.assertFalse(CFG["auto_send"])
        self.assertIsNone(B.send_time(CFG, NOW))
        self.assertEqual(B.send_time(dict(CFG, auto_send=True), NOW), "2026-12-08T14:00:00Z")

    def test_no_key_needed_when_nothing_to_send(self):
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(B, "load", side_effect=lambda n: {"entries": []} if n == "changes.json" else json.load(open(os.path.join(ROOT, "alerts", n)))):
            self.assertEqual(B.main(["--kit"]), 0)
            with mock.patch.object(B, "load", side_effect=lambda n: {"entries": [entry(1)]} if n == "changes.json" else json.load(open(os.path.join(ROOT, "alerts", n)))):
                self.assertEqual(B.main(["--kit"]), 1)

    def test_changes_file_is_valid(self):
        self.assertEqual(B.main(["--check"]), 0)


class TestWatch(unittest.TestCase):
    def test_html_to_text_and_signals(self):
        raw = b"<html><head><title>x</title></head><body><script>var t=1</script><p>Policy</p>" \
              b"<p>Effective Date: 01/01/2027</p><p>Version 2.0.2027</p></body></html>"
        t = W.to_text(raw, "text/html")
        self.assertNotIn("var t", t)
        self.assertIn("Effective Date: 01/01/2027", t)
        self.assertEqual(W.signals(t), ["Effective Date: 01/01/2027", "Version 2.0.2027"])

    def test_collects_rule_links(self):
        urls = W.collect_urls()
        self.assertTrue(any("evicore.com" in u for u in urls))
        self.assertTrue(any("lcdId=36839" in u for u in urls))
        self.assertTrue(all(u.startswith("https://") for u in urls))

    def test_change_detection(self):
        pages = {"https://a.example/p": "<p>Effective 2026-01-01</p><p>AHI 15</p>"}
        fake_urls = {"https://a.example/p": ["rules/hst/x.json"]}
        with tempfile.TemporaryDirectory() as d:
            state = os.path.join(d, "state.json")
            args = ["--cache", os.path.join(d, "c"), "--report", os.path.join(d, "r.md"), "--issue", os.path.join(d, "i.md")]
            with mock.patch.object(W, "STATE", state), mock.patch.object(W, "collect_urls", return_value=fake_urls), \
                    mock.patch.object(W, "fetch", side_effect=lambda u: (pages[u].encode(), "text/html")):
                W.main(args)
                self.assertIn("0 changed", open(os.path.join(d, "r.md")).read())
                pages["https://a.example/p"] = "<p>Effective 2027-01-01</p><p>AHI 5</p>"
                W.main(args)
            report = open(os.path.join(d, "r.md")).read()
            issue = open(os.path.join(d, "i.md")).read()
            self.assertIn("1 changed", report)
            self.assertIn("+AHI 5", report)
            self.assertIn("Effective 2027-01-01", issue)  # date phrases are fine in the issue
            self.assertNotIn("AHI 5", issue)  # policy text stays out of the public issue
            self.assertEqual(json.load(open(state))["pages"]["https://a.example/p"]["changed"],
                             datetime.date.today().isoformat())


if __name__ == "__main__":
    unittest.main(verbosity=1)
