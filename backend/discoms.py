"""Which electricity company (DISCOM) serves a home, worked out from its state and the area the map gives.

The map's reverse lookup (OpenStreetMap) names the district and locality of the pin. Each state's companies
serve fixed areas:
  Delhi    North and North West: Tata Power-DDL; South and West: BSES Rajdhani; East and Central: BSES Yamuna;
           the NDMC area (Lutyens' Delhi): NDMC; the Cantonment: MES
  Haryana  north: UHBVN; south: DHBVN (by district)
  Punjab   PSPCL everywhere
  UP       western districts (incl. Noida and Ghaziabad): PVVNL; Greater Noida: NPCL; Kanpur city: KESCo;
           Agra city: Torrent Power; Lucknow: MVVNL; Varanasi: PuVVNL; elsewhere the bill names it
Delhi's company boundaries do not follow district lines exactly, so the answer is labelled "likely" and the user
is always told that the bill shows the company for sure.
"""
from __future__ import annotations

import re

import states

COMPANIES = {
    "tpddl": {"name": {"en": "Tata Power-DDL", "hi": "टाटा पावर-DDL"}, "site": "https://www.tatapower-ddl.com"},
    "brpl": {"name": {"en": "BSES Rajdhani", "hi": "BSES राजधानी"}, "site": "https://www.bsesdelhi.com"},
    "bypl": {"name": {"en": "BSES Yamuna", "hi": "BSES यमुना"}, "site": "https://www.bsesdelhi.com"},
    "ndmc": {"name": {"en": "NDMC", "hi": "NDMC"}, "site": "https://www.ndmc.gov.in"},
    "mes": {"name": {"en": "MES (Delhi Cantonment)", "hi": "MES (दिल्ली छावनी)"}, "site": None},
    "uhbvn": {"name": {"en": "UHBVN (Uttar Haryana Bijli Vitran Nigam)", "hi": "UHBVN (उत्तर हरियाणा बिजली वितरण निगम)"},
              "site": "https://www.uhbvn.org.in"},
    "dhbvn": {"name": {"en": "DHBVN (Dakshin Haryana Bijli Vitran Nigam)", "hi": "DHBVN (दक्षिण हरियाणा बिजली वितरण निगम)"},
              "site": "https://www.dhbvn.org.in"},
    "pspcl": {"name": {"en": "PSPCL (Punjab State Power Corporation)", "hi": "PSPCL (पंजाब राज्य बिजली निगम)"},
              "site": "https://www.pspcl.in"},
    "pvvnl": {"name": {"en": "PVVNL (Paschimanchal Vidyut Vitran Nigam)", "hi": "PVVNL (पश्चिमांचल विद्युत वितरण निगम)"},
              "site": "https://www.pvvnl.org"},
    "npcl": {"name": {"en": "NPCL (Noida Power Company)", "hi": "NPCL (नोएडा पावर कंपनी)"}, "site": "https://www.noidapower.com"},
    "kesco": {"name": {"en": "KESCo (Kanpur)", "hi": "KESCo (कानपुर)"}, "site": "https://www.kesco.co.in"},
    "torrent": {"name": {"en": "Torrent Power (Agra)", "hi": "टोरेंट पावर (आगरा)"}, "site": "https://www.torrentpower.com"},
    "mvvnl": {"name": {"en": "MVVNL (Madhyanchal Vidyut Vitran Nigam)", "hi": "MVVNL (मध्यांचल विद्युत वितरण निगम)"}, "site": None},
    "dvvnl": {"name": {"en": "DVVNL (Dakshinanchal Vidyut Vitran Nigam)", "hi": "DVVNL (दक्षिणांचल विद्युत वितरण निगम)"}, "site": None},
    "puvvnl": {"name": {"en": "PuVVNL (Purvanchal Vidyut Vitran Nigam)", "hi": "PuVVNL (पूर्वांचल विद्युत वितरण निगम)"}, "site": None},
}
IN_STATE = {
    "delhi": ["brpl", "bypl", "tpddl", "ndmc", "mes"],
    "haryana": ["uhbvn", "dhbvn"],
    "punjab": ["pspcl"],
    "up": ["pvvnl", "mvvnl", "dvvnl", "puvvnl", "kesco", "npcl", "torrent"],
}

# Delhi: zones by district (checked in this order, so "north west" wins over "north"), then well-known localities
DELHI_ZONES = [("north west", "tpddl"), ("north east", "bypl"), ("south west", "brpl"), ("south east", "brpl"),
               ("shahdara", "bypl"), ("central", "bypl"), ("east", "bypl"), ("south", "brpl"), ("west", "brpl"),
               ("north", "tpddl")]
