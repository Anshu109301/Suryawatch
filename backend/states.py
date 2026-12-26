"""State rules for rooftop solar: tariffs, free-unit schemes, state subsidies, incentives, metering rules and laws.

Four states so far: Delhi, Uttar Pradesh, Haryana and Punjab. Anything else is "other": only the central
PM Surya Ghar subsidy is counted and bills are estimated on Delhi's tariff slabs.

Every figure was checked in December 2026 against the sources listed in each state's "laws" (Delhi updated for
the Delhi Solar Energy Policy 2023 second amendment, notified 17 September 2026). Energy charges
only: fixed charges, fuel/power-purchase adjustments and electricity duty are left out, so real savings are
usually a little higher. Rules change; the app always says so and links the source.

    st = get("haryana")
    st.bill(450)                    # energy charges for 450 units a month, after the state's free-unit scheme
    st.subsidy(3.3, "1.8_to_3")     # state top-up in rupees for a 3.3 kW system and an income band
    view("punjab", "hi", kw=3.3)    # the "Rules in your state" card, in Hindi
"""
from __future__ import annotations

import math

CHECKED = "Dec 2026"
CHECKED_HI = "दिसंबर 2026"
INCOME_BANDS = ("below_1.8", "1.8_to_3", "above_3")
CENTRAL_LAW = {
    "title": {"en": "PM Surya Ghar: Muft Bijli Yojana (central)", "hi": "PM सूर्य घर: मुफ़्त बिजली योजना (केंद्र)"},
    "text": {"en": "₹30,000 per kW for the first 2 kW and ₹18,000 for the 3rd kW: at most ₹78,000 for a home. "
                   "Apply on the national portal; the money comes to your bank account after the net meter is fitted.",
             "hi": "पहले 2 kW पर ₹30,000 प्रति kW और तीसरे kW पर ₹18,000: एक घर को ज़्यादा से ज़्यादा ₹78,000। "
                   "राष्ट्रीय पोर्टल पर आवेदन करें; नेट मीटर लगने के बाद पैसा आपके बैंक खाते में आता है।"},
    "source": "pmsuryaghar.gov.in", "url": "https://pmsuryaghar.gov.in",
}


def slab_charge(units: float, slabs) -> float:
    """Energy charge (Rs) for a month on telescopic slabs [(size, rate), ...]."""
    bill, remaining = 0.0, max(0.0, units)
    for size, rate in slabs:
        take = min(remaining, size)
        bill += take * rate
        remaining -= take
        if remaining <= 0:
            break
    return bill


class State:
    key = "other"
    name = {"en": "Other state", "hi": "दूसरा राज्य"}
    discoms = ""
    slabs = [(200, 3.0), (200, 4.5), (400, 6.5), (400, 7.0), (math.inf, 8.0)]
    free_units = 0
    vnm = False                   # virtual net metering for neighbours confirmed in this state
    known = False                 # the state's own rules are in SuryaWatch

    def energy_charge(self, units: float) -> float:
        return slab_charge(units, self.slabs)

    def bill(self, units: float) -> float:
        """What the family pays in energy charges after the state's free-unit scheme."""
        return self.energy_charge(units)

    def subsidy(self, kw: float, income: str | None = None) -> float:
        return 0.0

    def gbi_rate(self, kw: float) -> float:
        """Generation-based incentive, Rs per unit made, for the first 5 years."""
        return 0.0

    def society_rate(self) -> float:
        """State top-up per kW for a housing society's common-area system (on top of the central Rs 18,000)."""
        return 0.0

    # ---- text for people
    def tariff_text(self, L):
        return {"en": "Bills use Delhi's tariff slabs as an estimate, energy charges only.",
                "hi": "बिल का अनुमान दिल्ली के टैरिफ़ स्लैब से लगाया गया है, सिर्फ़ ऊर्जा शुल्क।"}[L]

    def subsidy_text(self, L):
        return {"en": "No state subsidy counted: SuryaWatch has Delhi, Uttar Pradesh, Haryana and Punjab so far.",
                "hi": "राज्य की कोई सब्सिडी नहीं जोड़ी गई: SuryaWatch में अभी दिल्ली, उत्तर प्रदेश, हरियाणा और पंजाब हैं।"}[L]

    def metering_text(self, L):
        return {"en": "Net metering rules differ by state. Ask your electricity company before you buy.",
                "hi": "नेट मीटरिंग के नियम हर राज्य में अलग हैं। ख़रीदने से पहले अपनी बिजली कंपनी से पूछें।"}[L]

    def free_text(self, L):
        return None

    def gbi_text(self, L):
        return None

    def laws(self):
        return [CENTRAL_LAW]

    def apply_text(self, L):
        return {"en": "Apply on pmsuryaghar.gov.in with your electricity company and consumer number.",
                "hi": "pmsuryaghar.gov.in पर अपनी बिजली कंपनी और उपभोक्ता नंबर के साथ आवेदन करें।"}[L]

    def notes(self, L, units, after_units, kw, income):
        """Plan notes specific to this state. after_units: the 12 monthly units billed after solar."""
        return [{"en": "SuryaWatch doesn't have your state's rules yet: only the central subsidy is counted, and bills "
                       "are estimated with Delhi's tariff. Check your state's subsidy with your electricity company.",
                 "hi": "SuryaWatch में अभी आपके राज्य के नियम नहीं हैं: सिर्फ़ केंद्र की सब्सिडी जोड़ी गई है, और बिल का "
                       "अनुमान दिल्ली के टैरिफ़ से है। अपने राज्य की सब्सिडी अपनी बिजली कंपनी से पता करें।"}[L]]


