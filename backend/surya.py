"""Surya: SuryaWatch's helper. A conversation in English or Hindi that can also *do* things in the app.

Surya answers from SuryaWatch's own rules and tools, with no AI model: it recognises the question (subsidy, next
paperwork step, documents, a plan for N units, Delhi's free route, today's result, sharing a roof) and fills the
answer from the same code the app uses, so every rupee, kW, year or verdict is the app's own number and Surya can't
invent one. It runs entirely inside SuryaWatch's server, so it needs no AI service and answers in well under a second.

Tools: make_plan, subsidy_for, state_rules, paperwork_next_step, paperwork_documents, rooftop_day, split_pool.
The user's rooftop is taken from the app's context, so Surya can only see the system the user already has open.

    chat([{"role": "user", "text": "How much subsidy for 3 kW in Delhi?"}], context={}, lang="en")
"""
from __future__ import annotations

import re

import assistant
import paperwork
import planner
import pool
import scheme
import states
import watch

MAX_TURNS = 12            # messages kept from the conversation
MAX_CHARS = 500           # per user message
# a typical city in each state, when the user hasn't placed a roof on the map
STATE_POINT = {"delhi": (28.6139, 77.2090), "up": (26.8467, 80.9462), "haryana": (28.4595, 77.0266),
               "punjab": (30.9010, 75.8573), "other": (28.6139, 77.2090)}

# ----------------------------------------------------------------------------------------------- the tools
def _state(x, ctx):
    k = states.get(x or ctx.get("state")).key
    return k


def _point(state, ctx):
    plan = ctx.get("plan") or {}
    if plan.get("lat") is not None and plan.get("lon") is not None and (plan.get("state") or state) == state:
        return float(plan["lat"]), float(plan["lon"])
    return STATE_POINT.get(state, STATE_POINT["other"])


def tool_make_plan(args, ctx, L):
    st = _state(args.get("state"), ctx)
    lat, lon = _point(st, ctx)
    units = float(args.get("monthly_units") or (ctx.get("plan") or {}).get("monthly_units") or 0)
    if units <= 0:
        return {"error": "Need the monthly units."}
    r = planner.plan({"lat": lat, "lon": lon, "state": st, "monthly_units": units,
                      "roof_area_m2": float(args.get("roof_area_m2") or 60), "income": args.get("income"), "lang": L})
    return {"state": r["state_name"], "system_kw": r["system_kw"], "panels": r["panels_approx"],
            "units_a_year": r["yearly_generation_kwh"], "cost_before_subsidy": r["gross_cost"],
            "central_subsidy": r["central_subsidy"], "state_subsidy": r["state_subsidy"], "you_pay": r["net_cost"],
            "benefit_a_month": r["monthly_benefit_avg"], "payback_years": r["payback_years"],
            "notes": r["notes"] + [n for n in [state_caveat(st, r["inputs"]["income"], L, args.get("place"))] if n],
            "assumes_cost_per_kw": r["inputs"]["cost_per_kw"]}


def tool_subsidy_for(args, ctx, L):
    st = states.get(_state(args.get("state"), ctx))
    kw = float(args.get("kw") or 0)
    if kw <= 0:
        return {"error": "Need the system size in kW."}
    income = states.income_band(args.get("income") or ctx.get("income"))
    gross = kw * planner.DEFAULT_COST_PER_KW
    central = planner.central_subsidy(kw)
    state_amt = min(st.subsidy(kw, income), max(gross - central, 0.0))
    notes = [n for n in (state_caveat(st.key, income, L, args.get("place")),
                         "Central subsidy stops growing at 3 kW." if kw > 3 else None) if n]
    return {"state": args.get("place") if st.key == "other" and args.get("place") else st.name[L], "kw": kw,
            "central": round(central), "state_top_up": round(state_amt), "total": round(central + state_amt),
            "state_rule": st.subsidy_text(L), "notes": notes}


def tool_state_rules(args, ctx, L):
    v = states.view(_state(args.get("state"), ctx), L)
    return {k: v[k] for k in ("name", "subsidy", "free", "gbi", "metering", "apply", "discoms", "checked")}


