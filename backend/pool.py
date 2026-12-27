"""Solar Pooling: 2-6 families share one rooftop system, its cost and its bill credit.

How it works in Delhi: under the DERC Group Net Metering and Virtual Net Metering guidelines, virtual net
metering adjusts one plant's units "across multiple electricity service connections of participating
consumers". The families agree on shares; the electricity company credits each connection its share.
Nothing is wired between homes.

Money follows simple, checkable rules:
* shares come from each family's use, the money each puts in, or equal parts;
* each family pays its share of the cost and gets the same share of the units;
* bills use the same DERC slabs and Delhi subsidy as Plan mode;
* no subsidy is assumed by default, because whether a shared system qualifies must be confirmed with the
  electricity company; the planner takes an expected amount if the families have one in writing.

Saved pools keep a fair-share record: payments towards the cost, shared expenses (split by share),
cleaning turns and share changes.

Store keys:
    POOL#<id> / META            the pool: name, inputs, plan, linked Watch system
    POOL#<id> / EVENT#<time>    a payment, expense, cleaning, share change or note
"""
from __future__ import annotations

import math
import re
from datetime import datetime

import discoms
import planner
import solar
import states
import store
from i18n import lang_of, tr

MIN_MEMBERS, MAX_MEMBERS = 2, 6
SOCIETY_RATE = 18000.0      # PM Surya Ghar CFA for housing societies' common facilities, per kW (what-if only)
SPLITS = ("usage", "money", "equal", "best")
POOL_MAX_KW = 30.0          # a few homes' worth; bigger shared plants are housing-society projects
EVENT_KINDS = ("payment", "expense", "cleaning", "share_change", "note")
SHARE_CHANGES_PER_YEAR = 2  # DERC draft amendment (2025): share changes up to twice in a financial year
LOW_BENEFIT_YEARS = 12


class NotFound(LookupError):
    pass


# --------------------------------------------------------------------------- helpers
def whole_percents(shares: list[float]) -> list[int]:
    """Whole-number percentages that add up to exactly 100 (largest remainder)."""
    raw = [s * 100 for s in shares]
    base = [math.floor(x) for x in raw]
    short = 100 - sum(base)
    order = sorted(range(len(raw)), key=lambda i: raw[i] - base[i], reverse=True)
    for i in order[:short]:
        base[i] += 1
    return base


def split_rupees(total: float, shares: list[float]) -> list[int]:
    """Split a rupee amount by shares into whole rupees that add up to the rounded total."""
    target = round(total)
    raw = [total * s for s in shares]
    base = [math.floor(x) for x in raw]
    short = target - sum(base)
    order = sorted(range(len(raw)), key=lambda i: raw[i] - base[i], reverse=True)
    for i in order[:max(0, short)]:
        base[i] += 1
    return base


def _num(value, default=None):
    if value in (None, ""):
        return default
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise ValueError("Numbers in the pool must be plain numbers.")
    if math.isnan(x) or math.isinf(x):
        raise ValueError("Numbers in the pool must be plain numbers.")
    return x


def clean_members(raw) -> list[dict]:
    if not isinstance(raw, list) or not (MIN_MEMBERS <= len(raw) <= MAX_MEMBERS):
        raise ValueError(f"A pool needs {MIN_MEMBERS} to {MAX_MEMBERS} families.")
    out = []
    for i, m in enumerate(raw):
        m = m if isinstance(m, dict) else {}
        name = re.sub(r"\s+", " ", str(m.get("name") or "").strip())[:40] or f"Family {i + 1}"
        units = _num(m.get("monthly_units"))
        if units is None or units <= 0 or units > 20000:
            raise ValueError("Each family needs its monthly units (more than 0).")
        money = _num(m.get("money"), 0.0)
        if money < 0:
            raise ValueError("The money a family puts in cannot be negative.")
        out.append({"name": name, "monthly_units": units, "money": money})
    return out


def _state(x) -> "states.State":
    """A state's rules from a State, a key, or (older callers) True for Delhi / False for any other state."""
    if isinstance(x, states.State):
        return x
    if isinstance(x, bool):
        return states.get("delhi" if x else "other")
    return states.get(x)


