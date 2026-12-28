"""The money side of a plan over 25 years: upkeep, a new inverter, a loan, and a cautious case.

The headline payback in planner.py stays as it is: this adds the costs it leaves out. Every rate below is a planning
assumption, sent to the app and shown to the user. Electricity prices are kept flat: a rise would add to the saving.
To take the section off, set FINANCE_ON = False.
"""
from __future__ import annotations

import planner

FINANCE_ON = True
# Checked 28 December 2026.
UPKEEP_PER_KW = 1000.0       # Rs a year. CEEW: 1-2% of the system's cost; yearly contracts start near this
INVERTER_PER_KW = 10000.0    # Rs to replace the inverter once: 3 kW ones sell for about Rs 18,000 to 38,000
INVERTER_YEAR = 12           # string inverters last 10 to 15 years
DISCOUNT = 0.08              # what the money could earn elsewhere, a year
# PM Surya Ghar loans up to 3 kW and Rs 2 lakh are at the RBI repo rate + 0.5% (repo 6% since 4 December 2026).
# Bigger ones are at SBI's EBLR (8.65% from 15 December 2026). Both move when the repo rate does.
LOAN_RATE_SMALL, LOAN_RATE_BIG = 0.065, 0.0865
SMALL_LOAN_KW, SMALL_LOAN_MAX = 3.0, 200000
LOAN_YEARS, LOAN_SHARE = 10, 0.9
CAUTIOUS = 0.9               # the cautious case saves 10% less every year


def yearly_flows(plan: dict, scale: float = 1.0) -> list[float]:
    """Net rupees each year: index 0 is the price paid, 1 to 25 the benefit less upkeep and the new inverter."""
    kw = plan["system_kw"]
    flows = [-float(plan["net_cost"])]
    for year in range(1, planner.LIFETIME_YEARS + 1):
        benefit = plan["yearly_bill_saving"] + (plan["yearly_gbi_first5"] if year <= 5 else 0)
        cost = UPKEEP_PER_KW * kw + (INVERTER_PER_KW * kw if year == INVERTER_YEAR else 0)
        flows.append(benefit * scale * (1 - planner.DEGRADATION) ** (year - 1) - cost)
    return flows


def npv(flows: list[float], rate: float) -> float:
    return sum(f / (1 + rate) ** i for i, f in enumerate(flows))


def irr(flows: list[float]) -> float | None:
    """The yearly return at which npv is zero, or None when nothing is paid or the money never comes back."""
    if flows[0] >= 0 or sum(flows) <= 0:
        return None
    lo, hi = 0.0, 10.0
    if npv(flows, hi) > 0:
        return None                          # above 1000% a year the figure means nothing
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if npv(flows, mid) > 0 else (lo, mid)
    return lo


def payback(flows: list[float]) -> float | None:
    """The year after which the total stays above zero, so a later inverter bill can't undo it."""
    total, result = flows[0], 0.0 if flows[0] >= 0 else None
    for year, f in enumerate(flows[1:], 1):
        before, total = total, total + f
        if total < 0:
            result = None
        elif before < 0:
            result = year - 1 + (-before) / f
    return None if result is None else round(result, 1)


def loan_rate(kw: float, amount: float) -> float:
    return LOAN_RATE_SMALL if kw <= SMALL_LOAN_KW and amount <= SMALL_LOAN_MAX else LOAN_RATE_BIG


def emi(amount: float, rate: float, years: int = LOAN_YEARS) -> float:
    m = rate / 12
    return amount * m / (1 - (1 + m) ** (-years * 12))


def details(plan: dict) -> dict | None:
    if not FINANCE_ON:
        return None

    def case(scale):
        flows = yearly_flows(plan, scale)
        r = irr(flows)
        return {"payback_years": payback(flows), "net_gain_25y": round(sum(flows)),
                "value_today": round(npv(flows, DISCOUNT)), "yearly_return_pct": round(r * 100, 1) if r is not None else None}

    loan = plan["net_cost"] * LOAN_SHARE
    rate = loan_rate(plan["system_kw"], loan)
    monthly = emi(loan, rate)
    return {
        "expected": case(1.0), "cautious": case(CAUTIOUS),
        "loan": {"amount": round(loan), "emi": round(monthly), "months": LOAN_YEARS * 12,
                 "interest": round(monthly * LOAN_YEARS * 12 - loan)} if loan > 0 else None,
        "assumptions": {"upkeep_year": round(UPKEEP_PER_KW * plan["system_kw"]), "inverter": round(INVERTER_PER_KW * plan["system_kw"]),
                        "inverter_year": INVERTER_YEAR, "discount_pct": DISCOUNT * 100, "loan_rate_pct": round(rate * 100, 2),
                        "loan_years": LOAN_YEARS, "loan_share_pct": round(LOAN_SHARE * 100), "cautious_pct": round((1 - CAUTIOUS) * 100)},
    }
