"""Is PM Surya Ghar taking new applications? A dated notice for plans, the subsidy checklist and Surya.

New regular applications were paused on 18 December 2026, when the scheme reached its target of one crore homes.
The ministry (MNRE) then said the portal reopens on 4 January 2027 at 4 PM, without saying how many places there
will be. The notice changes its own wording at that time.

To take the notice off everywhere, set NOTICE_ON = False. No plan figure depends on it.
"""
from __future__ import annotations

from datetime import datetime

from i18n import lang_of
from solar import IST

NOTICE_ON = True
REOPENS = datetime(2027, 1, 4, 16, 0, tzinfo=IST)
URL = "https://pmsuryaghar.gov.in"

PAUSED = {
    "title": {"en": "New PM Surya Ghar applications are paused",
              "hi": "PM सूर्य घर के नए आवेदन अभी बंद हैं"},
    "text": {"en": "Paused since 18 December 2026. The portal is due to reopen on 4 January 2027 at 4 PM, and the number "
                   "of places has not been announced. Don't pay a vendor counting on the central subsidy until your "
                   "application is accepted.",
             "hi": "18 दिसंबर 2026 से बंद हैं। पोर्टल 4 जनवरी 2027 को शाम 4 बजे फिर खुलना है, और कितने आवेदन लिए जाएँगे यह अभी "
                   "नहीं बताया गया है। जब तक आपका आवेदन स्वीकार न हो, केंद्र की सब्सिडी के भरोसे वेंडर को पैसे न दें।"},
}
REOPENED = {
    "title": {"en": "Check that PM Surya Ghar is taking applications",
              "hi": "देख लें कि PM सूर्य घर में आवेदन लिए जा रहे हैं"},
    "text": {"en": "New applications were paused in December 2026 and were due to reopen on 4 January 2027, with limited "
                   "places. Check the portal before you pay a vendor counting on the central subsidy.",
             "hi": "दिसंबर 2026 में नए आवेदन बंद हुए थे और 4 जनवरी 2027 को सीमित संख्या में फिर खुलने थे। केंद्र की सब्सिडी के "
                   "भरोसे वेंडर को पैसे देने से पहले पोर्टल देख लें।"},
}


def _indian(rupees: float) -> str:
    """198000 -> '1,98,000'"""
    s = str(round(rupees))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"{head},{tail}" if head else tail


def _years_to_repay(cost: float, plan: dict) -> float | None:
    """Payback for another price, on the plan's own yearly benefit (same rules as planner.plan)."""
    import planner
    paid = 0.0
    for year in range(1, planner.LIFETIME_YEARS + 1):
        benefit = (plan["yearly_bill_saving"] + (plan["yearly_gbi_first5"] if year <= 5 else 0)) \
            * (1 - planner.DEGRADATION) ** (year - 1)
        if benefit > 0 and paid + benefit >= cost:
            return round(year - 1 + (cost - paid) / benefit, 1)
        paid += benefit
    return None


def notice(lang="en", plan: dict | None = None, now: datetime | None = None) -> dict | None:
    """The notice in one language, or None when it is off. With a plan, also what it costs with no subsidy at all."""
    if not NOTICE_ON:
        return None
    L = lang_of(lang)
    paused = (now or datetime.now(IST)) < REOPENS
    words = PAUSED if paused else REOPENED
    out = {"paused": paused, "title": words["title"][L], "text": words["text"][L], "url": URL, "no_subsidy": None}
    if plan and plan["gross_cost"] > plan["net_cost"]:
        years = _years_to_repay(plan["gross_cost"], plan)
        cost = _indian(plan["gross_cost"])
        out["no_subsidy"] = {
            "cost": plan["gross_cost"], "payback_years": years,
            "text": ({"en": f"With no subsidy at all, this system costs ₹{cost} and pays back in {years} years.",
                      "hi": f"बिना किसी सब्सिडी के यह सिस्टम ₹{cost} का पड़ेगा और {years} साल में पैसा वसूल होगा।"} if years else
                     {"en": f"With no subsidy at all, this system costs ₹{cost} and takes over 25 years to pay back.",
                      "hi": f"बिना किसी सब्सिडी के यह सिस्टम ₹{cost} का पड़ेगा और पैसा वसूल होने में 25 साल से ज़्यादा लगेंगे।"})[L]}
    return out
