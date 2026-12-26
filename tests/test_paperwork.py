"""Tests for the 'Get your subsidy' paperwork checklist."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import api  # noqa: E402
import paperwork  # noqa: E402


def ids(g, key="steps"):
    return [x["id"] for x in g[key]]


class GuideTests(unittest.TestCase):
    def test_every_state_has_the_national_steps_in_order(self):
        for st in ("delhi", "up", "haryana", "punjab", "kerala"):
            g = paperwork.guide(st)
            got = ids(g)
            self.assertEqual(got[:8], ["check", "register", "apply", "feasibility", "vendor", "install", "netmeter", "bank"])
            self.assertEqual(got[-1], "watch")

    def test_state_step_matches_the_state(self):
        self.assertIn("solar.delhi.gov.in", paperwork.guide("delhi")["steps"][8]["text"])
        self.assertIn("UPNEDA", paperwork.guide("up")["steps"][8]["text"])
        self.assertIn("Parivar Pehchan Patra", paperwork.guide("haryana")["steps"][8]["text"])
        self.assertNotIn("state", ids(paperwork.guide("punjab")))           # Punjab has no state top-up
        self.assertIn("no state top-up", paperwork.guide("punjab")["state_note"])

    def test_haryana_family_id_only_when_income_can_qualify(self):
        self.assertIn("ppp", ids(paperwork.guide("haryana"), "documents"))
        g = paperwork.guide("haryana", income="above_3")
        self.assertNotIn("ppp", ids(g, "documents"))
        self.assertTrue(g["steps"][8]["skip"])

    def test_money_matches_the_plan_rules(self):
        g = paperwork.guide("delhi", kw=3.3)
        self.assertEqual((g["money"]["central"], g["money"]["state"], g["money"]["total"]), (78000, 78000, 156000))
        self.assertEqual(paperwork.guide("up", kw=3.3)["money"]["state"], 30000)
        self.assertEqual(paperwork.guide("haryana", kw=2.2, income="1.8_to_3")["money"]["state"], 20000)
        self.assertEqual(paperwork.guide("punjab", kw=3.3)["money"]["state"], 0)
        self.assertIsNone(paperwork.guide("delhi")["money"])

    def test_delhi_free_route_depends_on_use(self):
        free = lambda u: next(r for r in paperwork.guide("delhi", units=u)["routes"] if r["id"] == "free")
        self.assertTrue(free(350)["fits"])
        self.assertFalse(free(450)["fits"])
        self.assertNotIn("free", ids(paperwork.guide("up"), "routes"))

    def test_society_rate_includes_delhi_top_up(self):
        soc = next(r for r in paperwork.guide("delhi")["routes"] if r["id"] == "society")
        self.assertIn("₹29,000", soc["text"])
        soc_up = next(r for r in paperwork.guide("up")["routes"] if r["id"] == "society")
        self.assertIn("₹18,000", soc_up["text"])

    def test_hindi_has_no_english_left(self):
        g = paperwork.guide("delhi", "hi", kw=3.3, units=350)
        for s in g["steps"]:
            self.assertRegex(s["title"], r"[ऀ-ॿ]")
            self.assertRegex(s["who_label"], r"[ऀ-ॿ]")
        for d in g["documents"]:
            self.assertRegex(d["why"], r"[ऀ-ॿ]")
        self.assertTrue(all(any("ऀ" <= c <= "ॿ" for c in p) for p in g["pitfalls"]))

    def test_next_step(self):
        self.assertEqual(paperwork.next_step("delhi")["step"]["id"], "check")
        n = paperwork.next_step("delhi", ["check", "register", "apply"])
        self.assertEqual((n["step"]["id"], n["number"], n["of"]), ("feasibility", 4, 10))
        self.assertIsNone(paperwork.next_step("punjab", ids(paperwork.guide("punjab"))))


class GuideApiTests(unittest.TestCase):
    def call(self, qs):
        r = api.handler({"requestContext": {"http": {"method": "GET"}}, "rawPath": "/paperwork",
                         "queryStringParameters": qs}, None)
        return r["statusCode"], json.loads(r["body"])

    def test_route(self):
        code, body = self.call({"state": "delhi", "lang": "hi", "kw": "3.3", "units": "450"})
        self.assertEqual(code, 200)
        self.assertEqual(body["state"], "delhi")
        self.assertEqual(body["money"]["total"], 156000)

    def test_bad_number(self):
        code, _ = self.call({"state": "delhi", "kw": "abc"})
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