def best_shares(members: list[dict], panels: int, panel_gen: list[float], state,
                export_rate: float, steps_per_panel: int = 4) -> list[float]:
    """Shares that give the group the biggest total yearly saving from the roof.

    Exact search (dynamic programming) over quarter-panel steps. Bills are not straight lines: a family under
    Delhi's free 200 units, or in the 50%-off band, gains little from extra units, so its share goes where it
    saves more. Falls back to the usage split if that happens to save more."""
    st = _state(state)
    n, steps = len(members), panels * steps_per_panel
    unit_gen = [g / steps_per_panel for g in panel_gen]
    gain = [[member_year(m["monthly_units"], [g * k for g in unit_gen], st, export_rate)["saving"]
             for k in range(steps + 1)] for m in members]
    best = [0.0] + [-math.inf] * steps          # best[k]: biggest saving so far using k steps
    choice = []
    for i in range(n):
        nxt, pick = [-math.inf] * (steps + 1), [0] * (steps + 1)
        for k in range(steps + 1):
            for j in range(k + 1):
                if best[k - j] == -math.inf:
                    continue
                v = best[k - j] + gain[i][j]
                if v > nxt[k] + 1e-9:
                    nxt[k], pick[k] = v, j
        best = nxt
        choice.append(pick)
    count, k = [0] * n, steps
    for i in range(n - 1, -1, -1):
        count[i] = choice[i][k]
        k -= count[i]
    shares = [c / steps for c in count]
    usage = shares_for(members, "usage")
    total = lambda sh: sum(member_year(m["monthly_units"], [g * panels * sh[i] for g in panel_gen], st,
                                       export_rate)["saving"] for i, m in enumerate(members))
    return usage if total(usage) > total(shares) + 1e-6 else shares


def shares_for(members: list[dict], split: str) -> list[float]:
    if split == "usage":
        total = sum(m["monthly_units"] for m in members)
        return [m["monthly_units"] / total for m in members]
    if split == "money":
        total = sum(m["money"] for m in members)
        if total <= 0:
            raise ValueError("To split by money, enter how much each family puts in.")
        return [m["money"] / total for m in members]
    return [1 / len(members)] * len(members)


def member_year(units: float, credits: list[float], state, export_rate: float) -> dict:
    """One family's bills over a year with its monthly share of the pool's units credited."""
    st = _state(state)
    before = after = export = 0.0
    for credit in credits:
        net = units - credit
        b = st.bill(units)
        a = st.bill(max(net, 0.0))
        before += b
        after += a
        export += max(-net, 0.0) * export_rate
    return {"bill_before": before, "bill_after": after, "export_credit": export,
            "saving": before - after + export}


def payback_and_lifetime(cost: float, saving_y1: float, gbi_y1: float = 0.0) -> tuple[float | None, float]:
    cumulative, payback, lifetime = 0.0, None, 0.0
    for year in range(1, planner.LIFETIME_YEARS + 1):
        factor = (1 - planner.DEGRADATION) ** (year - 1)
        benefit = saving_y1 * factor + (gbi_y1 * factor if year <= 5 else 0.0)
        if payback is None and benefit > 0 and cumulative + benefit >= cost:
            payback = year - 1 + (cost - cumulative) / benefit
        cumulative += benefit
        lifetime += benefit
    if cost <= 0:
        payback = 0.0
    return payback, lifetime