# --------------------------------------------------------------------------- Delhi
class Delhi(State):
    key = "delhi"
    name = {"en": "Delhi", "hi": "दिल्ली"}
    discoms = "BSES Rajdhani, BSES Yamuna, Tata Power-DDL, NDMC"
    free_units = 200
    vnm = True
    known = True

    def bill(self, units):
        b = self.energy_charge(units)
        if units <= 200:
            return 0.0
        if units <= 400:
            return b - min(0.5 * b, 800.0)
        return b

    FREE_ROUTE_UNITS = 400        # homes using up to this many units a month can get free rooftop solar (2026)

    def subsidy(self, kw, income=None):
        # Second amendment (Sept 2026): Rs 26,000 per kW up to 3 kW, at most Rs 78,000; the planner also caps it
        # at the cost left after the central subsidy, as the policy does
        return round(min(26000.0 * min(kw, 3.0), 78000.0), 2)

    def gbi_rate(self, kw):
        # the Rs 3 / Rs 2 a unit incentive is no longer given to new home systems: it is paid upfront instead
        return 0.0

    def society_rate(self):
        return 11000.0            # Rs per kWp for common areas, up to 500 kWp (second amendment, 2026)

    def tariff_text(self, L):
        return {"en": "DERC slabs: 0–200 units ₹3, 201–400 ₹4.50, 401–800 ₹6.50, 801–1200 ₹7, above 1200 ₹8 a unit "
                      "(energy charges only; PPAC, fixed charges and tax extra).",
                "hi": "DERC स्लैब: 0–200 यूनिट ₹3, 201–400 ₹4.50, 401–800 ₹6.50, 801–1200 ₹7, 1200 से ऊपर ₹8 प्रति यूनिट "
                      "(सिर्फ़ ऊर्जा शुल्क; PPAC, फ़िक्स्ड चार्ज और टैक्स अलग)।"}[L]

    def subsidy_text(self, L):
        return {"en": "Delhi adds ₹26,000 per kW up to 3 kW, at most ₹78,000, on top of PM Surya Ghar: up to ₹1.56 lakh "
                      "in all for a 3 kW home (Delhi Solar Energy Policy, second amendment, 17 Sept 2026). The two together "
                      "can't be more than the system's cost.",
                "hi": "दिल्ली PM सूर्य घर के ऊपर 3 kW तक ₹26,000 प्रति kW, ज़्यादा से ज़्यादा ₹78,000 देती है: 3 kW के घर को "
                      "कुल ₹1.56 लाख तक (दिल्ली सौर ऊर्जा नीति, दूसरा संशोधन, 17 सितंबर 2026)। दोनों मिलाकर सिस्टम की कीमत "
                      "से ज़्यादा नहीं हो सकतीं।"}[L]

    def free_text(self, L):
        return {"en": "Up to 200 units a month: bill ₹0. 201–400 units: 50% off, up to ₹800 (Delhi Government power "
                      "subsidy, if you have opted in).",
                "hi": "महीने में 200 यूनिट तक: बिल ₹0। 201–400 यूनिट: 50% छूट, ₹800 तक (दिल्ली सरकार की बिजली सब्सिडी, "
                      "अगर आपने इसे चुना है)।"}[L]

    def gbi_text(self, L):
        return {"en": "Not for new home systems since September 2026: the old ₹3 or ₹2 a unit incentive is now paid "
                      "upfront, inside the bigger subsidy. Homes that already get it keep it.",
                "hi": "सितंबर 2026 से नए घरेलू सिस्टम को नहीं: पुराना ₹3 या ₹2 प्रति यूनिट प्रोत्साहन अब बड़ी सब्सिडी के "
                      "अंदर पहले ही दे दिया जाता है। जिन घरों को यह पहले से मिल रहा है, उन्हें मिलता रहेगा।"}[L]

    def metering_text(self, L):
        return {"en": "Net metering under the DERC Net Metering Regulations, 2014: surplus units are carried to your next "
                      "bill. Neighbours can share one system through virtual net metering (DERC guidelines, 2019).",
                "hi": "DERC नेट मीटरिंग विनियम, 2014 के तहत नेट मीटरिंग: अतिरिक्त यूनिट अगले बिल में जुड़ती हैं। पड़ोसी "
                      "वर्चुअल नेट मीटरिंग (DERC दिशानिर्देश, 2019) से एक सिस्टम साझा कर सकते हैं।"}[L]

    def laws(self):
        return [CENTRAL_LAW, {
            "title": {"en": "Delhi Solar Energy Policy 2023, second amendment (17 Sept 2026)",
                      "hi": "दिल्ली सौर ऊर्जा नीति 2023, दूसरा संशोधन (17 सितंबर 2026)"},
            "text": {"en": "Homes: ₹26,000 per kW up to 3 kW, at most ₹78,000, on top of the central subsidy (it replaced the "
                           "earlier ₹10,000 per kW, up to ₹30,000). The ₹3 or ₹2 a unit incentive is paid upfront instead for "
                           "new homes. Housing societies: ₹11,000 per kWp for common areas, up to 500 kWp. Runs to March 2030.",
                     "hi": "घर: 3 kW तक ₹26,000 प्रति kW, ज़्यादा से ज़्यादा ₹78,000, केंद्र की सब्सिडी के ऊपर (पहले ₹10,000 प्रति "
                           "kW, ₹30,000 तक था)। नए घरों को ₹3 या ₹2 प्रति यूनिट प्रोत्साहन की जगह यह पैसा पहले ही मिलता है। "
                           "हाउसिंग सोसाइटी: साझा जगहों के लिए ₹11,000 प्रति kWp, 500 kWp तक। मार्च 2030 तक लागू।"},
            "source": "Delhi Solar Portal (solar.delhi.gov.in)", "url": "https://solar.delhi.gov.in/page/state-subsidy",
        }, {
            "title": {"en": "Free rooftop solar for homes using up to 400 units", "hi": "400 यूनिट तक वाले घरों को मुफ़्त रूफ़टॉप सोलर"},
            "text": {"en": "A 2 or 3 kW system with nothing to pay upfront, installed by a vendor the government selects. "
                           "Register your consent on solar.delhi.gov.in. Over 1.27 lakh homes had applied by November 2026, "
                           "when vendor selection was still pending.",
                     "hi": "2 या 3 kW का सिस्टम, पहले कुछ नहीं देना, सरकार द्वारा चुना गया वेंडर लगाएगा। solar.delhi.gov.in पर "
                           "अपनी सहमति दर्ज करें। नवंबर 2026 तक 1.27 लाख से ज़्यादा घरों ने आवेदन किया था; तब तक वेंडर चुने "
                           "जाने बाकी थे।"},
            "source": "Indian Masterminds, Nov 2026",
            "url": "https://indianmasterminds.com/news/delhi-rooftop-solar-scheme-pm-surya-ghar-applications-250677/",
        }, {
            "title": {"en": "DERC Net Metering Regulations, 2014, and Group and Virtual Net Metering Guidelines, 2019",
                      "hi": "DERC नेट मीटरिंग विनियम, 2014, और ग्रुप व वर्चुअल नेट मीटरिंग दिशानिर्देश, 2019"},
            "text": {"en": "Net metering for homes; virtual net metering lets neighbours share one system's units on their "
                           "own bills (used by SuryaWatch's Pool).",
                     "hi": "घरों के लिए नेट मीटरिंग; वर्चुअल नेट मीटरिंग से पड़ोसी एक सिस्टम की यूनिट अपने-अपने बिल में बाँट "
                           "सकते हैं (SuryaWatch का पूल इसी पर चलता है)।"},
            "source": "Delhi Electricity Regulatory Commission", "url": "https://derc.gov.in",
        }]

    def apply_text(self, L):
        return {"en": "Apply on pmsuryaghar.gov.in. Your electricity company (BSES, Tata Power-DDL or NDMC) fits the net "
                      "meter. For Delhi's top-up, register on solar.delhi.gov.in and give your electricity company your bank "
                      "details: it comes in your first bill after the net meter.",
                "hi": "pmsuryaghar.gov.in पर आवेदन करें। आपकी बिजली कंपनी (BSES, टाटा पावर-DDL या NDMC) नेट मीटर लगाती है। "
                      "दिल्ली की अतिरिक्त सब्सिडी के लिए solar.delhi.gov.in पर पंजीकरण करें और बिजली कंपनी को अपने बैंक की "
                      "जानकारी दें: यह नेट मीटर के बाद आपके पहले बिल में मिलती है।"}[L]

    def notes(self, L, units, after_units, kw, income):
        out = []
        if units <= 200:
            out.append({"en": "Your bill is already ₹0 under the Delhi free-200-units scheme, so most of your return comes "
                              "from the credit for surplus units sent to the grid.",
                        "hi": "दिल्ली की 200 यूनिट मुफ़्त योजना से आपका बिल पहले ही ₹0 है, इसलिए आपका ज़्यादातर फ़ायदा ग्रिड को "
                              "दी गई अतिरिक्त बिजली के क्रेडिट से आता है।"}[L])
        if units <= self.FREE_ROUTE_UNITS:
            out.append({"en": "You use 400 units a month or less, so you may qualify for Delhi's free rooftop solar: a 2 or "
                              "3 kW system with nothing to pay upfront, from a vendor the government selects. Register your "
                              "consent on solar.delhi.gov.in. Vendor selection was still pending in November 2026.",
                        "hi": "आप महीने में 400 यूनिट या कम इस्तेमाल करते हैं, इसलिए आपको दिल्ली का मुफ़्त रूफ़टॉप सोलर मिल सकता "
                              "है: 2 या 3 kW का सिस्टम, पहले कुछ नहीं देना, सरकार द्वारा चुना गया वेंडर। solar.delhi.gov.in पर "
                              "अपनी सहमति दर्ज करें। नवंबर 2026 तक वेंडर चुने जाने बाकी थे।"}[L])
        return out


