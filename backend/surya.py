"""Surya: SuryaWatch's AI agent. A conversation in English or Hindi that can also *do* things in the app.

Surya runs on Amazon Bedrock (Amazon Nova, Converse API with tool use). It never works numbers out itself: every
rupee, kW, year or verdict comes from one of SuryaWatch's own tools below, the same code the app uses, so Surya
can't invent a subsidy. The model only decides which tool to call and explains the result in plain words.

Tools: make_plan, subsidy_for, state_rules, paperwork_next_step, paperwork_documents, rooftop_day, split_pool.
The user's rooftop is taken from the app's context, never from the model, so Surya can only see the system the
user already has open.

If Bedrock is unavailable (or SURYAWATCH_MOCK_AI=1 on a laptop), Surya still answers the common questions
(subsidy, next paperwork step, documents, today's result, Delhi's free route) with a quick rule-based reply
built from the same tools, clearly labelled as such.

    chat([{"role": "user", "text": "How much subsidy for 3 kW in Delhi?"}], context={}, lang="en")
"""
from __future__ import annotations

import json
import os
import re

import assistant
import paperwork
import planner
import pool
import states
import watch
from reader import DEFAULT_MODELS

MAX_TURNS = 12            # messages kept from the conversation
MAX_CHARS = 500           # per user message
MAX_TOOL_ROUNDS = 4

# a typical city in each state, when the user hasn't placed a roof on the map
STATE_POINT = {"delhi": (28.6139, 77.2090), "up": (26.8467, 80.9462), "haryana": (28.4595, 77.0266),
               "punjab": (30.9010, 75.8573), "other": (28.6139, 77.2090)}

SYSTEM = """You are Surya, the rooftop-solar helper inside the SuryaWatch app, for Indian families.
You help people plan rooftop solar, get the PM Surya Ghar subsidy and their state's top-up, finish the paperwork,
understand their rooftop's daily result, and share one roof with neighbours.
Rules:
- For ANY number (subsidy, cost, payback, system size, units, a day's result, a pool split) call a tool. Never work
  out or guess amounts yourself, and never quote an amount that no tool or fact gave you.
- SuryaWatch has its own rules for Delhi, Uttar Pradesh, Haryana and Punjab. For any other state use state "other"
  with "place" set to its name, and say only the central subsidy is counted there.
- Use the user's own details from the app context when they are there; ask one short question only if a tool
  needs something you don't have (usually the state or monthly units).
- Reply in {language}, in at most 110 words, in simple everyday words, as plain sentences or a short numbered list.
  No tables, no headings, no markdown symbols like ** or #.
- If you are not sure, say so and suggest asking the electricity company (DISCOM) or the installer.
- Safety: never advise touching wiring or the inverter's insides, standing on panels or working near an unprotected
  roof edge. Cleaning: plain water and a soft cloth, early morning or evening.
- Never ask for Aadhaar, bank, card or account numbers or passwords. If someone shares one, tell them not to.
- Only help with rooftop solar, electricity bills and SuryaWatch. Politely decline anything else.
- You are an AI helper, not a lawyer or financial adviser; rules change, so point to the official portal for
  final answers.
"""