def _done(ctx):
    d = ctx.get("done_steps") or []
    return [str(x) for x in d][:20] if isinstance(d, list) else []


def tool_paperwork_next_step(args, ctx, L):
    st = _state(args.get("state"), ctx)
    n = paperwork.next_step(st, _done(ctx), L)
    if not n:
        return {"all_done": True}
    s = n["step"]
    return {"step_number": n["number"], "of": n["of"], "title": s["title"], "who": s["who_label"], "what": s["text"],
            "documents": s["docs"], "link": s["link"]}


def tool_paperwork_documents(args, ctx, L):
    g = paperwork.guide(_state(args.get("state"), ctx), L)
    return {"documents": [f"{d['title']}: {d['why']}" for d in g["documents"]], "mistakes": g["pitfalls"]}


def tool_rooftop_day(args, ctx, L):
    sid = ctx.get("system_id")
    if not sid or not re.fullmatch(r"[a-z0-9]{1,20}", str(sid)):
        return {"error": "The user has no rooftop open in the Watch tab."}
    date = args.get("date") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(args.get("date") or "")) else None
    d = watch.day_view(str(sid), date, L)
    v = d["verdict"]
    nb = d.get("neighbours") or {}
    return {"date": d["date"], "system_kw": d["system"].get("kwp"), "result": v.get("title"), "explanation": v.get("message"),
            "performance": v.get("performance"), "haze_loss": v.get("haze_loss"), "panel_loss": v.get("panel_loss"),
            "rupees_lost_per_week": v.get("rupees_lost_per_week"), "neighbourhood": nb.get("code")}


def tool_split_pool(args, ctx, L):
    st = _state(args.get("state"), ctx)
    fams = [f for f in (args.get("families") or []) if isinstance(f, dict)][:6]
    members = [{"name": str(f.get("name") or f"Family {i + 1}")[:30], "monthly_units": f.get("monthly_units")}
               for i, f in enumerate(fams)]
    lat, lon = _point(st, ctx)
    r = pool.plan({"lat": lat, "lon": lon, "state": st, "roof_area_m2": float(args.get("roof_area_m2") or 90),
                   "members": members, "split": "best", "lang": L})
    return {"system_kw": r["system_kw"], "net_cost": r["net_cost"], "group_payback_years": r["payback_years"],
            "families": [{"name": m["name"], "share_pct": m["share_pct"], "pays": m["pays"],
                          "bill_before_month": m["bill_before_month"], "bill_after_month": m["bill_after_month"],
                          "payback_years": m["payback_years"]} for m in r["members"]],
            "with_housing_society_support": {"net_cost": r["what_if"]["net_cost"],
                                             "group_payback_years": r["what_if"]["payback_years"]}}


def state_caveat(key, income, L, place=None):
    """What the user must know when SuryaWatch can't count a state top-up: other states, Haryana without income."""
    if key == "other":
        name = place or {"en": "your state", "hi": "आपके राज्य"}[L]
        return {"en": f"SuryaWatch doesn't have {name}'s own rules yet, so only the central PM Surya Ghar subsidy is counted; "
                      f"the national steps are the same. Ask {name}'s renewable energy agency or your electricity company "
                      "whether the state adds a top-up.",
                "hi": f"SuryaWatch में अभी {name} के अपने नियम नहीं हैं, इसलिए सिर्फ़ केंद्र की PM सूर्य घर सब्सिडी जोड़ी गई है; "
                      f"राष्ट्रीय कदम वही हैं। {name} की अक्षय ऊर्जा एजेंसी या अपनी बिजली कंपनी से पूछें कि राज्य कुछ अतिरिक्त "
                      "देता है या नहीं।"}[L]
    if key == "haryana" and not income:
        return {"en": "If your family income is up to ₹3 lakh a year, Haryana adds more: ₹50,000 below ₹1.8 lakh, or "
                      "₹10,000 per kW (up to ₹20,000) for ₹1.8–3 lakh.",
                "hi": "अगर परिवार की आय साल में ₹3 लाख तक है, तो हरियाणा और देता है: ₹1.8 लाख से कम पर ₹50,000, या "
                      "₹1.8–3 लाख पर ₹10,000 प्रति kW (₹20,000 तक)।"}[L]
    return None


