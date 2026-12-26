"""Offline tests for Solar Pooling: shares, cost split, the best split, and the fair-share record."""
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
import store    # noqa: E402
import weather  # noqa: E402

BUILDER_FLOOR = {
    "lat": 28.72, "lon": 77.11, "roof_area_m2": 90, "state": "delhi", "roof_owner": 3,
    "members": [{"name": "Ground floor", "monthly_units": 520}, {"name": "First floor", "monthly_units": 450},
                {"name": "Second floor", "monthly_units": 380}, {"name": "Top floor", "monthly_units": 300}],
}


class PoolMathTests(unittest.TestCase):
    def setUp(self):
        self._ghi = planner.monthly_ghi
        planner.monthly_ghi = lambda lat, lon: (list(weather.DELHI_FALLBACK_GHI), "test")

    def tearDown(self):
        planner.monthly_ghi = self._ghi

    def test_whole_percents_add_to_100(self):
        for shares in ([1 / 3] * 3, [0.355, 0.2773, 0.2185, 0.1492], [0.5, 0.5], [1.0, 0.0]):
            self.assertEqual(sum(pool.whole_percents(shares)), 100)

    def test_split_rupees_adds_up(self):
        self.assertEqual(sum(pool.split_rupees(363000, [1 / 3] * 3)), 363000)
        self.assertEqual(sum(pool.split_rupees(254100.4, [0.32, 0.27, 0.23, 0.18])), 254100)

    def test_usage_split(self):
        r = pool.plan({**BUILDER_FLOOR, "split": "usage"})
        self.assertEqual(r["families"], 4)
        self.assertAlmostEqual(r["system_kw"], r["panels"] * 0.55, places=2)
        self.assertEqual(sum(m["pays"] for m in r["members"]), r["net_cost"])
        self.assertEqual(sum(m["share_pct"] for m in r["members"]), 100)
        shares = [m["share"] for m in r["members"]]
        self.assertGreater(shares[0], shares[3])            # the biggest user gets the biggest share
        self.assertEqual(r["subsidy"], 0)                   # no subsidy assumed for shared systems
        self.assertEqual(r["limited_by"], "roof")
        self.assertTrue(r["members"][3]["roof_owner"])
        self.assertGreater(r["extra_kw"], 0)                # pooling fills more of the roof than the owner alone

    def test_equal_and_money_split(self):
        r = pool.plan({**BUILDER_FLOOR, "split": "equal"})
        self.assertEqual([m["share_pct"] for m in r["members"]], [25, 25, 25, 25])
        money = [dict(m, money=x) for m, x in zip(BUILDER_FLOOR["members"], [60000, 50000, 40000, 30000])]
        r = pool.plan({**BUILDER_FLOOR, "split": "money", "members": money})
        self.assertEqual([m["share_pct"] for m in r["members"]], [33, 28, 22, 17])
        self.assertTrue(any("Raise" in n for n in r["notes"]))     # 1.8 lakh listed, the system costs more

    def test_money_split_needs_money(self):
        with self.assertRaises(ValueError):
            pool.plan({**BUILDER_FLOOR, "split": "money"})

    def test_best_split_saves_at_least_as_much(self):
        totals = {s: pool.plan({**BUILDER_FLOOR, "split": s})["yearly_saving"] for s in ("usage", "equal", "best")}
        self.assertGreaterEqual(totals["best"], totals["usage"])
        self.assertGreaterEqual(totals["best"], totals["equal"])

    def test_best_split_skips_a_family_that_saves_nothing(self):
        members = [{"name": "Big user", "monthly_units": 700}, {"name": "Free 200", "monthly_units": 150}]
        r = pool.plan({**BUILDER_FLOOR, "members": members, "roof_owner": 1, "split": "best"})
        self.assertEqual(r["members"][1]["share_pct"], 0)
        self.assertIsNone(r["members"][1]["payback_years"])
        self.assertTrue(any("no share" in n for n in r["notes"]))

    def test_delhi_free_units_note(self):
        members = [{"name": "A", "monthly_units": 500}, {"name": "B", "monthly_units": 150}]
        r = pool.plan({**BUILDER_FLOOR, "members": members, "roof_owner": 0, "split": "equal"})
        self.assertTrue(any("200 units or less" in n for n in r["notes"]))

    def test_what_if_support_pays_back_faster(self):
        r = pool.plan({**BUILDER_FLOOR, "split": "usage"})
        w = r["what_if"]
        self.assertEqual(w["subsidy"], round((18000 + 11000) * r["system_kw"]))   # central + Delhi's society rate
        self.assertLess(w["payback_years"], r["payback_years"])
        self.assertEqual(sum(m["pays"] for m in w["members"]), w["net_cost"])

    def test_given_subsidy_lowers_cost(self):
        r = pool.plan({**BUILDER_FLOOR, "split": "usage", "subsidy": 50000})
        self.assertEqual(r["net_cost"], r["gross_cost"] - 50000)

    def test_validation(self):
        with self.assertRaises(ValueError):
            pool.plan({**BUILDER_FLOOR, "members": BUILDER_FLOOR["members"][:1]})
        with self.assertRaises(ValueError):
            pool.plan({**BUILDER_FLOOR, "members": [{"name": "A", "monthly_units": 0}, {"name": "B", "monthly_units": 100}]})
        with self.assertRaises(ValueError):
            pool.plan({**BUILDER_FLOOR, "roof_area_m2": 5})
        with self.assertRaises(ValueError):
            pool.plan({**BUILDER_FLOOR, "lat": None})

    def test_hindi_notes(self):
        r = pool.plan({**BUILDER_FLOOR, "split": "usage", "lang": "hi"})
        self.assertTrue(any("साझा छत" in n for n in r["notes"]))

    def test_financial_year(self):
        self.assertEqual(pool.financial_year("2026-10-30"), "2026-27")
        self.assertEqual(pool.financial_year("2027-03-31"), "2026-27")
        self.assertEqual(pool.financial_year("2027-04-01"), "2027-28")


class PoolApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        store._LOCAL_DIR = self.tmp.name
        self._ghi = planner.monthly_ghi
        planner.monthly_ghi = lambda lat, lon: (list(weather.DELHI_FALLBACK_GHI), "test")

    def tearDown(self):
        planner.monthly_ghi = self._ghi
        self.tmp.cleanup()

    def call(self, method, path, body=None, params=None):
        ev = {"requestContext": {"http": {"method": method}}, "rawPath": path,
              "queryStringParameters": params, "body": json.dumps(body) if body is not None else None}
        r = api.handler(ev, None)
        return r["statusCode"], (json.loads(r["body"]) if r["body"] else None)

    def make_pool(self):
        code, body = self.call("POST", "/pools", {**BUILDER_FLOOR, "split": "usage", "name": "Sharma building"})
        self.assertEqual(code, 200, body)
        return body

    def test_plan_route(self):
        code, body = self.call("POST", "/pools/plan", {**BUILDER_FLOOR, "split": "equal"})
        self.assertEqual(code, 200, body)
        self.assertEqual(len(body["members"]), 4)

    def test_plan_route_bad_request(self):
        code, body = self.call("POST", "/pools/plan", {**BUILDER_FLOOR, "members": []})
        self.assertEqual(code, 400)
        self.assertIn("families", body["error"])

    def test_create_and_view(self):
        p = self.make_pool()
        self.assertEqual(p["name"], "Sharma building")
        code, v = self.call("GET", f"/pools/{p['pool_id']}", params={"lang": "hi"})
        self.assertEqual(code, 200, v)
        self.assertEqual(v["ledger"]["next_cleaner"], 0)
        self.assertEqual(v["ledger"]["members"][0]["cost_due"], v["plan"]["members"][0]["pays"])
        self.assertIsNone(v["month"])

    def test_unknown_pool(self):
        self.assertEqual(self.call("GET", "/pools/abcdef1234")[0], 404)
        self.assertEqual(self.call("GET", "/pools/NOT-OK")[0], 404)

    def test_record(self):
        p = self.make_pool()
        pid, path = p["pool_id"], f"/pools/{p['pool_id']}/events"
        owed0 = p["ledger"]["members"][0]["cost_due"]
        self.assertEqual(self.call("POST", path, {"kind": "payment", "member": 0, "amount": 50000})[0], 200)
        code, v = self.call("POST", path, {"kind": "expense", "member": 1, "amount": 1000, "note": "Cleaning kit"})
        self.assertEqual(code, 200, v)
        code, v = self.call("POST", path, {"kind": "cleaning", "member": 0})
        book = v["ledger"]
        self.assertEqual(book["members"][0]["cost_due"], owed0 - 50000)
        self.assertEqual(sum(m["expense_balance"] for m in book["members"]), 0)   # what one paid, the others owe
        self.assertGreater(book["members"][1]["expense_balance"], 0)
        self.assertEqual(book["members"][0]["cleanings"], 1)
        self.assertNotEqual(book["next_cleaner"], 0)                               # someone else's turn
        self.assertEqual(len(v["events"]), 3)

    def test_share_changes(self):
        p = self.make_pool()
        path = f"/pools/{p['pool_id']}/events"
        code, v = self.call("POST", path, {"kind": "share_change", "shares": [30, 30, 20, 20]})
        self.assertEqual(code, 200, v)
        self.assertEqual(v["ledger"]["share_pcts"], [30, 30, 20, 20])
        self.call("POST", path, {"kind": "share_change", "shares": [25, 25, 25, 25]})
        code, v = self.call("POST", path, {"kind": "share_change", "shares": [40, 20, 20, 20]})
        self.assertEqual(v["ledger"]["share_changes_this_year"], 3)
        self.assertTrue(v["warnings"])
        code, body = self.call("POST", path, {"kind": "share_change", "shares": [50, 50, 10, 10]})
        self.assertEqual(code, 400)

    def test_record_validation(self):
        p = self.make_pool()
        path = f"/pools/{p['pool_id']}/events"
        self.assertEqual(self.call("POST", path, {"kind": "party"})[0], 400)
        self.assertEqual(self.call("POST", path, {"kind": "payment", "member": 9, "amount": 10})[0], 400)
        self.assertEqual(self.call("POST", path, {"kind": "payment", "member": 0})[0], 400)
        self.assertEqual(self.call("POST", path, {"kind": "note", "date": "2999-01-01"})[0], 400)

    def test_link_system_and_month_split(self):
        p = self.make_pool()
        code, s = self.call("POST", "/systems", {"name": "Pool roof", "lat": 28.72, "lon": 77.11, "kwp": 6.05,
                                                 "tilt": 20, "facing": 180})
        self.assertEqual(code, 200, s)
        sid = s["system_id"]
        month = pool._today()[:7]
        store.put(f"SYSTEM#{sid}", f"VERDICT#{month}-01", {"date": f"{month}-01", "actual_kwh": 24.0, "final": True})
        store.put(f"SYSTEM#{sid}", f"VERDICT#{month}-02", {"date": f"{month}-02", "actual_kwh": 26.0, "final": True})
        code, v = self.call("POST", f"/pools/{p['pool_id']}/link", {"system_id": f"https://x.app/?system={sid}#watch"})
        self.assertEqual(code, 200, v)
        self.assertEqual(v["system_id"], sid)
        self.assertEqual(v["month"]["units"], 50.0)
        self.assertAlmostEqual(sum(v["month"]["per_member"]), 50.0, delta=0.3)
        self.assertEqual(self.call("POST", f"/pools/{p['pool_id']}/link", {"system_id": "abcdef9999"})[0], 404)

    def test_impact_ignores_pools(self):
        self.make_pool()
        code, body = self.call("GET", "/impact")
        self.assertEqual(code, 200, body)


if __name__ == "__main__":
    unittest.main()