# --------------------------------------------------------------------------- Uttar Pradesh
class UttarPradesh(State):
    key = "up"
    name = {"en": "Uttar Pradesh", "hi": "उत्तर प्रदेश"}
    discoms = "PVVNL, MVVNL, DVVNL, PuVVNL, KESCo (UPPCL), NPCL"
    slabs = [(150, 5.5), (150, 6.0), (200, 6.5), (math.inf, 7.0)]
    known = True

    def subsidy(self, kw, income=None):
        return min(15000.0 * kw, 30000.0)

    def tariff_text(self, L):
        return {"en": "UPERC urban domestic slabs: 0–150 units ₹5.50, 151–300 ₹6, 301–500 ₹6.50, above 500 ₹7 a unit. "
                      "Unchanged since 2019-20 and kept for 2026-27 (fixed charges and duty extra).",
                "hi": "UPERC शहरी घरेलू स्लैब: 0–150 यूनिट ₹5.50, 151–300 ₹6, 301–500 ₹6.50, 500 से ऊपर ₹7 प्रति यूनिट। "
                      "2019-20 से नहीं बदले, 2026-27 में भी वही (फ़िक्स्ड चार्ज और ड्यूटी अलग)।"}[L]

    def subsidy_text(self, L):
        return {"en": "Uttar Pradesh adds ₹15,000 per kW, up to ₹30,000 per home, on top of PM Surya Ghar "
                      "(UP Solar Energy Policy 2022): up to ₹1.08 lakh in all for a 3 kW home.",
                "hi": "उत्तर प्रदेश PM सूर्य घर के ऊपर ₹15,000 प्रति kW, हर घर को ज़्यादा से ज़्यादा ₹30,000 देता है "
                      "(उत्तर प्रदेश सौर ऊर्जा नीति 2022): 3 kW के घर को कुल ₹1.08 लाख तक।"}[L]

    def metering_text(self, L):
        return {"en": "Net metering for domestic (LMV-1) homes under the UPERC Rooftop Solar PV Grid Interactive System "
                      "Gross/Net Metering Regulations, 2019: one two-way meter, surplus units carried forward.",
                "hi": "UPERC रूफ़टॉप सोलर PV ग्रिड इंटरैक्टिव सिस्टम ग्रॉस/नेट मीटरिंग विनियम, 2019 के तहत घरेलू (LMV-1) "
                      "घरों के लिए नेट मीटरिंग: एक दो-तरफ़ा मीटर, अतिरिक्त यूनिट आगे जुड़ती हैं।"}[L]

    def laws(self):
        return [CENTRAL_LAW, {
            "title": {"en": "Uttar Pradesh Solar Energy Policy 2022", "hi": "उत्तर प्रदेश सौर ऊर्जा नीति 2022"},
            "text": {"en": "State subsidy of ₹15,000 per kW, capped at ₹30,000 per home, on top of central help. Valid for "
                           "5 years from November 2022; aims for 4.5 GW of rooftop solar on homes.",
                     "hi": "राज्य की सब्सिडी ₹15,000 प्रति kW, हर घर को ज़्यादा से ज़्यादा ₹30,000, केंद्र की मदद के ऊपर। "
                           "नवंबर 2022 से 5 साल तक लागू; घरों पर 4.5 GW रूफ़टॉप सोलर का लक्ष्य।"},
            "source": "JMK Research", "url": "https://jmkresearch.com/uttar-pradesh-issues-new-solar-policy-targets-22-gw-of-solar-power-by-2026-27/",
        }, {
            "title": {"en": "UPERC Rooftop Solar PV Gross/Net Metering Regulations, 2019 (amended 2022)",
                      "hi": "UPERC रूफ़टॉप सोलर PV ग्रॉस/नेट मीटरिंग विनियम, 2019 (संशोधन 2022)"},
            "text": {"en": "Net metering for domestic and farm connections, self-owned or third-party owned.",
                     "hi": "घरेलू और खेती के कनेक्शनों के लिए नेट मीटरिंग, अपना सिस्टम हो या किसी और कंपनी का।"},
            "source": "Power Line", "url": "https://powerline.net.in/2019/01/08/uperc-notifies-rooftop-solar-pv-grid-interactive-system-gross-net-metering-regulations-2019/",
        }, {
            "title": {"en": "Tariff kept unchanged for 2026-27", "hi": "2026-27 में टैरिफ़ में कोई बदलाव नहीं"},
            "text": {"en": "UP's power tariffs are unchanged for the seventh year in a row.",
                     "hi": "उत्तर प्रदेश में लगातार सातवें साल बिजली की दरें नहीं बदलीं।"},
            "source": "PSU Watch, July 2026", "url": "https://psuwatch.com/newsupdates/power-tariffs-to-remain-unchanged-in-up-for-7th-straight-year-govt",
        }]

    def apply_text(self, L):
        return {"en": "Apply on pmsuryaghar.gov.in; the state top-up is handled by UPNEDA (upneda.org.in). Your UPPCL "
                      "company fits the net meter.",
                "hi": "pmsuryaghar.gov.in पर आवेदन करें; राज्य की अतिरिक्त सब्सिडी UPNEDA (upneda.org.in) देता है। आपकी "
                      "UPPCL कंपनी नेट मीटर लगाती है।"}[L]

    def notes(self, L, units, after_units, kw, income):
        return []