STATE_ENUM = ["delhi", "up", "haryana", "punjab", "other"]
INCOME_ENUM = ["below_1.8", "1.8_to_3", "above_3"]
TOOLS = [
    {"name": "make_plan",
     "description": "Plan a rooftop solar system for a home: size, cost, subsidies, monthly benefit and payback, using "
                    "SuryaWatch's planner and the state's rules. Use for 'is solar worth it', 'what size', 'what will "
                    "I pay', 'how fast does it pay back'.",
     "schema": {"type": "object", "properties": {
         "state": {"type": "string", "enum": STATE_ENUM},
         "place": {"type": "string", "description": "the state's name when state is 'other', e.g. Rajasthan"},
         "monthly_units": {"type": "number", "description": "electricity units (kWh) used a month"},
         "roof_area_m2": {"type": "number", "description": "whole roof area in square metres (default 60)"},
         "income": {"type": "string", "enum": INCOME_ENUM, "description": "Haryana only: family income a year"}},
         "required": ["state", "monthly_units"]}},
    {"name": "subsidy_for",
     "description": "Central PM Surya Ghar subsidy plus the state's top-up for a system size.",
     "schema": {"type": "object", "properties": {
         "state": {"type": "string", "enum": STATE_ENUM},
         "place": {"type": "string", "description": "the state's name when state is 'other', e.g. Rajasthan"},
         "kw": {"type": "number", "description": "system size in kW"},
         "income": {"type": "string", "enum": INCOME_ENUM}},
         "required": ["state", "kw"]}},
    {"name": "state_rules",
     "description": "A state's rooftop-solar rules: state subsidy, free electricity scheme, generation incentive, "
                    "tariff, net metering, how to apply, electricity companies.",
     "schema": {"type": "object", "properties": {"state": {"type": "string", "enum": STATE_ENUM}},
                "required": ["state"]}},
    {"name": "paperwork_next_step",
     "description": "The next step of the subsidy paperwork for this user, from their ticked checklist: what to do, "
                    "who does it and the documents it needs.",
     "schema": {"type": "object", "properties": {"state": {"type": "string", "enum": STATE_ENUM}},
                "required": ["state"]}},
    {"name": "paperwork_documents",
     "description": "The documents to keep ready for the subsidy, and common mistakes that get applications stuck.",
     "schema": {"type": "object", "properties": {"state": {"type": "string", "enum": STATE_ENUM}},
                "required": ["state"]}},
    {"name": "rooftop_day",
     "description": "The day's result for the user's own rooftop in Watch: verdict (dust, smog, fault, healthy), "
                    "performance and rupees lost. Only works if the user has a rooftop open in the app.",
     "schema": {"type": "object", "properties": {"date": {"type": "string", "description": "YYYY-MM-DD; default today"}}}},
    {"name": "split_pool",
     "description": "Share one rooftop system among 2-6 families fairly: each family's share, what it pays, its bill "
                    "before and after, and payback.",
     "schema": {"type": "object", "properties": {
         "state": {"type": "string", "enum": STATE_ENUM},
         "roof_area_m2": {"type": "number"},
         "families": {"type": "array", "items": {"type": "object", "properties": {
             "name": {"type": "string"}, "monthly_units": {"type": "number"}}, "required": ["monthly_units"]}}},
         "required": ["state", "families"]}},
]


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
    except Exception as exc:          # a data source failed: tell the model, don't crash the chat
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
    msgs = clean_messages(messages)
    ctx = clean_context(context)
    L = assistant.detect_lang(msgs[-1]["text"], lang)
    if os.environ.get("SURYAWATCH_MOCK_AI") == "1":
        return quick_reply(msgs[-1]["text"], ctx, L)
    try:
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
    except ImportError:
        return quick_reply(msgs[-1]["text"], ctx, L)

    language = "Hindi (Devanagari script, simple everyday Hindi)" if L == "hi" else "English"
    system = [{"text": SYSTEM.replace("{language}", language)},
              {"text": assistant.FACTS},
              {"text": "App context (the user's own details; may be empty): " + json.dumps(ctx, ensure_ascii=False)}]
    convo = [{"role": m["role"], "content": [{"text": m["text"]}]} for m in msgs]
    tool_config = {"tools": [{"toolSpec": {"name": t["name"], "description": t["description"],
                                           "inputSchema": {"json": t["schema"]}}} for t in TOOLS]}
    client = boto3.client("bedrock-runtime", region_name=os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or "us-east-1")
    for model in dict.fromkeys([m for m in [os.environ.get("MODEL_ID")] + DEFAULT_MODELS if m]):
        used, turn = [], list(convo)
        try:
            for _ in range(MAX_TOOL_ROUNDS + 1):
                resp = client.converse(modelId=model, system=system, messages=turn, toolConfig=tool_config,
                                       inferenceConfig={"maxTokens": 600, "temperature": 0.2})
                out = resp["output"]["message"]
                calls = [c["toolUse"] for c in out.get("content", []) if "toolUse" in c]
                if resp.get("stopReason") != "tool_use" or not calls:
                    text = "".join(c.get("text", "") for c in out.get("content", [])).strip()
                    text = re.sub(r"<thinking>.*?</thinking>", "", text, flags=re.S).strip()
                    return {"reply": tidy(text), "lang": L, "model": model, "tools": used,
                            "actions": actions_for(used, L), "mode": "ai"}
                turn.append(out)
                results = []
                for c in calls[:4]:
                    used.append(c["name"])
                    res = run_tool(c["name"], c.get("input") or {}, ctx, L)
                    results.append({"toolResult": {"toolUseId": c["toolUseId"],
                                                   "content": [{"text": json.dumps(res, ensure_ascii=False)}],
                                                   "status": "error" if "error" in res else "success"}})
                turn.append({"role": "user", "content": results})
            break                                   # too many tool rounds: fall back to the quick reply
        except NoCredentialsError:
            break
        except (ClientError, BotoCoreError) as exc:
            print(f"Surya: Bedrock model {model} failed: {exc}")
            continue
    out = quick_reply(msgs[-1]["text"], ctx, L)
    out["note"] = {"en": "Surya's AI is busy, so this is a quick answer from SuryaWatch's own rules.",
                   "hi": "सूर्य का AI अभी व्यस्त है, इसलिए यह SuryaWatch के अपने नियमों से छोटा जवाब है।"}[L]
    return out


def tidy(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"^#+\s*", "", text, flags=re.M)
    return text.strip() or "…"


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
    ("documents", r"document|papers?\b|kagaz|कागज़|कागज|दस्तावेज|डॉक्यूमेंट"),
    ("next", r"next|step|paperwork|apply|application|portal|अगला|कदम|आवेदन|प्रक्रिया|पोर्टल"),
    ("free", r"\bfree\b|zero upfront|मुफ़्त|मुफ्त|फ्री"),
    ("today", r"today|output|drop|verdict|dust|smog|clean|आज|कम|धूल|स्मॉग|सफ़ाई|सफाई|नतीजा"),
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
    """A rule-based answer from SuryaWatch's own tools, for when the AI model can't be reached."""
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
    elif intent == "today" and ctx.get("system_id"):
        r = tool_rooftop_day({}, ctx, L)
        used.append("rooftop_day")
        reply = (f"{r['result']}. {r['explanation']}" if "error" not in r else r["error"])
    else:
        reply = {"en": "I can tell you your subsidy, your next paperwork step, the documents you need, Delhi's free "
                       "rooftop route, or today's result for your rooftop. Try one of the questions below.",
                 "hi": "मैं आपकी सब्सिडी, कागज़ी कार्रवाई का अगला कदम, ज़रूरी कागज़, दिल्ली का मुफ़्त रूफ़टॉप रास्ता, या आपकी "
                       "छत का आज का नतीजा बता सकता हूँ। नीचे दिए सवालों में से एक पूछें।"}[L]
    if caveat and intent in ("plan", "subsidy", "next", "documents") and caveat not in reply:
        reply += ("\n" if "\n" in reply else " ") + caveat
    return {"reply": reply, "lang": L, "model": "rules", "tools": used, "actions": actions_for(used, L), "mode": "quick"}
