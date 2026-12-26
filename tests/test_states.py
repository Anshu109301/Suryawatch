"""Offline tests for state rules: tariffs, free-unit schemes, state subsidies and the 'Rules in your state' card."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ.pop("TABLE_NAME", None)
os.environ.pop("PHOTO_BUCKET", None)

import api      # noqa: E402
import planner  # noqa: E402
import pool     # noqa: E402
import states   # noqa: E402
import store    # noqa: E402
import weather  # noqa: E402

HOME = {"lat": 28.6, "lon": 77.2, "roof_area_m2": 80}


class TariffTests(unittest.TestCase):
    def test_delhi_free_units_and_half_off(self):
        d = states.get("delhi")
        self.assertEqual(d.bill(200), 0)
        self.assertEqual(d.energy_charge(300), 600 + 450)
        self.assertEqual(d.bill(300), 1050 - 525)                 # 50% off, under the Rs 800 cap
        self.assertEqual(d.bill(400), 1500 - 750)
        self.assertEqual(d.bill(500), d.energy_charge(500))

    def test_up_slabs(self):
        up = states.get("up")
        self.assertEqual(up.bill(150), 150 * 5.5)
        self.assertEqual(up.bill(400), 150 * 5.5 + 150 * 6 + 100 * 6.5)
        self.assertEqual(up.bill(600), 150 * 5.5 + 150 * 6 + 200 * 6.5 + 100 * 7)

    def test_haryana_small_and_large_homes(self):
        hr = states.get("haryana")
        self.assertAlmostEqual(hr.bill(100), 50 * 2.2 + 50 * 2.7)
        self.assertAlmostEqual(hr.bill(101), 101 * 2.95)            # above 100 units, the other slab table from unit 1
        self.assertAlmostEqual(hr.bill(400), 150 * 2.95 + 150 * 5.25 + 100 * 6.45)

    def test_punjab_300_free_then_every_unit(self):
        pb = states.get("punjab")
        self.assertEqual(pb.bill(300), 0)
        self.assertAlmostEqual(pb.bill(301), 300 * 4.25 + 7.05)    # cross by one unit, pay for all of them
        self.assertAlmostEqual(pb.bill(500), 300 * 4.25 + 200 * 7.05)

    def test_names_and_fallbacks(self):
        self.assertEqual(states.get(None).key, "delhi")
        self.assertEqual(states.get("Uttar Pradesh").key, "up")
        self.assertEqual(states.get("HARYANA").key, "haryana")
        self.assertEqual(states.get("kerala").key, "other")


class SubsidyTests(unittest.TestCase):
    def test_state_top_ups(self):
        self.assertEqual(states.get("delhi").subsidy(2.2), 57200)
        self.assertEqual(states.get("delhi").subsidy(5), 78000)
        self.assertEqual(states.get("up").subsidy(1.1), 16500)
        self.assertEqual(states.get("up").subsidy(3.3), 30000)
        self.assertEqual(states.get("punjab").subsidy(3.3), 0)
        self.assertEqual(states.get("other").subsidy(3.3), 0)

    def test_haryana_depends_on_income(self):
        hr = states.get("haryana")
        self.assertEqual(hr.subsidy(2.2, "below_1.8"), 50000)
        self.assertEqual(hr.subsidy(1.1, "1.8_to_3"), 11000)
        self.assertEqual(hr.subsidy(3.3, "1.8_to_3"), 20000)
        self.assertEqual(hr.subsidy(3.3, "above_3"), 0)
        self.assertEqual(hr.subsidy(3.3, None), 0)

    def test_no_generation_incentive_for_new_homes(self):
        # Delhi's Rs 3 / Rs 2 a unit incentive is paid upfront for new homes since Sept 2026
        for k in ("delhi", "up", "haryana", "punjab", "other"):
            self.assertEqual(states.get(k).gbi_rate(3.3), 0)

    def test_delhi_free_route_note(self):
        notes = states.get("delhi").notes("en", 350, [0] * 12, 2.2, None)
        self.assertTrue(any("free rooftop solar" in n for n in notes))
        self.assertFalse(any("free rooftop solar" in n for n in states.get("delhi").notes("en", 450, [0] * 12, 3.3, None)))


class PlanTests(unittest.TestCase):
    def setUp(self):
        self._ghi = planner.monthly_ghi
        planner.monthly_ghi = lambda lat, lon: (list(weather.DELHI_FALLBACK_GHI), "test")

    def tearDown(self):
        planner.monthly_ghi = self._ghi

    def test_each_state_adds_up(self):
        for k in ("delhi", "up", "haryana", "punjab", "other"):
            r = planner.plan({**HOME, "monthly_units": 450, "state": k})
            self.assertEqual(r["inputs"]["state"], k)
            self.assertEqual(r["net_cost"], r["gross_cost"] - r["central_subsidy"] - r["state_subsidy"])
            self.assertEqual(r["rules"]["key"], k)
            self.assertTrue(r["rules"]["laws"])
        self.assertEqual(planner.plan({**HOME, "monthly_units": 450, "state": "up"})["state_subsidy"], 30000)

    def test_haryana_low_income_gets_more_and_a_note_otherwise(self):
        rich = planner.plan({**HOME, "monthly_units": 300, "state": "haryana"})
        poor = planner.plan({**HOME, "monthly_units": 300, "state": "haryana", "income": "below_1.8"})
        self.assertEqual(rich["state_subsidy"], 0)
        self.assertTrue(any("1.8 lakh" in n for n in rich["notes"]))
        self.assertEqual(poor["state_subsidy"], 50000)
        self.assertLess(poor["payback_years"], rich["payback_years"])
        self.assertGreaterEqual(poor["net_cost"], 0)

    def test_state_subsidy_never_makes_cost_negative(self):
        r = planner.plan({**HOME, "monthly_units": 150, "state": "haryana", "income": "below_1.8", "cost_per_kw": 40000})
        self.assertEqual(r["net_cost"], 0)

    def test_punjab_free_units_change_the_picture(self):
        small = planner.plan({**HOME, "monthly_units": 250, "state": "punjab"})
        big = planner.plan({**HOME, "monthly_units": 450, "state": "punjab"})
        self.assertTrue(all(m["bill_before"] == 0 for m in small["months"]))
        self.assertTrue(any("300 free units" in n for n in small["notes"]))
        self.assertTrue(any("PSPCL" in n for n in big["notes"]))       # solar brings billed units under 300
        self.assertGreater(big["yearly_bill_saving"], 25000)

    def test_bill_to_units_uses_the_state_tariff(self):
        r = planner.plan({**HOME, "monthly_bill": 150 * 5.5 + 150 * 6 + 100 * 6.5, "state": "up"})
        self.assertAlmostEqual(r["inputs"]["monthly_units"], 400, delta=1)

    def test_hindi_card(self):
        r = planner.plan({**HOME, "monthly_units": 450, "state": "punjab", "lang": "hi"})
        self.assertEqual(r["rules"]["name"], "पंजाब")
        self.assertIn("PSPCL", r["notes"][0])

    def test_other_state_says_so(self):
        r = planner.plan({**HOME, "monthly_units": 450, "state": "other"})
        self.assertTrue(any("doesn't have your state's rules" in n for n in r["notes"]))


class PoolStateTests(unittest.TestCase):
    def setUp(self):
        self._ghi = planner.monthly_ghi
        planner.monthly_ghi = lambda lat, lon: (list(weather.DELHI_FALLBACK_GHI), "test")

    def tearDown(self):
        planner.monthly_ghi = self._ghi

    def test_virtual_net_metering_warning_outside_delhi(self):
        members = [{"name": "A", "monthly_units": 450}, {"name": "B", "monthly_units": 350}]
        delhi = pool.plan({**HOME, "members": members, "state": "delhi"})
        up = pool.plan({**HOME, "members": members, "state": "up"})
        self.assertTrue(delhi["vnm"])
        self.assertFalse(any("could not confirm" in n for n in delhi["notes"]))
        self.assertFalse(up["vnm"])
        self.assertIn("could not confirm", up["notes"][0])
        self.assertEqual(up["inputs"]["state"], "up")

    def test_punjab_free_units_flag(self):
        members = [{"name": "Big", "monthly_units": 600}, {"name": "Small", "monthly_units": 250}]
        r = pool.plan({**HOME, "members": members, "state": "punjab", "split": "equal"})
        self.assertTrue(any("Small uses 300 units or less" in n for n in r["notes"]))


class StateApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        store._LOCAL_DIR = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, path, params=None):
        ev = {"requestContext": {"http": {"method": "GET"}}, "rawPath": path, "queryStringParameters": params, "body": None}
        r = api.handler(ev, None)
        return r["statusCode"], json.loads(r["body"])

    def test_list_and_one_state(self):
        code, body = self.call("/states")
        self.assertEqual(code, 200)
        self.assertEqual({s["key"] for s in body["states"]}, {"delhi", "up", "haryana", "punjab", "other"})
        code, body = self.call("/states/haryana", {"lang": "hi", "kw": "3.3", "income": "1.8_to_3"})
        self.assertEqual(code, 200, body)
        self.assertEqual(body["name"], "हरियाणा")
        self.assertEqual(body["state_subsidy"], 20000)
        self.assertTrue(all(law["title"] and law["source"] for law in body["laws"]))

    def test_unknown_state_is_other(self):
        code, body = self.call("/states/goa")
        self.assertEqual((code, body["key"]), (200, "other"))


if __name__ == "__main__":
    unittest.main()