RUN = {"make_plan": tool_make_plan, "subsidy_for": tool_subsidy_for, "state_rules": tool_state_rules,
       "paperwork_next_step": tool_paperwork_next_step, "paperwork_documents": tool_paperwork_documents,
       "rooftop_day": tool_rooftop_day, "split_pool": tool_split_pool}
TAB_FOR = {"paperwork_next_step": "subsidy", "paperwork_documents": "subsidy", "subsidy_for": "subsidy",
           "make_plan": "plan", "rooftop_day": "watch", "split_pool": "pool"}


def run_tool(name, args, ctx, L):
    fn = RUN.get(name)
    if not fn:
        return {"error": f"Unknown tool {name}."}
    try:
        return fn(args if isinstance(args, dict) else {}, ctx, L)
    except (ValueError, watch.NotFound) as exc:
        return {"error": str(exc)}
    except Exception as exc:          # a data source failed: say so, don't crash the chat
        print(f"surya tool {name} failed: {exc}")
        return {"error": "That information isn't available right now."}


# ----------------------------------------------------------------------------------------------- conversation
def clean_messages(raw) -> list[dict]:
    out = []
    for m in (raw if isinstance(raw, list) else [])[-MAX_TURNS:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        text = str(m.get("text") or "").strip()[:MAX_CHARS if m.get("role") == "user" else 1500]
        if text:
            out.append({"role": m["role"], "text": text})
    while out and out[0]["role"] != "user":        # Bedrock wants the conversation to start with the user
        out.pop(0)
    merged = []                                     # and to alternate user / assistant
    for m in out:
        if merged and merged[-1]["role"] == m["role"]:
            merged[-1]["text"] += "\n" + m["text"]
        else:
            merged.append(dict(m))
    if not merged or merged[-1]["role"] != "user":
        raise ValueError("Please type a question.")
    if len(merged[-1]["text"]) < 2:
        raise ValueError("Please type a question.")
    return merged


def clean_context(raw) -> dict:
    ctx = raw if isinstance(raw, dict) else {}
    plan = ctx.get("plan") if isinstance(ctx.get("plan"), dict) else {}
    keep_plan = {k: plan.get(k) for k in ("state", "system_kw", "monthly_units", "net_cost", "central_subsidy",
                                          "state_subsidy", "payback_years", "lat", "lon", "roof_m2", "income") if k in plan}
    return {"tab": str(ctx.get("tab") or "")[:12], "state": states.get(ctx.get("state") or plan.get("state")).key,
            "income": states.income_band(ctx.get("income") or plan.get("income")), "plan": keep_plan,
            "system_id": str(ctx.get("system_id") or "")[:20] or None,
            "done_steps": ctx.get("done_steps") if isinstance(ctx.get("done_steps"), list) else []}


def chat(messages, context=None, lang=None) -> dict:
    """Answer the last question from SuryaWatch's own rules and tools (no AI model is called)."""
    msgs = clean_messages(messages)
    ctx = clean_context(context)
    L = assistant.detect_lang(msgs[-1]["text"], lang)
    return quick_reply(msgs[-1]["text"], ctx, L)


def actions_for(used, L) -> list[dict]:
    label = {"subsidy": {"en": "Open my subsidy checklist", "hi": "मेरी सब्सिडी चेकलिस्ट खोलें"},
             "plan": {"en": "Open Plan", "hi": "प्लान खोलें"},
             "watch": {"en": "Open Watch", "hi": "निगरानी खोलें"},
             "pool": {"en": "Open Pool", "hi": "पूल खोलें"}}
    tabs = list(dict.fromkeys(TAB_FOR[u] for u in used if u in TAB_FOR))[:2]
    return [{"type": "open_tab", "tab": t, "label": label[t][L]} for t in tabs]


# ----------------------------------------------------------------------------------------------- quick replies
INTENTS = [
    ("plan", r"\d+\s*(?:units?|यूनिट)"),
    # "कागज़ी कार्रवाई" means paperwork (a next-step question), so only a bare "कागज़" counts as documents
    ("documents", r"document|papers?\b|kagaz\b|कागज़(?!ी)|कागज(?!ी|़)|दस्तावेज|डॉक्यूमेंट"),
    ("next", r"next|step|paperwork|apply|application|portal|अगला|कदम|आवेदन|प्रक्रिया|पोर्टल"),
    ("free", r"\bfree\b|zero upfront|मुफ़्त|मुफ्त|फ्री"),
    ("netmeter", r"net[\s-]?meter|नेट मीटर"),
    ("cleanhow", r"how.{0,20}clean|clean.{0,30}safe|साफ़ करें|साफ करें|सुरक्षित"),
    ("meaning", r"what does .{0,30}mean|\bmean\b|मतलब"),
    ("today", r"today|output|drop|verdict|dust|smog|clean|आज|कम|धूल|स्मॉग|सफ़ाई|सफाई|नतीजा"),
    ("pool", r"share|sharing|pool|neighbou?r|builder floor|joint famil|साझा|शेयर|पड़ोस|मिलकर|पूल"),
    ("subsidy", r"subsid|how much|kitna|kitni|सब्सिडी|कितना|कितनी|पैसा|लागत|cost|pay ?back|worth"),
]


def inr(x) -> str:
    """Rupees in the Indian style: 156000 -> ₹1,56,000."""
    n = int(round(float(x)))
    sign, n = ("-" if n < 0 else ""), abs(n)
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = head + "," + tail
    return f"{sign}₹{s}"


def _kw_from(text, ctx):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:kw|किलोवाट|kilowatt)", text, re.I)
    if m:
        return float(m.group(1))
    return float((ctx.get("plan") or {}).get("system_kw") or 3)


