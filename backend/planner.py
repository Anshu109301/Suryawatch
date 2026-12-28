"""Plan mode: size, cost, subsidy, savings and payback for a rooftop solar system.

Every rupee figure comes from a documented rule or an assumption the user can override.
State tariffs, free-unit schemes, state subsidies and incentives live in states.py (Delhi, Uttar Pradesh,
Haryana, Punjab; checked Oct 2026). Common to all:
* PM Surya Ghar central subsidy: Rs 30,000/kW for the first 2 kW, Rs 18,000 for the 3rd kW,
  capped at Rs 78,000 (PIB, Mar 2025).
* CEA CO2 baseline: 0.727 kg CO2 per kWh (FY 2023-24 weighted average).
"""
from __future__ import annotations

import calendar
import math

import discoms
import states
from i18n import lang_of, tr
from weather import monthly_ghi

SLABS = states.Delhi.slabs  # DERC domestic slabs (kept for code that wants Delhi's tariff)
M2_PER_KW = 10.0            # shade-free roof area needed per kW (MNRE rule of thumb)
PANEL_W = 550               # a common rooftop module today; the plan is sized in whole panels of this size
MIN_PANELS = 2              # 1.1 kW, about the smallest rooftop system vendors install
MAX_KW = 10.0               # the residential range the Delhi incentive covers
TILT_GAIN = 1.08            # annual gain of a tilted, south-facing panel over flat ground
PLAN_PR = 0.77              # whole-system performance ratio incl. heat losses, for planning
DEGRADATION = 0.005         # panel output lost per year
CO2_KG_PER_KWH = 0.727
DEFAULT_COST_PER_KW = 60000.0
DEFAULT_EXPORT_RATE = 3.0   # Rs per surplus unit credited under net metering (assumption)
LIFETIME_YEARS = 25


def energy_charge(units: float) -> float:
    """Monthly energy charge (Rs) on DERC domestic slabs."""
    return states.slab_charge(units, SLABS)


def delhi_subsidised(units: float, bill: float) -> float:
    """Bill after the Delhi Government domestic power subsidy."""
    if units <= 200:
        return 0.0
    if units <= 400:
        return bill - min(0.5 * bill, 800.0)
    return bill


def units_from_bill(bill: float, state=None) -> float:
    """Monthly bill (Rs, energy charges after the state's free-unit scheme) -> units.

    Schemes like Delhi's jump at a limit (400 units cost Rs 750, 401 cost about Rs 1,506); a bill inside such a
    jump gives the units at the limit.
    """
    charge = states.get(state).bill
    lo, hi = 0.0, 20000.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if charge(mid) < bill:
            lo = mid
        else:
            hi = mid
    return round(hi, 0)


def central_subsidy(kw: float) -> float:
    return min(30000.0 * min(kw, 2.0) + 18000.0 * max(0.0, min(kw - 2.0, 1.0)), 78000.0)


def delhi_capital_subsidy(kw: float) -> float:
    return states.get("delhi").subsidy(kw)


def gbi_rate(kw: float) -> float:
    """Delhi's generation-based incentive (Rs per unit made, first 5 years)."""
    return states.get("delhi").gbi_rate(kw)


def monthly_yield_per_kwp(lat: float, lon: float) -> tuple[list[float], str]:
    """Units one kW of panels makes in each month (Jan..Dec) at this place, and the data source."""
    ghi, source = monthly_ghi(lat, lon)
    days = [calendar.monthrange(2026, m)[1] for m in range(1, 13)]
    return [g * d * TILT_GAIN * PLAN_PR for g, d in zip(ghi, days)], source


def _setting(req: dict, key: str, default: float) -> float:
    """An optional number: the default only when it is missing, so an explicit 0 is kept."""
    value = req.get(key)
    return default if value in (None, "") else float(value)