# --------------------------------------------------------------------------- the pool planner
def plan(req: dict) -> dict:
    L = lang_of(req.get("lang"))
    lat, lon = _num(req.get("lat")), _num(req.get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Place the shared roof on the map, or type its latitude and longitude.")
    roof_area = _num(req.get("roof_area_m2"), 0.0)
    if roof_area <= 0:
        raise ValueError("Roof area must be more than 0 square metres.")
    usable_fraction = min(1.0, max(0.3, _num(req.get("usable_fraction"), 0.7)))
    st = states.get(req.get("state"))
    cost_per_kw = _num(req.get("cost_per_kw"), planner.DEFAULT_COST_PER_KW)
    if not 20000 <= cost_per_kw <= 200000:
        raise ValueError("Cost per kW should be between ₹20,000 and ₹2,00,000.")
    export_rate = _num(req.get("export_rate"), planner.DEFAULT_EXPORT_RATE)
    subsidy_in = max(0.0, _num(req.get("subsidy"), 0.0))
    split = req.get("split") if req.get("split") in SPLITS else "usage"
    members = clean_members(req.get("members"))
    owner = int(_num(req.get("roof_owner"), 0))
    if not 0 <= owner < len(members):
        owner = 0

    kwh_per_kwp, source = planner.monthly_yield_per_kwp(lat, lon)
    yearly_per_kwp = sum(kwh_per_kwp)
    usable_area = roof_area * usable_fraction
    fits = math.floor(usable_area / planner.M2_PER_KW * 1000 / planner.PANEL_W + 1e-9)
    total_units = sum(m["monthly_units"] for m in members)
    need_kw = total_units * 12 / yearly_per_kwp
    wanted = max(planner.MIN_PANELS, round(need_kw * 1000 / planner.PANEL_W))
    cap = math.floor(POOL_MAX_KW * 1000 / planner.PANEL_W)
    panels = min(fits, wanted, cap)
    if panels < planner.MIN_PANELS:
        raise ValueError(f"The usable roof ({usable_area:.0f} m2) fits less than 1 kW of panels.")
    limited_by = "roof" if panels == fits and fits < wanted else "cap" if panels == cap and cap < wanted else "usage"
    kw = round(panels * planner.PANEL_W / 1000, 2)

    gross = kw * cost_per_kw
    subsidy = min(subsidy_in, gross)
    net = gross - subsidy
    gen_one = [planner.PANEL_W / 1000 * k for k in kwh_per_kwp]
    shares = (best_shares(members, panels, gen_one, st, export_rate) if split == "best"
              else shares_for(members, split))
    pcts = whole_percents(shares)
    costs = split_rupees(net, shares)
    gen_month = [kw * k for k in kwh_per_kwp]
    yearly_gen = sum(gen_month)

    # what the roof owner alone would have put up, to show what pooling adds
    own_need = members[owner]["monthly_units"] * 12 / yearly_per_kwp
    alone_panels = min(fits, max(planner.MIN_PANELS, round(own_need * 1000 / planner.PANEL_W)), cap)
    alone_kw = round(max(alone_panels, 0) * planner.PANEL_W / 1000, 2)

    rows, notes = [], []
    for i, m in enumerate(members):
        credits = [g * shares[i] for g in gen_month]
        y = member_year(m["monthly_units"], credits, st, export_rate)
        payback, lifetime = payback_and_lifetime(costs[i], y["saving"])
        if shares[i] == 0:
            payback = None
        credited_year = sum(credits)
        flags = []
        if st.free_units and m["monthly_units"] <= st.free_units:
            flags.append(tr(L, "pool.free", name=m["name"], n=st.free_units, state=st.name[L]))
        if credited_year > m["monthly_units"] * 12 * 1.2:
            flags.append(tr(L, "pool.surplus", name=m["name"], rate=f"{export_rate:g}"))
        if shares[i] == 0:
            flags.append(tr(L, "pool.none", name=m["name"]))
        elif payback is None or payback > LOW_BENEFIT_YEARS:
            flags.append(tr(L, "pool.slow", name=m["name"]))
        notes.extend(flags)
        rows.append({
            "name": m["name"], "monthly_units": m["monthly_units"], "money": m["money"],
            "roof_owner": i == owner,
            "share": round(shares[i], 4), "share_pct": pcts[i], "pays": costs[i],
            "credited_units_year": round(credited_year, 0),
            "credited_units_month": round(credited_year / 12, 0),
            "bill_before_month": round(y["bill_before"] / 12, 0),
            "bill_after_month": round(y["bill_after"] / 12, 0),
            "saving_month": round(y["saving"] / 12, 0),
            "saving_year": round(y["saving"], 0),
            "payback_years": round(payback, 1) if payback is not None else None,
            "benefit_25y": round(lifetime, 0),
        })

    # what-if: the same support a housing society gets (PM Surya Ghar Rs 18,000/kW, plus the state's own top-up for
    # societies, e.g. Delhi's Rs 11,000/kWp) and any generation incentive. Shown side by side so families (and
    # policymakers) see what support would change.
    w_rate = SOCIETY_RATE + st.society_rate()
    w_subsidy = min(w_rate * kw, gross)
    w_net = gross - w_subsidy
    w_costs = split_rupees(w_net, shares)
    w_gbi = yearly_gen * st.gbi_rate(kw)
    what_if = {"subsidy": round(w_subsidy, 0), "net_cost": round(w_net, 0), "gbi_year": round(w_gbi, 0),
               "rate_per_kw": w_rate, "central_rate": SOCIETY_RATE, "state_rate": st.society_rate(), "members": []}
    for i, row in enumerate(rows):
        pb, life = payback_and_lifetime(w_costs[i], row["saving_year"], w_gbi * shares[i])
        pb = None if shares[i] == 0 else pb
        what_if["members"].append({"pays": w_costs[i], "payback_years": round(pb, 1) if pb is not None else None,
                                   "benefit_25y": round(life, 0)})
    total_saving = sum(r["saving_year"] for r in rows)
    pb_now, _ = payback_and_lifetime(net, total_saving)
    pb_w, _ = payback_and_lifetime(w_net, total_saving, w_gbi)
    what_if["payback_years"] = round(pb_w, 1) if pb_w is not None else None

    if split == "money":
        raised = sum(m["money"] for m in members)
        if raised + 1 < net:
            notes.insert(0, tr(L, "pool.short", raised=f"{raised:,.0f}", net=f"{net:,.0f}", gap=f"{net - raised:,.0f}"))
        elif raised > net + 1:
            notes.insert(0, tr(L, "pool.over", raised=f"{raised:,.0f}", net=f"{net:,.0f}"))
    if limited_by == "roof":
        notes.append(tr(L, "pool.roof"))
    if limited_by == "cap":
        notes.append(tr(L, "pool.cap", kw=f"{POOL_MAX_KW:g}"))

    solo = sum(1 for i in range(len(members)) if i != owner)
    place = st.name[L] if st.known else {"en": "your state", "hi": "आपके राज्य"}[L]
    if not st.vnm:
        notes.insert(0, tr(L, "pool.as.vnm_other", state=place))
    return {
        "inputs": {"lat": lat, "lon": lon, "roof_area_m2": round(roof_area, 1), "usable_area_m2": round(usable_area, 1),
                   "state": st.key, "cost_per_kw": cost_per_kw, "export_rate": export_rate,
                   "subsidy": round(subsidy, 0), "split": split, "roof_owner": owner,
                   "usable_fraction": usable_fraction},
        "system_kw": kw,
        "panels": panels,
        "limited_by": limited_by,
        "families": len(members),
        "total_monthly_units": round(total_units, 0),
        "yearly_generation_kwh": round(yearly_gen, 0),
        "gross_cost": round(gross, 0),
        "subsidy": round(subsidy, 0),
        "net_cost": round(net, 0),
        "members": rows,
        "yearly_saving": round(total_saving, 0),
        "payback_years": round(pb_now, 1) if pb_now is not None else None,
        "what_if": what_if,
        "alone_kw": alone_kw,
        "extra_kw": round(max(kw - alone_kw, 0.0), 2),
        "families_added": solo,
        "co2_tonnes_per_year": round(yearly_gen * planner.CO2_KG_PER_KWH / 1000, 2),
        "months": [{"month": i + 1, "generation_kwh": round(g, 1)} for i, g in enumerate(gen_month)],
        "sunlight_source": source,
        "notes": notes,
        "state_name": st.name[L],
        "vnm": st.vnm,
        "rules": states.view(st.key, L),
        "discom": discoms.locate(st.key, req.get("district"), req.get("place"), L),
        "assumptions": [x for x in (
            tr(L, "pool.as.vnm") if st.vnm else tr(L, "pool.as.vnm_other", state=place),
            tr(L, "pool.as.subsidy", state=place) if subsidy <= 0 else tr(L, "pool.as.subsidy_given", rs=f"{subsidy:,.0f}"),
            tr(L, "as.cost", cost=f"{cost_per_kw:,.0f}"),
            st.tariff_text(L),
            tr(L, "as.export", rate=f"{export_rate:.1f}"),
            tr(L, "pool.as.gbi") if st.gbi_rate(kw) else None,
        ) if x],
    }


# --------------------------------------------------------------------------- saved pools and their record
def _today() -> str:
    return datetime.now(solar.IST).date().isoformat()


def financial_year(date: str) -> str:
    y, m = int(date[:4]), int(date[5:7])
    start = y if m >= 4 else y - 1
    return f"{start}-{str(start + 1)[2:]}"


def get_pool(pid: str) -> dict:
    if not re.fullmatch(r"[a-f0-9]{6,20}", pid or ""):
        raise NotFound("No such pool.")
    meta = store.get(f"POOL#{pid}", "META")
    if not meta:
        raise NotFound("No such pool. It may have been created on a different server.")
    return {k: v for k, v in meta.items() if k not in ("pk", "sk")}


def create(req: dict) -> dict:
    result = plan(req)
    pid = store.new_id()
    name = re.sub(r"\s+", " ", str(req.get("name") or "").strip())[:60] or "Our solar pool"
    request = {k: req.get(k) for k in ("lat", "lon", "roof_area_m2", "usable_fraction", "state", "cost_per_kw",
                                        "export_rate", "subsidy", "split", "roof_owner")}
    request["members"] = clean_members(req.get("members"))
    store.put(f"POOL#{pid}", "META", {"pool_id": pid, "name": name, "created": store.now_iso(), "request": request,
                                      "plan": result, "system_id": None, "demo": bool(req.get("demo"))})
    return view(pid, req.get("lang"))


def replan(meta: dict, lang: str) -> dict:
    """The saved plan in the reader's language (numbers are the same; messages follow the language)."""
    try:
        return plan({**meta["request"], "lang": lang})
    except Exception as exc:          # sunlight data unreachable: fall back to the stored copy
        print(f"pool replan failed: {exc}")
        return meta["plan"]


def add_event(pid: str, req: dict) -> dict:
    meta = get_pool(pid)
    n = len(meta["request"]["members"])
    kind = req.get("kind")
    if kind not in EVENT_KINDS:
        raise ValueError("Choose what to record: a payment, an expense, a cleaning, a share change or a note.")
    date = str(req.get("date") or _today())
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise ValueError("Dates must look like 2026-10-09.")
    if date > _today():
        raise ValueError("That date is in the future.")
    item = {"kind": kind, "date": date, "note": str(req.get("note") or "").strip()[:200]}
    if kind in ("payment", "expense", "cleaning"):
        member = req.get("member")
        try:
            member = int(member)
        except (TypeError, ValueError):
            raise ValueError("Choose which family this is for.")
        if not 0 <= member < n:
            raise ValueError("Choose which family this is for.")
        item["member"] = member
    if kind in ("payment", "expense"):
        amount = _num(req.get("amount"))
        if amount is None or amount <= 0 or amount > 10_000_000:
            raise ValueError("Enter the amount in rupees.")
        item["amount"] = round(amount, 2)
    if kind == "share_change":
        pcts = req.get("shares")
        if not isinstance(pcts, list) or len(pcts) != n:
            raise ValueError("Give a new share for every family.")
        vals = [_num(p) for p in pcts]
        if any(v is None or v < 0 for v in vals) or abs(sum(vals) - 100) > 0.5:
            raise ValueError("New shares must add up to 100%.")
        item["shares"] = [round(v / 100, 4) for v in vals]
    store.put(f"POOL#{pid}", f"EVENT#{store.now_iso()}#{store.new_id()[:4]}", item)
    return view(pid, req.get("lang"))


def link_system(pid: str, system_id: str, lang=None) -> dict:
    import watch
    get_pool(pid)
    sid = str(system_id or "").strip().lower()
    m = re.search(r"system=([a-f0-9]{6,20})", sid)
    sid = m.group(1) if m else sid
    watch.get_system(sid)                # raises NotFound for an unknown system
    meta = store.get(f"POOL#{pid}", "META")
    meta["system_id"] = sid
    store.put(f"POOL#{pid}", "META", {k: v for k, v in meta.items() if k not in ("pk", "sk")})
    return view(pid, lang)


def ledger(meta: dict, events: list[dict]) -> dict:
    """Balances from the record: cost still due, shared expenses, cleaning turns, current shares."""
    members = meta["plan"]["members"]
    n = len(members)
    shares = [m["share"] for m in members]
    owed = [m["pays"] for m in members]
    paid = [0.0] * n
    expense_paid = [0.0] * n
    expense_owed = [0.0] * n
    cleanings = [0] * n
    last_clean = [None] * n
    changes_by_fy: dict[str, int] = {}
    for e in sorted(events, key=lambda x: (x.get("date", ""), x.get("sk", ""))):
        k = e.get("kind")
        if k == "payment":
            paid[e["member"]] += e["amount"]
        elif k == "expense":
            expense_paid[e["member"]] += e["amount"]
            for i in range(n):
                expense_owed[i] += e["amount"] * shares[i]
        elif k == "cleaning":
            cleanings[e["member"]] += 1
            last_clean[e["member"]] = max(last_clean[e["member"]] or "", e["date"])
        elif k == "share_change":
            shares = list(e["shares"])
            fy = financial_year(e["date"])
            changes_by_fy[fy] = changes_by_fy.get(fy, 0) + 1
    fy_now = financial_year(_today())
    next_cleaner = min(range(n), key=lambda i: (cleanings[i], last_clean[i] or "", i))
    rows = [{"name": members[i]["name"], "share": round(shares[i], 4),
             "cost_due": round(max(owed[i] - paid[i], 0.0), 0), "paid": round(paid[i], 0),
             "expense_balance": round(expense_paid[i] - expense_owed[i], 0),
             "cleanings": cleanings[i], "last_cleaned": last_clean[i]} for i in range(n)]
    return {"members": rows, "share_pcts": whole_percents(shares), "next_cleaner": next_cleaner,
            "share_changes_this_year": changes_by_fy.get(fy_now, 0), "financial_year": fy_now,
            "share_change_limit": SHARE_CHANGES_PER_YEAR,
            "expenses_total": round(sum(expense_paid), 0), "paid_total": round(sum(paid), 0)}


def month_split(system_id: str | None, shares: list[float]) -> dict | None:
    """This month's units from the linked Watch system, split by the current shares."""
    if not system_id:
        return None
    month = _today()[:7]
    verdicts = [v for v in store.query(f"SYSTEM#{system_id}", f"VERDICT#{month}") if v.get("actual_kwh") is not None]
    total = sum(float(v["actual_kwh"]) for v in verdicts)
    return {"month": month, "days": len(verdicts), "units": round(total, 1),
            "per_member": [round(total * s, 1) for s in shares]}


def view(pid: str, lang=None) -> dict:
    meta = get_pool(pid)
    L = lang_of(lang)
    events = [{**{k: v for k, v in e.items() if k != "pk"}} for e in store.query(f"POOL#{pid}", "EVENT#")]
    book = ledger(meta, events)
    split = month_split(meta.get("system_id"), [m["share"] for m in book["members"]])
    warnings = []
    in_delhi = states.get((meta.get("request") or {}).get("state")).key == "delhi"   # the limit is a Delhi (DERC) rule
    if in_delhi and book["share_changes_this_year"] > SHARE_CHANGES_PER_YEAR:
        warnings.append(tr(L, "pool.changes", n=book["share_changes_this_year"], fy=book["financial_year"]))
    return {"pool_id": pid, "name": meta["name"], "created": meta["created"], "system_id": meta.get("system_id"),
            "plan": replan(meta, L), "ledger": book, "month": split, "warnings": warnings,
            "events": [{k: v for k, v in e.items() if k != "sk"} for e in events][-50:]}