OTHER_STATES = [
    ("Rajasthan", "राजस्थान", r"rajasthan|jaipur|राजस्थान"), ("Gujarat", "गुजरात", r"gujarat|ahmedabad|surat|गुजरात"),
    ("Maharashtra", "महाराष्ट्र", r"maharashtra|mumbai|pune|nagpur|महाराष्ट्र"), ("Kerala", "केरल", r"kerala|केरल"),
    ("Karnataka", "कर्नाटक", r"karnataka|bengaluru|bangalore|कर्नाटक"), ("Tamil Nadu", "तमिलनाडु", r"tamil ?nadu|chennai|तमिलनाडु|तमिल नाडु"),
    ("Telangana", "तेलंगाना", r"telangana|hyderabad|तेलंगाना"), ("Andhra Pradesh", "आंध्र प्रदेश", r"andhra|आंध्र"),
    ("Madhya Pradesh", "मध्य प्रदेश", r"madhya pradesh|\bmp\b|bhopal|indore|मध्य प्रदेश"), ("Bihar", "बिहार", r"bihar|patna|बिहार"),
    ("Jharkhand", "झारखंड", r"jharkhand|ranchi|झारखंड"), ("West Bengal", "पश्चिम बंगाल", r"bengal|kolkata|बंगाल"),
    ("Odisha", "ओडिशा", r"odisha|orissa|ओडिशा"), ("Assam", "असम", r"assam|guwahati|असम"),
    ("Chhattisgarh", "छत्तीसगढ़", r"chhattisgarh|raipur|छत्तीसगढ़"), ("Uttarakhand", "उत्तराखंड", r"uttarakhand|dehradun|उत्तराखंड"),
    ("Himachal Pradesh", "हिमाचल प्रदेश", r"himachal|shimla|हिमाचल"), ("Jammu and Kashmir", "जम्मू-कश्मीर", r"jammu|kashmir|जम्मू|कश्मीर"),
    ("Goa", "गोवा", r"\bgoa\b|गोवा"), ("Chandigarh", "चंडीगढ़", r"chandigarh|चंडीगढ़"),
]


