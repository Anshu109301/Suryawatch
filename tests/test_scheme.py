"""Offline tests for the PM Surya Ghar notice."""
import json
import os
import sys
import unittest
from datetime import timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import api      # noqa: E402
import scheme   # noqa: E402
import store    # noqa: E402
import surya    # noqa: E402
import weather  # noqa: E402

BEFORE, AFTER = scheme.REOPENS - timedelta(minutes=1), scheme.REOPENS
HOME = {"lat": 28.61, "lon": 77.21, "roof_area_m2": 80, "monthly_units": 400, "state": "delhi"}


def call(method, path, body=None, params=None):
    r = api.handler({"requestContext": {"http": {"method": method}}, "rawPath": path, "queryStringParameters": params,
                     "body": json.dumps(body) if body else ""}, None)
    return json.loads(r["body"])


class SchemeTests(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(store, "put"),
                  mock.patch.object(api.planner, "monthly_ghi", lambda *_: (weather.DELHI_FALLBACK_GHI, "test"))):
            p.start()
            self.addCleanup(p.stop)

    def test_wording_changes_when_the_portal_reopens(self):
        self.assertEqual(scheme.REOPENS.isoformat(), "2027-01-04T16:00:00+05:30")
        self.assertIn("are paused", scheme.notice("en", now=BEFORE)["title"])
        later = scheme.notice("en", now=AFTER)
        self.assertFalse(later["paused"])
        self.assertNotIn("are paused", later["title"])
        self.assertIn("नए आवेदन", scheme.notice("hi", now=BEFORE)["title"])

    def test_plan_shows_the_price_without_subsidy(self):
        r = call("POST", "/plan", HOME)
        n = r["scheme"]["no_subsidy"]
        self.assertEqual(n["cost"], r["gross_cost"])
        self.assertGreater(n["payback_years"], r["payback_years"])
        self.assertIn("₹1,98,000", n["text"])
        self.assertEqual([scheme._indian(x) for x in (950, 66000, 1234567)], ["950", "66,000", "12,34,567"])

    def test_same_payback_rule_as_the_planner(self):
        r = call("POST", "/plan", HOME)
        self.assertAlmostEqual(scheme._years_to_repay(r["net_cost"], r), r["payback_years"], delta=0.1)

    def test_checklist_and_surya_say_it_too(self):
        self.assertTrue(call("GET", "/paperwork", params={"state": "delhi"})["scheme"]["title"])
        title = scheme.notice("en")["title"]
        ask = lambda q: surya.chat([{"role": "user", "text": q}], {}, "en")["reply"]
        self.assertIn(title, ask("How much subsidy for 3 kW in Delhi?"))
        self.assertNotIn(title, ask("How do I clean panels safely?"))

    def test_switch_takes_it_off_and_leaves_the_plan_alone(self):
        on = call("POST", "/plan", HOME)
        with mock.patch.object(scheme, "NOTICE_ON", False):
            off = call("POST", "/plan", HOME)
            self.assertNotIn("PM Surya Ghar applications", surya.chat([{"role": "user", "text": "How much subsidy for 3 kW in Delhi?"}], {}, "en")["reply"])
        self.assertIsNone(off["scheme"])
        for r in (on, off):
            r.pop("scheme"), r.pop("plan_id")
        self.assertEqual(on, off)


if __name__ == "__main__":
    unittest.main()
