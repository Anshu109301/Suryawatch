"""Offline tests for the 25-year money details."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import finance  # noqa: E402

PLAN = {"system_kw": 3.0, "net_cost": 42000, "yearly_bill_saving": 12000, "yearly_gbi_first5": 0}


class FinanceTests(unittest.TestCase):
    def test_known_values(self):
        self.assertAlmostEqual(finance.npv([-100, 110], 0.10), 0, places=6)
        self.assertAlmostEqual(finance.irr([-100, 110]), 0.10, places=6)
        self.assertAlmostEqual(finance.emi(100000, 0.12, 1), 8884.88, places=2)

    def test_costs_are_taken_out(self):
        f = finance.yearly_flows(PLAN)
        self.assertEqual((len(f), f[0], f[1]), (26, -42000, 12000 - 3000))
        self.assertLess(f[finance.INVERTER_YEAR], f[finance.INVERTER_YEAR + 1])

    def test_payback_waits_until_the_total_stays_positive(self):
        self.assertEqual(finance.payback([-100, 50, 50, 50]), 2.0)
        self.assertEqual(finance.payback([-100, 120, -50, 60]), 2.5)      # the inverter bill undoes year 1
        self.assertIsNone(finance.payback([-100, 10, 10]))
        self.assertEqual(finance.payback([0, 10]), 0.0)

    def test_cautious_case_is_worse(self):
        d = finance.details(PLAN)
        for key in ("net_gain_25y", "value_today", "yearly_return_pct"):
            self.assertLess(d["cautious"][key], d["expected"][key])
        self.assertGreater(d["cautious"]["payback_years"], d["expected"]["payback_years"])

    def test_plans_that_never_pay_or_cost_nothing(self):
        never = finance.details({**PLAN, "yearly_bill_saving": 0})
        self.assertEqual((never["expected"]["payback_years"], never["expected"]["yearly_return_pct"]), (None, None))
        free = finance.details({**PLAN, "net_cost": 0})
        self.assertEqual((free["loan"], free["expected"]["yearly_return_pct"]), (None, None))

    def test_loan_rate_depends_on_size_and_amount(self):
        self.assertEqual(finance.details(PLAN)["assumptions"]["loan_rate_pct"], 6.5)
        self.assertEqual(finance.details({**PLAN, "system_kw": 3.3})["assumptions"]["loan_rate_pct"], 8.65)
        self.assertEqual(finance.details({**PLAN, "net_cost": 300000})["assumptions"]["loan_rate_pct"], 8.65)

    def test_switch(self):
        with mock.patch.object(finance, "FINANCE_ON", False):
            self.assertIsNone(finance.details(PLAN))


if __name__ == "__main__":
    unittest.main()