# --------------------------------------------------------------------------- Haryana
class Haryana(State):
    key = "haryana"
    name = {"en": "Haryana", "hi": "हरियाणा"}
    discoms = "UHBVN, DHBVN"
    small = [(50, 2.20), (50, 2.70)]                                     # homes using 100 units or less a month
    slabs = [(150, 2.95), (150, 5.25), (200, 6.45), (math.inf, 7.10)]    # above 100 units, from the first unit
    known = True

    def energy_charge(self, units):
        return slab_charge(units, self.small if units <= 100 else self.slabs)

    def subsidy(self, kw, income=None):
        if income == "below_1.8":
            return 50000.0
        if income == "1.8_to_3":
            return min(10000.0 * kw, 20000.0)
        return 0.0

    def tariff_text(self, L):
        return {"en": "HERC slabs (2025-26, kept for 2026-27): up to 100 units a month, 0–50 ₹2.20 and 51–100 ₹2.70; "
                      "above 100, 0–150 ₹2.95, 151–300 ₹5.25, 301–500 ₹6.45, above 500 ₹7.10 a unit. No fixed charge up "
                      "to 300 units.",
                "hi": "HERC स्लैब (2025-26, 2026-27 में भी वही): महीने में 100 यूनिट तक, 0–50 ₹2.20 और 51–100 ₹2.70; "
                      "100 से ऊपर, 0–150 ₹2.95, 151–300 ₹5.25, 301–500 ₹6.45, 500 से ऊपर ₹7.10 प्रति यूनिट। 300 यूनिट "
                      "तक कोई फ़िक्स्ड चार्ज नहीं।"}[L]

    def subsidy_text(self, L):
        return {"en": "Haryana's top-up depends on family income: below ₹1.8 lakh a year, ₹50,000 (Antyodaya families, "
                      "first come first served; with the central ₹60,000 a 2 kW system is almost free); ₹1.8–3 lakh, "
                      "₹10,000 per kW up to ₹20,000; above ₹3 lakh, none.",
                "hi": "हरियाणा की अतिरिक्त सब्सिडी परिवार की आय पर निर्भर है: साल में ₹1.8 लाख से कम, ₹50,000 (अंत्योदय "
                      "परिवार, पहले आओ पहले पाओ; केंद्र के ₹60,000 के साथ 2 kW सिस्टम लगभग मुफ़्त); ₹1.8–3 लाख, ₹10,000 "
                      "प्रति kW, ₹20,000 तक; ₹3 लाख से ऊपर, कुछ नहीं।"}[L]

    def metering_text(self, L):
        return {"en": "Net metering under the HERC Rooftop Solar Grid Interactive Systems Regulations, 2021. A 2025 draft "
                      "amendment would pay surplus units at 75% of the latest SECI tariff and reset the balance every April.",
                "hi": "HERC रूफ़टॉप सोलर ग्रिड इंटरैक्टिव सिस्टम विनियम, 2021 के तहत नेट मीटरिंग। 2025 के एक प्रस्तावित "
                      "संशोधन में अतिरिक्त यूनिट का भुगतान SECI की ताज़ा दर के 75% पर होगा और हर अप्रैल हिसाब शून्य होगा।"}[L]

    def laws(self):
        return [CENTRAL_LAW, {
            "title": {"en": "Haryana state help under PM Surya Ghar", "hi": "PM सूर्य घर के तहत हरियाणा की मदद"},
            "text": {"en": "Income below ₹1.8 lakh: ₹50,000 extra. Income ₹1.8–3 lakh: ₹10,000 per kW, up to ₹20,000. "
                           "Haryana aims for 2.22 lakh rooftop systems by March 2027, with interest-free help.",
                     "hi": "आय ₹1.8 लाख से कम: ₹50,000 अतिरिक्त। आय ₹1.8–3 लाख: ₹10,000 प्रति kW, ₹20,000 तक। हरियाणा का "
                           "लक्ष्य मार्च 2027 तक 2.22 लाख रूफ़टॉप सिस्टम है, बिना ब्याज की मदद के साथ।"},
            "source": "The Tribune, Aug 2024; Energetica India, June 2026",
            "url": "https://www.tribuneindia.com/news/haryana/cm-gives-financial-aid-to-57-under-pms-muft-bijli-yojana",
        }, {
            "title": {"en": "HERC Rooftop Solar Grid Interactive Systems Regulations, 2021",
                      "hi": "HERC रूफ़टॉप सोलर ग्रिड इंटरैक्टिव सिस्टम विनियम, 2021"},
            "text": {"en": "Net and gross metering for rooftop solar. Draft second amendment (Aug 2025): surplus paid at 75% "
                           "of the latest SECI tariff, yearly reset, and no cap of 90% of your yearly use.",
                     "hi": "रूफ़टॉप सोलर के लिए नेट और ग्रॉस मीटरिंग। दूसरा प्रस्तावित संशोधन (अगस्त 2025): अतिरिक्त बिजली का "
                           "भुगतान SECI की ताज़ा दर के 75% पर, हर साल हिसाब शून्य, और सालाना खपत के 90% की सीमा ख़त्म।"},
            "source": "Energetica India, Aug 2025",
            "url": "https://energetica-india.net/news/haryana-proposes-amendments-to-rooftop-solar-regulations-to-align-with-pm-surya-ghar-yojana",
        }, {
            "title": {"en": "Solar is compulsory on big new homes", "hi": "बड़े नए घरों पर सोलर ज़रूरी"},
            "text": {"en": "New homes on plots of 500 square yards or more must install rooftop solar (Haryana Renewable "
                           "Energy Department).",
                     "hi": "500 वर्ग गज़ या उससे बड़े प्लॉट पर बने नए घरों में रूफ़टॉप सोलर लगाना ज़रूरी है (हरियाणा "
                           "नवीकरणीय ऊर्जा विभाग)।"},
            "source": "CSIS India States", "url": "https://indianstates.csis.org/articles/2018-01-10-haryana-mandates-all-new-residential-buildings-to-install-a-solar-pv-power-plant/haryana-mandates-all-new-residential-buildings-to-install-a-solar-pv-power-plant",
        }, {
            "title": {"en": "Tariff kept unchanged for 2026-27", "hi": "2026-27 में टैरिफ़ में कोई बदलाव नहीं"},
            "text": {"en": "HERC kept the 2025-26 rates; prepaid smart meters get a 5% rebate.",
                     "hi": "HERC ने 2025-26 की दरें ही रखीं; प्रीपेड स्मार्ट मीटर पर 5% छूट।"},
            "source": "TaxTMI, 2026", "url": "https://www.taxtmi.com/news?id=71785",
        }]

    def apply_text(self, L):
        return {"en": "Apply on pmsuryaghar.gov.in. Your company (UHBVN or DHBVN) fits the net meter; HAREDA "
                      "(hareda.gov.in) runs the state help.",
                "hi": "pmsuryaghar.gov.in पर आवेदन करें। आपकी कंपनी (UHBVN या DHBVN) नेट मीटर लगाती है; राज्य की मदद "
                      "HAREDA (hareda.gov.in) देता है।"}[L]

    def notes(self, L, units, after_units, kw, income):
        if income in ("below_1.8", "1.8_to_3"):
            return []
        return [{"en": "If your family's income is below ₹1.8 lakh a year, Haryana adds ₹50,000; between ₹1.8 and 3 lakh, "
                       "₹10,000 per kW (up to ₹20,000). Choose your income under Advanced to include it.",
                 "hi": "अगर आपके परिवार की आय साल में ₹1.8 लाख से कम है, तो हरियाणा ₹50,000 और देता है; ₹1.8 से 3 लाख के बीच, "
                       "₹10,000 प्रति kW (₹20,000 तक)। इसे जोड़ने के लिए 'और विकल्प' में अपनी आय चुनें।"}[L]]