def plan(req: dict) -> dict:
    lat, lon = float(req["lat"]), float(req["lon"])
    st = states.get(req.get("state"))
    income = states.income_band(req.get("income"))
    usable_fraction = _setting(req, "usable_fraction", 0.7)
    roof_area = float(req.get("roof_area_m2") or 0)
    if roof_area <= 0:
        raise ValueError("Roof area must be more than 0 square metres.")
    if req.get("monthly_units"):
        units = float(req["monthly_units"])
    elif req.get("monthly_bill"):
        units = units_from_bill(float(req["monthly_bill"]), st.key)
    else:
        raise ValueError("Enter your monthly units or your monthly bill.")
    if units <= 0:
        raise ValueError("Monthly units must be more than 0.")
    cost_per_kw = _setting(req, "cost_per_kw", DEFAULT_COST_PER_KW)
    export_rate = _setting(req, "export_rate", DEFAULT_EXPORT_RATE)
    if not 0 < usable_fraction <= 1:
        raise ValueError("The usable share of the roof must be between 1% and 100%.")
    if cost_per_kw <= 0 or export_rate < 0:
        raise ValueError("Cost per kW must be more than 0, and the export rate can't be negative.")

    kwh_per_kwp, ghi_source = monthly_yield_per_kwp(lat, lon)
    yearly_per_kwp = sum(kwh_per_kwp)

    usable_area = roof_area * usable_fraction
    max_by_roof = usable_area / M2_PER_KW
    need_kw = units * 12 / yearly_per_kwp
    limited_by = "roof" if max_by_roof < need_kw else "usage"
    # size in whole panels, so the kW shown is exactly panels x 550 W (no rounding to 0.5 or 1 kW)
    fits = math.floor(max_by_roof * 1000 / PANEL_W + 1e-9)
    wanted = max(MIN_PANELS, round(need_kw * 1000 / PANEL_W))
    panels = min(fits, wanted, math.floor(MAX_KW * 1000 / PANEL_W))
    if panels < MIN_PANELS:
        raise ValueError(f"The usable roof ({usable_area:.0f} m2) fits less than 1 kW of panels.")
    kw = round(panels * PANEL_W / 1000, 2)

    gross_cost = kw * cost_per_kw
    sub_central = min(central_subsidy(kw), gross_cost)      # never more than the system costs
    sub_state = min(st.subsidy(kw, income), max(gross_cost - sub_central, 0.0))
    net_cost = gross_cost - sub_central - sub_state

    months, billed = [], []
    for m in range(12):
        gen = kw * kwh_per_kwp[m]
        net_units = units - gen
        before = st.bill(units)
        after = st.bill(max(net_units, 0.0))
        billed.append(max(net_units, 0.0))
        export_credit = max(-net_units, 0.0) * export_rate
        gbi = gen * st.gbi_rate(kw)
        months.append({
            "month": calendar.month_abbr[m + 1],
            "generation_kwh": round(gen, 1),
            "consumption_kwh": round(units, 1),
            "bill_before": round(before, 0),
            "bill_after": round(after, 0),
            "export_credit": round(export_credit, 0),
            "gbi": round(gbi, 0),
        })

    bill_saving_y1 = sum(mo["bill_before"] - mo["bill_after"] + mo["export_credit"] for mo in months)
    gbi_y1 = sum(mo["gbi"] for mo in months)
    yearly_gen = sum(mo["generation_kwh"] for mo in months)

    cumulative, payback, lifetime = 0.0, None, 0.0
    for year in range(1, LIFETIME_YEARS + 1):
        factor = (1 - DEGRADATION) ** (year - 1)
        benefit = bill_saving_y1 * factor + (gbi_y1 * factor if year <= 5 else 0.0)
        if payback is None and cumulative + benefit >= net_cost:
            payback = year - 1 + (net_cost - cumulative) / benefit
        cumulative += benefit
        lifetime += benefit

    L = lang_of(req.get("lang"))
    notes = []
    load = req.get("sanctioned_load_kw")
    try:
        load = float(load) if load not in (None, "") else None
    except (TypeError, ValueError):
        load = None
    if load and kw > load:
        notes.append(tr(L, "plan.load", load=f"{load:g}", kw=f"{kw:g}"))
    notes.extend(st.notes(L, units, billed, kw, income))
    if limited_by == "roof":
        notes.append(tr(L, "plan.roof"))

    return {
        "inputs": {"lat": lat, "lon": lon, "roof_area_m2": roof_area, "usable_area_m2": round(usable_area, 1),
                   "monthly_units": units, "state": st.key, "income": income,
                   "cost_per_kw": cost_per_kw, "export_rate": export_rate},
        "system_kw": kw,
        "panels_approx": panels,
        "limited_by": limited_by,
        "yearly_generation_kwh": round(yearly_gen, 0),
        "yield_kwh_per_kwp": round(yearly_per_kwp, 0),
        "gross_cost": round(gross_cost, 0),
        "central_subsidy": round(sub_central, 0),
        "state_subsidy": round(sub_state, 0),
        "state_name": st.name[L],
        "rules": states.view(st.key, L),
        "discom": discoms.locate(st.key, req.get("district"), req.get("place"), L),
        "net_cost": round(net_cost, 0),
        "yearly_bill_saving": round(bill_saving_y1, 0),
        "yearly_gbi_first5": round(gbi_y1, 0),
        "monthly_benefit_avg": round((bill_saving_y1 + gbi_y1) / 12, 0),
        "payback_years": round(payback, 1) if payback is not None else None,
        "lifetime_benefit_25y": round(lifetime, 0),
        "co2_tonnes_per_year": round(yearly_gen * CO2_KG_PER_KWH / 1000, 2),
        "months": months,
        "sunlight_source": ghi_source,
        "notes": notes,
        "assumptions": [
            tr(L, "as.roof", m2=f"{M2_PER_KW:.0f}", pct=f"{int(usable_fraction * 100)}"),
            tr(L, "as.pr", pr=PLAN_PR, tilt=TILT_GAIN, deg=f"{DEGRADATION * 100:.1f}"),
            tr(L, "as.cost", cost=f"{cost_per_kw:,.0f}"),
            st.tariff_text(L),
            tr(L, "as.export", rate=f"{export_rate:.1f}"),
        ],
    }