def _state_from(text, ctx, L="en"):
    """(state key, the place's name if it's a state SuryaWatch doesn't cover)."""
    t = text.lower()
    for key, rx in (("delhi", r"delhi|दिल्ली"), ("up", r"uttar pradesh|\bup\b|lucknow|noida|ghaziabad|उत्तर प्रदेश|यूपी"),
                    ("haryana", r"haryana|gurugram|gurgaon|faridabad|हरियाणा"), ("punjab", r"punjab|ludhiana|amritsar|पंजाब")):
        if re.search(rx, t):
            return key, None
    for en, hi, rx in OTHER_STATES:
        if re.search(rx, t):
            return "other", (hi if L == "hi" else en)
    return ctx.get("state") or "delhi", None


def quick_reply(text: str, ctx: dict, L: str) -> dict:
    """Surya's answer: the question's intent, filled in from SuryaWatch's own tools."""
    st, place = _state_from(text, ctx, L)
    ctx = {**ctx, "state": st}
    caveat = state_caveat(st, ctx.get("income"), L, place)
    intent = next((name for name, rx in INTENTS if re.search(rx, text, re.I)), None)
    used = []
    if intent == "plan":
        units = float(re.search(r"(\d+)\s*(?:units?|यूनिट)", text, re.I).group(1))
        r = tool_make_plan({"state": st, "monthly_units": units, "income": ctx.get("income"), "place": place}, ctx, L)
        if st == "other":
            r["state"] = place or {"en": "your state", "hi": "आपके राज्य"}[L]
        used.append("make_plan")
        if "error" in r:
            reply = r["error"]
        else:
            pb = r["payback_years"]
            reply = ({"en": f"For {units:g} units a month in {r['state']}: about {r['system_kw']:g} kW ({r['panels']} panels). "
                            f"It costs {inr(r['cost_before_subsidy'])}; after {inr(r['central_subsidy'] + r['state_subsidy'])} of "
                            f"subsidy you pay {inr(r['you_pay'])}, and save about {inr(r['benefit_a_month'])} a month"
                            + (f", so it pays back in about {pb:g} years." if pb else "."),
                      "hi": f"{r['state']} में महीने की {units:g} यूनिट के लिए: लगभग {r['system_kw']:g} kW ({r['panels']} पैनल)। "
                            f"कीमत {inr(r['cost_before_subsidy'])}; {inr(r['central_subsidy'] + r['state_subsidy'])} सब्सिडी के बाद आप "
                            f"{inr(r['you_pay'])} देंगे, और हर महीने लगभग {inr(r['benefit_a_month'])} बचेंगे"
                            + (f", यानी लगभग {pb:g} साल में पैसा वसूल।" if pb else "।")})[L]
            if st == "other":
                reply += {"en": " Bills are estimated with Delhi's tariff and sunshine, so treat this as a rough guide.",
                          "hi": " बिल का अनुमान दिल्ली के टैरिफ़ और धूप से है, इसलिए इसे मोटा अंदाज़ा मानें।"}[L]
    elif intent == "subsidy":
        kw = _kw_from(text, ctx)
        r = tool_subsidy_for({"state": st, "kw": kw, "income": ctx.get("income"), "place": place}, ctx, L)
        if st == "other" and not place:
            r["state"] = {"en": "your state", "hi": "आपके राज्य"}[L]
        used.append("subsidy_for")
        reply = ({"en": f"For a {kw:g} kW system in {r['state']}: PM Surya Ghar gives {inr(r['central'])}"
                        + (f" and {r['state']} adds {inr(r['state_top_up'])}" if r["state_top_up"] else "")
                        + f", so about {inr(r['total'])} in all (at ₹60,000 per kW before subsidy). The central part comes "
                        "to your bank after the net meter; open the subsidy checklist for every step.",
                  "hi": f"{r['state']} में {kw:g} kW सिस्टम पर: PM सूर्य घर {inr(r['central'])} देता है"
                        + (f" और {r['state']} {inr(r['state_top_up'])} और देता है" if r["state_top_up"] else "")
                        + f", यानी कुल लगभग {inr(r['total'])} (₹60,000 प्रति kW की कीमत पर)। केंद्र का पैसा नेट मीटर के बाद बैंक "
                        "में आता है; हर कदम के लिए सब्सिडी चेकलिस्ट खोलें।"})[L]
    elif intent == "next":
        r = tool_paperwork_next_step({"state": st}, ctx, L)
        used.append("paperwork_next_step")
        if r.get("all_done"):
            reply = {"en": "You've ticked every step. Keep the commissioning certificate safe; the subsidy should be on its way.",
                     "hi": "आपने हर कदम पूरा कर लिया है। कमीशनिंग सर्टिफ़िकेट संभालकर रखें; सब्सिडी आने वाली है।"}[L]
        else:
            reply = ({"en": f"Your next step ({r['step_number']} of {r['of']}): {r['title']}. Who: {r['who']}. {r['what']}",
                      "hi": f"आपका अगला कदम ({r['of']} में से {r['step_number']}): {r['title']}। कौन: {r['who']}। {r['what']}"})[L]
    elif intent == "documents":
        r = tool_paperwork_documents({"state": st}, ctx, L)
        used.append("paperwork_documents")
        docs = "\n".join(f"{i + 1}. {d.split(':')[0]}" for i, d in enumerate(r["documents"][:6]))
        reply = {"en": f"Keep these ready:\n{docs}\nUse your own mobile number and email, never the vendor's.",
                 "hi": f"ये तैयार रखें:\n{docs}\nअपना ही मोबाइल नंबर और ईमेल दें, वेंडर का कभी नहीं।"}[L]
    elif intent == "free" and st == "delhi":
        used.append("state_rules")
        reply = {"en": "Delhi homes using up to 400 units a month can get a 2 or 3 kW system with nothing to pay upfront, "
                       "from a vendor the government selects. Register your consent on solar.delhi.gov.in with your CA "
                       "number. Vendor selection was still pending in November 2026.",
                 "hi": "दिल्ली में महीने में 400 यूनिट तक वाले घरों को 2 या 3 kW का सिस्टम बिना पहले पैसे दिए मिल सकता है, "
                       "सरकार द्वारा चुने गए वेंडर से। solar.delhi.gov.in पर अपने CA नंबर से सहमति दर्ज करें। नवंबर 2026 तक "
                       "वेंडर चुने जाने बाकी थे।"}[L]
    elif intent == "netmeter":
        used.append("state_rules")
        reply = ({"en": "Net metering: a two-way meter counts the units your panels send to the grid and the units you take. "
                        "You pay only for the difference, and spare units carry forward. Your electricity company fits it "
                        "after inspecting the system (the \"Inspection and net meter\" step of the subsidy checklist). ",
                  "hi": "नेट मीटरिंग: दो-तरफ़ा मीटर गिनता है कि आपके पैनलों ने ग्रिड को कितनी यूनिट दीं और आपने कितनी लीं। आप "
                        "सिर्फ़ अंतर का भुगतान करते हैं, और बची यूनिट आगे जुड़ती हैं। आपकी बिजली कंपनी सिस्टम की जाँच के बाद इसे "
                        "लगाती है (सब्सिडी चेकलिस्ट में \"जाँच और नेट मीटर\" वाला कदम)। "}[L] + states.get(st).metering_text(L))
    elif intent == "cleanhow":
        reply = {"en": "Clean early in the morning or in the evening, when the panels are cool, with plain water and a soft "
                       "cloth or a long-handled soft mop, from the ground or a safe ledge. Never stand on the panels, and don't "
                       "use detergent or a pressure washer. If the roof is hard to reach, ask your installer.",
                 "hi": "सुबह जल्दी या शाम को, जब पैनल ठंडे हों, सादे पानी और मुलायम कपड़े या लंबे हैंडल वाले मुलायम पोछे से साफ़ "
                       "करें, ज़मीन या किसी सुरक्षित जगह से। पैनलों पर कभी न खड़े हों, और डिटर्जेंट या प्रेशर वॉशर न इस्तेमाल करें। "
                       "छत तक पहुँचना मुश्किल हो तो अपने इंस्टॉलर से कहें।"}[L]
    elif intent == "meaning" and ctx.get("system_id"):
        r = tool_rooftop_day({}, ctx, L)
        used.append("rooftop_day")
        reply = (f"{r['result']}. {r['explanation']}" if "error" not in r else r["error"])
    elif intent == "meaning":
        reply = {"en": "Each day gets one result: working well; a smog day (the haze cut the sunlight, nothing to fix); dust "
                       "on the panels (clean them, with the rupees lost a week); or a fault (call the installer). It comes "
                       "from comparing what your panels made with what that day's sunlight allowed.",
                 "hi": "हर दिन का एक नतीजा होता है: सब ठीक; स्मॉग का दिन (धुंध ने धूप कम की, कुछ ठीक नहीं करना); पैनलों पर धूल "
                       "(साफ़ करें, हर हफ़्ते के नुकसान के साथ); या कोई ख़राबी (इंस्टॉलर को बुलाएँ)। यह आपके पैनलों की बनाई बिजली "
                       "की उस दिन की धूप से मिलने वाली बिजली से तुलना से आता है।"}[L]
    elif intent == "today" and ctx.get("system_id"):
        r = tool_rooftop_day({}, ctx, L)
        used.append("rooftop_day")
        reply = (f"{r['result']}. {r['explanation']}" if "error" not in r else r["error"])
    elif intent == "today":
        used.append("rooftop_day")
        reply = {"en": "Open your rooftop on the Watch tab and add a reading: a photo of the inverter or the numbers on "
                       "it. I'll then tell you whether the day was fine, a smog day, dust on the panels or a fault.",
                 "hi": "निगरानी टैब पर अपनी छत खोलें और रीडिंग जोड़ें: इन्वर्टर की फ़ोटो या उस पर दिखे नंबर। फिर मैं बताऊँगा कि "
                       "दिन ठीक रहा, स्मॉग था, पैनलों पर धूल है या कोई ख़राबी।"}[L]
    elif intent == "pool":
        used.append("split_pool")
        reply = {"en": "Yes: 2 to 6 families can share one sunny roof. The Pool tab sizes one system, splits the cost "
                       "fairly (by use, by money put in, or the split that saves the group most) and credits each family's "
                       "share on its own bill through virtual net metering, with a shared record and a written agreement.",
                 "hi": "हाँ: 2 से 6 परिवार एक धूप वाली छत साझा कर सकते हैं। पूल टैब एक सिस्टम का आकार तय करता है, लागत का सही "
                       "बँटवारा करता है (खपत से, लगाए पैसे से, या जिस बँटवारे से सबसे ज़्यादा बचत हो) और वर्चुअल नेट मीटरिंग से हर "
                       "परिवार का हिस्सा उसके अपने बिल में जुड़ता है, साझा रिकॉर्ड और लिखित समझौते के साथ।"}[L]
    else:
        reply = {"en": "I can tell you your subsidy, your next paperwork step, the documents you need, a plan for your "
                       "units, Delhi's free rooftop route, sharing a roof, or today's result for your rooftop. Try one of "
                       "the questions below.",
                 "hi": "मैं आपकी सब्सिडी, कागज़ी कार्रवाई का अगला कदम, ज़रूरी कागज़, आपकी यूनिट के लिए प्लान, दिल्ली का मुफ़्त "
                       "रूफ़टॉप रास्ता, छत साझा करना, या आपकी छत का आज का नतीजा बता सकता हूँ। नीचे दिए सवालों में से एक पूछें।"}[L]
    if caveat and intent in ("plan", "subsidy", "next", "documents") and caveat not in reply:
        reply += ("\n" if "\n" in reply else " ") + caveat
    if intent in ("plan", "subsidy", "next"):          # money or steps that count on the central scheme
        n = scheme.notice(L)
        if n:
            reply += f"\n{n['title']}{'।' if L == 'hi' else '.'} {n['text']}"
    return {"reply": reply, "lang": L, "model": "rules", "tools": used, "actions": actions_for(used, L), "mode": "rules",
            "menu": intent is None or (intent == "free" and st != "delhi")}