# --------------------------------------------------------------------------- Punjab
class Punjab(State):
    key = "punjab"
    name = {"en": "Punjab", "hi": "पंजाब"}
    discoms = "PSPCL"
    slabs = [(300, 4.25), (math.inf, 7.05)]       # FY 2026-27, connected load 2-7 kW
    free_units = 300
    known = True

    def bill(self, units):
        # 300 units a month free; cross it and every unit is billed (general category)
        return 0.0 if units <= 300 else self.energy_charge(units)

    def tariff_text(self, L):
        return {"en": "PSERC 2026-27 (load 2–7 kW): 0–300 units ₹4.25, above 300 ₹7.05 a unit (₹3.85 up to 2 kW, ₹5 for "
                      "7–20 kW). Fixed charges and duty extra.",
                "hi": "PSERC 2026-27 (लोड 2–7 kW): 0–300 यूनिट ₹4.25, 300 से ऊपर ₹7.05 प्रति यूनिट (2 kW तक ₹3.85, "
                      "7–20 kW पर ₹5)। फ़िक्स्ड चार्ज और ड्यूटी अलग।"}[L]

    def subsidy_text(self, L):
        return {"en": "No extra state subsidy for homes: only PM Surya Ghar.",
                "hi": "घरों के लिए राज्य की कोई अतिरिक्त सब्सिडी नहीं: सिर्फ़ PM सूर्य घर।"}[L]

    def free_text(self, L):
        return {"en": "300 units a month free (600 on a two-month bill). Cross it by even one unit and every unit is "
                      "billed (general category).",
                "hi": "महीने में 300 यूनिट मुफ़्त (दो महीने के बिल पर 600)। एक यूनिट भी ज़्यादा हुई तो हर यूनिट का बिल बनता "
                      "है (सामान्य श्रेणी)।"}[L]

    def metering_text(self, L):
        return {"en": "Net metering under the PSERC Grid Interactive Rooftop Solar PV Systems Regulations, 2021, up to your "
                      "sanctioned load. Since August 2026 the agreement is signed online, and homes up to 10 kW pay no "
                      "application or meter-testing fee.",
                "hi": "PSERC ग्रिड इंटरैक्टिव रूफ़टॉप सोलर PV सिस्टम विनियम, 2021 के तहत, स्वीकृत लोड तक नेट मीटरिंग। अगस्त "
                      "2026 से समझौता ऑनलाइन होता है, और 10 kW तक के घरों से आवेदन या मीटर जाँच की फ़ीस नहीं ली जाती।"}[L]

    def laws(self):
        return [CENTRAL_LAW, {
            "title": {"en": "Punjab free power: 300 units a month", "hi": "पंजाब की मुफ़्त बिजली: महीने में 300 यूनिट"},
            "text": {"en": "Since July 2022. Up to the limit the bill is ₹0; above it, every unit is charged at normal rates.",
                     "hi": "जुलाई 2022 से। सीमा तक बिल ₹0; उससे ऊपर हर यूनिट सामान्य दर पर लगती है।"},
            "source": "The Daily Pioneer, June 2026", "url": "https://dailypioneer.com/news/how-punjabs-300-unit-free-electricity-scheme-actually-works",
        }, {
            "title": {"en": "PSERC Grid Interactive Rooftop Solar PV Systems Regulations, 2021",
                      "hi": "PSERC ग्रिड इंटरैक्टिव रूफ़टॉप सोलर PV सिस्टम विनियम, 2021"},
            "text": {"en": "Net metering, net billing and gross metering. August 2026 order: online net-metering agreement; "
                           "fees waived for homes up to 10 kW.",
                     "hi": "नेट मीटरिंग, नेट बिलिंग और ग्रॉस मीटरिंग। अगस्त 2026 का आदेश: नेट मीटरिंग समझौता ऑनलाइन; 10 kW तक "
                           "के घरों की फ़ीस माफ़।"},
            "source": "SolarQuarter, Sept 2026", "url": "https://solarquarter.com/2026/09/07/punjab-regulator-approves-digital-net-metering-agreements-for-rooftop-solar-connections/",
        }, {
            "title": {"en": "Tariff cut for 2026-27", "hi": "2026-27 में टैरिफ़ में कटौती"},
            "text": {"en": "Domestic rates cut by up to ₹1.50 a unit from 1 April 2026; above 300 units, 70 paise less.",
                     "hi": "1 अप्रैल 2026 से घरेलू दरें ₹1.50 प्रति यूनिट तक कम; 300 यूनिट से ऊपर 70 पैसे कम।"},
            "source": "TaxTMI, March 2026", "url": "https://www.taxtmi.com/news?id=71431",
        }]

    def apply_text(self, L):
        return {"en": "Apply on pmsuryaghar.gov.in. PSPCL (pspcl.in) fits the net meter; PEDA (peda.gov.in) is the state "
                      "solar agency.",
                "hi": "pmsuryaghar.gov.in पर आवेदन करें। PSPCL (pspcl.in) नेट मीटर लगाता है; PEDA (peda.gov.in) राज्य की "
                      "सौर एजेंसी है।"}[L]

    def notes(self, L, units, after_units, kw, income):
        if units <= 300:
            return [{"en": "Your bill is already ₹0 under Punjab's 300 free units, so solar saves you little: only the "
                           "credit for surplus units counts.",
                     "hi": "पंजाब की 300 मुफ़्त यूनिट से आपका बिल पहले ही ₹0 है, इसलिए सोलर से बचत कम होगी: सिर्फ़ अतिरिक्त "
                           "यूनिट का क्रेडिट मिलेगा।"}[L]]
        under = sum(1 for u in after_units if u <= 300)
        if under:
            return [{"en": f"Solar brings your billed units to 300 or less in {under} of 12 months, and Punjab's free-units "
                           "scheme then wipes out the whole bill. This assumes the free units apply to the units billed "
                           "after net metering: confirm with PSPCL.",
                     "hi": f"सोलर से 12 में से {under} महीनों में आपकी बिल वाली यूनिट 300 या उससे कम हो जाती हैं, और तब पंजाब "
                           "की मुफ़्त यूनिट योजना पूरा बिल माफ़ कर देती है। यह मानकर कि नेट मीटरिंग के बाद की यूनिट पर मुफ़्त "
                           "यूनिट लागू होती हैं: PSPCL से पक्का कर लें।"}[L]]
        return []


