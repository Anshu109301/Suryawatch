"""The electricity company is worked out from the map's district and locality, never guessed silently."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import discoms  # noqa: E402


def name(*a):
    return discoms.locate(*a)["key"]


class DiscomTests(unittest.TestCase):
    def test_delhi_zones_by_district(self):
        assert name("delhi", "North West Delhi", "") == "tpddl"
        assert name("delhi", "North Delhi", "") == "tpddl"
        assert name("delhi", "North East Delhi", "") == "bypl"
        assert name("delhi", "East Delhi", "") == "bypl"
        assert name("delhi", "Shahdara", "") == "bypl"
        assert name("delhi", "Central Delhi", "") == "bypl"
        assert name("delhi", "South West Delhi", "") == "brpl"
        assert name("delhi", "South East Delhi", "") == "brpl"
        assert name("delhi", "West Delhi", "") == "brpl"

    def test_delhi_localities_win_over_districts(self):
        assert name("delhi", "Central Delhi", "Patel Nagar") == "bypl"
        assert name("delhi", "North West Delhi", "Rohini Sector 7") == "tpddl"
        assert name("delhi", "New Delhi", "Connaught Place") == "ndmc"
        assert name("delhi", "New Delhi", "Vasant Vihar") == "brpl"
        assert name("delhi", "South West Delhi", "Delhi Cantonment") == "mes"

    def test_new_delhi_without_a_locality_is_not_guessed(self):
        r = discoms.locate("delhi", "New Delhi", "")
        assert r["key"] is None and r["basis"] == "unknown"
        assert set(r["others"]) == {"NDMC", "BSES Rajdhani", "MES (Delhi Cantonment)"}

    def test_haryana_by_district(self):
        assert name("haryana", "Gurugram District", "Sector 45") == "dhbvn"
        assert name("haryana", "Faridabad", "") == "dhbvn"
        assert name("haryana", "Panipat", "") == "uhbvn"
        assert name("haryana", "", "Sonipat") == "uhbvn"
        assert discoms.locate("haryana", "Gurugram", "")["sure"] is True

    def test_punjab_is_one_company(self):
        r = discoms.locate("punjab", None, None)
        assert r["key"] == "pspcl" and r["basis"] == "state" and r["others"] == []

    def test_up_ncr(self):
        assert name("up", "Gautam Buddha Nagar", "Noida Sector 62") == "pvvnl"
        assert name("up", "Gautam Buddha Nagar", "Greater Noida") == "npcl"
        assert name("up", "Ghaziabad", "Indirapuram") == "pvvnl"
        assert name("up", "Gorakhpur", "") is None

    def test_delhi_answer_says_check_the_bill_and_lists_others(self):
        r = discoms.locate("delhi", "North West Delhi", "Rohini", "en")
        assert r["name"] == "Tata Power-DDL" and r["sure"] is False
        assert "bill" in r["note"] and "Rohini" in r["note"]
        assert "BSES Rajdhani" in r["others"] and "Tata Power-DDL" not in r["others"]
        hi = discoms.locate("delhi", "North West Delhi", "Rohini", "hi")
        assert hi["name"] == "टाटा पावर-DDL" and "बिल" in hi["note"]

    def test_unknown_state_has_no_company(self):
        r = discoms.locate("other", "Mumbai Suburban", "Andheri")
        assert r["key"] is None and r["others"] == []

    def test_plan_carries_the_company(self):
        import planner
        with mock.patch.object(planner, "monthly_yield_per_kwp", lambda lat, lon: ([120.0] * 12, "test")):
            r = planner.plan({"lat": 28.72, "lon": 77.11, "roof_area_m2": 56, "state": "delhi", "monthly_units": 450,
                              "district": "North West Delhi", "place": "Rohini"})
            assert r["discom"]["key"] == "tpddl"
            r2 = planner.plan({"lat": 28.72, "lon": 77.11, "roof_area_m2": 56, "state": "delhi", "monthly_units": 450})
            assert r2["discom"]["key"] is None and len(r2["discom"]["others"]) == 5


if __name__ == "__main__":
    unittest.main()