DELHI_PLACES = {
    "tpddl": ["rohini", "pitampura", "shalimar bagh", "model town", "civil lines", "narela", "bawana", "ashok vihar",
              "wazirpur", "keshav puram", "mukherjee nagar", "burari", "adarsh nagar", "jahangirpuri"],
    "bypl": ["chandni chowk", "darya ganj", "daryaganj", "dilshad garden", "jhilmil", "karawal nagar", "krishna nagar",
             "laxmi nagar", "mayur vihar", "vasundhara enclave", "nand nagri", "nandnagri", "paharganj", "pahar ganj",
             "patel nagar", "shankar road", "yamuna vihar", "preet vihar", "shahdara"],
    "brpl": ["vasant vihar", "vasant kunj", "munirka", "mahipalpur", "dwarka", "janakpuri", "saket"],
    "ndmc": ["connaught place", "chanakyapuri", "lodhi", "golf links", "sarojini nagar", "gole market", "mandir marg",
             "kidwai nagar", "rashtrapati bhavan", "india gate", "khan market", "jor bagh", "netaji nagar", "pandara"],
}
HARYANA = {
    "dhbvn": ["hisar", "fatehabad", "sirsa", "bhiwani", "charkhi dadri", "dadri", "mahendragarh", "narnaul", "rewari",
              "gurugram", "gurgaon", "nuh", "mewat", "faridabad", "palwal"],
    "uhbvn": ["panchkula", "ambala", "yamunanagar", "yamuna nagar", "kurukshetra", "kaithal", "karnal", "panipat",
              "sonipat", "sonepat", "jind", "rohtak", "jhajjar"],
}
UP_PVVNL = ["meerut", "baghpat", "ghaziabad", "gautam buddha nagar", "gautam budh nagar", "noida", "hapur", "bulandshahr",
            "muzaffarnagar", "shamli", "saharanpur", "bijnor", "moradabad", "amroha", "rampur", "sambhal"]

NOTES = {
    "state": {"en": "{name} supplies electricity across {state}.",
              "hi": "{state} में बिजली {name} देती है।"},
    "district": {"en": "From your district ({area}). The company's name is printed on your electricity bill.",
                 "hi": "आपके ज़िले ({area}) के हिसाब से। कंपनी का नाम आपके बिजली बिल पर छपा होता है।"},
    "area": {"en": "Likely, from your area ({area}). Company boundaries don't follow districts exactly, so check the "
                   "name on your electricity bill.",
             "hi": "आपके इलाके ({area}) के हिसाब से संभावित। कंपनियों की सीमा ज़िलों से पूरी तरह मेल नहीं खाती, इसलिए "
                   "अपने बिजली बिल पर नाम देख लें।"},
    "unknown": {"en": "Your electricity bill names your company.",
                "hi": "आपकी बिजली कंपनी का नाम आपके बिल पर छपा होता है।"},
}


def _norm(s) -> str:
    s = str(s or "").lower()
    s = re.sub(r"\b(district|tahsil|tehsil|sub-?division|zone)\b", " ", s)
    s = re.sub(r"[^a-z\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _has(text: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def _pick(text: str, names) -> bool:
    return any(_has(text, n) for n in names)


def find(state, district=None, place=None) -> tuple[str | None, str, list[str]]:
    """(company key or None, how it was decided: state | district | area | unknown, candidate keys)."""
    key = states.get(state).key
    d, p = _norm(district), _norm(place)
    both = f"{d} {p}".strip()
    cands = IN_STATE.get(key, [])
    if key == "punjab":
        return "pspcl", "state", cands
    if key == "haryana":
        for co, names in HARYANA.items():
            if _pick(both, names):
                return co, "district", cands
        return None, "unknown", cands
    if key == "delhi":
        if _pick(both, ["cantonment", "cantt"]):
            return "mes", "area", cands
        for co, names in DELHI_PLACES.items():
            if _pick(p, names):
                return co, "area", cands
        if d and not _has(d, "new delhi"):
            for zone, co in DELHI_ZONES:
                if _has(d, zone):
                    return co, "area", cands
        for co, names in DELHI_PLACES.items():
            if _pick(d, names):
                return co, "area", cands
        return None, "unknown", (["ndmc", "brpl", "mes"] if _has(d, "new delhi") else cands)
    if key == "up":
        if _pick(both, ["greater noida", "noida extension"]):
            return "npcl", "area", cands
        if _pick(both, UP_PVVNL):
            return "pvvnl", "district", cands
        if _has(p, "kanpur"):
            return "kesco", "area", cands
        if _has(p, "agra"):
            return "torrent", "area", cands
        if _has(both, "lucknow"):
            return "mvvnl", "district", cands
        if _has(both, "varanasi"):
            return "puvvnl", "district", cands
        return None, "unknown", cands
    return None, "unknown", []


def locate(state, district=None, place=None, lang="en") -> dict:
    """What the app shows: the company (or None), why, and the other companies in the state."""
    L = "hi" if str(lang or "").startswith("hi") else "en"
    st = states.get(state)
    co, how, cands = find(state, district, place)
    bits = [x.strip() for x in f"{place or ''},{district or ''}".split(",") if x.strip()]
    area = ", ".join(x for i, x in enumerate(bits) if x.lower() not in [y.lower() for y in bits[:i]])[:80]
    name = COMPANIES[co]["name"][L] if co else None
    note = NOTES[how][L].format(name=name or "", state=st.name[L], area=area or "—")
    return {
        "key": co, "name": name, "site": COMPANIES[co]["site"] if co else None, "basis": how,
        "sure": how in ("state", "district"), "note": note,
        "others": [COMPANIES[c]["name"][L] for c in cands if c != co],
    }