STATES = {s.key: s for s in (Delhi(), UttarPradesh(), Haryana(), Punjab(), State())}
ALIASES = {"uttar pradesh": "up", "uttar_pradesh": "up", "u.p.": "up", "nct of delhi": "delhi", "new delhi": "delhi"}


def get(key) -> State:
    """The state's rules; unknown or missing -> Delhi for a missing value (the app's first city), "other" otherwise."""
    if key is None or str(key).strip() == "":
        return STATES["delhi"]
    k = str(key).strip().lower()
    return STATES.get(ALIASES.get(k, k), STATES["other"])


def income_band(value) -> str | None:
    return value if value in INCOME_BANDS else None


def view(key, lang="en", kw: float | None = None, income=None) -> dict:
    """Everything the 'Rules in your state' card shows, in one language."""
    st = get(key)
    L = "hi" if str(lang or "").startswith("hi") else "en"
    out = {
        "key": st.key, "name": st.name[L], "known": st.known, "checked": CHECKED_HI if L == "hi" else CHECKED,
        "discoms": st.discoms, "vnm": st.vnm, "free_units": st.free_units,
        "tariff": st.tariff_text(L), "subsidy": st.subsidy_text(L), "free": st.free_text(L), "gbi": st.gbi_text(L),
        "metering": st.metering_text(L), "apply": st.apply_text(L),
        "laws": [{"title": x["title"][L], "text": x["text"][L], "source": x["source"], "url": x["url"]} for x in st.laws()],
    }
    if kw is not None:
        out["state_subsidy"] = round(st.subsidy(kw, income_band(income)), 0)
        out["gbi_rate"] = st.gbi_rate(kw)
    return out


def summary() -> list[dict]:
    return [{"key": s.key, "name": s.name, "known": s.known} for s in STATES.values()]
