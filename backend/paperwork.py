"""Get your subsidy: the PM Surya Ghar paperwork as a personal checklist, in English or Hindi.

Our survey (Dec 2026) found subsidy paperwork the second-biggest barrier for families without solar. This module
turns the scheme's steps into one checklist for the family's state: who does each step (you, the vendor, the
electricity company), the documents to keep ready, the ways to go solar, and the mistakes that get applications
stuck. Checked December 2026 against the sources in SOURCES; amounts come from states.py and planner.py, so the
checklist and the plan always agree.

    guide("delhi", "hi", kw=3.3, units=450)
"""
from __future__ import annotations

import planner
import states

CHECKED = {"en": "Dec 2026", "hi": "दिसंबर 2026"}

WHO = {
    "you": {"en": "You", "hi": "आप"},
    "vendor": {"en": "Your vendor", "hi": "आपका वेंडर"},
    "discom": {"en": "Electricity company", "hi": "बिजली कंपनी"},
    "govt": {"en": "Government", "hi": "सरकार"},
}

PORTAL = "https://pmsuryaghar.gov.in"
DELHI_PORTAL = "https://solar.delhi.gov.in"

SOURCES = [
    {"title": "MNRE / PIB: PM Surya Ghar, how to apply (Aug 2024)",
     "url": "https://static.pib.gov.in/WriteReadData/specificdocs/documents/2024/aug/doc2024812373601.pdf"},
    {"title": "CAG: PM Surya Ghar consumer manual",
     "url": "https://www.cag.org.in/sites/default/files/database/2.%20PM%20Surya%20Ghar%20Scheme-%20A%20consumer%20manual%20%281%29.pdf"},
]
STATE_SOURCES = {
    "delhi": [{"title": "Delhi EE&REM: installation process for consumers",
               "url": "https://eerem.delhi.gov.in/eerem/installation-process-consumers"},
              {"title": "Delhi Solar Portal: state subsidy", "url": "https://solar.delhi.gov.in/page/state-subsidy"}],
    "up": [{"title": "UPNEDA", "url": "https://upneda.org.in"}],
    "haryana": [{"title": "HAREDA", "url": "https://hareda.gov.in"}],
    "punjab": [{"title": "PSPCL", "url": "https://pspcl.in"}],
}


def _t(x, L):
    return x[L] if isinstance(x, dict) else x


# ----------------------------------------------------------------------------------------------- documents
DOCS = {
    "bill": {"title": {"en": "Your latest electricity bill", "hi": "बिजली का ताज़ा बिल"},
             "why": {"en": "It has your consumer (CA) number. The connection must be in your name.",
                     "hi": "इसमें आपका उपभोक्ता (CA) नंबर होता है। कनेक्शन आपके नाम पर होना चाहिए।"}},
    "contact": {"title": {"en": "Your own mobile number and email", "hi": "अपना मोबाइल नंबर और ईमेल"},
                "why": {"en": "OTPs and updates come here. Never give the vendor's: such applications are rejected.",
                        "hi": "OTP और जानकारी इन्हीं पर आती है। वेंडर का नंबर कभी न दें: ऐसे आवेदन रद्द हो जाते हैं।"}},
    "bank": {"title": {"en": "Bank account in your name, with a cancelled cheque or passbook page",
                       "hi": "आपके नाम का बैंक खाता, कैंसल चेक या पासबुक के पन्ने के साथ"},
             "why": {"en": "The subsidy is paid here. The name must match the electricity connection.",
                     "hi": "सब्सिडी इसी में आती है। नाम बिजली कनेक्शन वाले नाम से मिलना चाहिए।"}},
    "roof": {"title": {"en": "Proof the roof is yours, or the owner's written consent",
                       "hi": "छत आपकी होने का सबूत, या मालिक की लिखित सहमति"},
             "why": {"en": "Needed for builder floors and rented homes; some electricity companies ask for it.",
                     "hi": "बिल्डर फ़्लोर और किराए के घरों के लिए ज़रूरी; कुछ बिजली कंपनियाँ इसे माँगती हैं।"}},
    "aadhaar": {"title": {"en": "Aadhaar card (may be asked)", "hi": "आधार कार्ड (माँगा जा सकता है)"},
                "why": {"en": "Some electricity companies and banks ask for it.",
                        "hi": "कुछ बिजली कंपनियाँ और बैंक इसे माँगते हैं।"}},
    "quote": {"title": {"en": "The vendor's written quote, with panel and inverter details",
                        "hi": "वेंडर का लिखित कोटेशन, पैनल और इन्वर्टर की जानकारी के साथ"},
              "why": {"en": "Shows the panels are made in India (DCR) and the exact capacity.",
                      "hi": "इससे पता चलता है कि पैनल भारत में बने (DCR) हैं और क्षमता कितनी है।"}},
    "photos": {"title": {"en": "Geo-tagged photos of the installed system", "hi": "लगे हुए सिस्टम की जियो-टैग फ़ोटो"},
               "why": {"en": "Uploaded on the portal after installation; the vendor usually takes them.",
                       "hi": "इंस्टॉलेशन के बाद पोर्टल पर अपलोड होती हैं; आम तौर पर वेंडर लेता है।"}},
    "cert": {"title": {"en": "Commissioning certificate", "hi": "कमीशनिंग सर्टिफ़िकेट"},
             "why": {"en": "Appears in your portal account after the net meter. Download and keep it.",
                     "hi": "नेट मीटर लगने के बाद पोर्टल खाते में आता है। डाउनलोड करके रखें।"}},
    "ppp": {"title": {"en": "Parivar Pehchan Patra (family ID)", "hi": "परिवार पहचान पत्र (PPP)"},
            "why": {"en": "Haryana's state help depends on the income recorded in it.",
                    "hi": "हरियाणा की मदद इसमें दर्ज आय पर निर्भर है।"}},
}


# ----------------------------------------------------------------------------------------------- steps
def _central_steps(st) -> list[dict]:
    feas_delhi = st.key == "delhi"
    return [
        {"id": "check", "who": "you", "time": {"en": "10 minutes", "hi": "10 मिनट"},
         "title": {"en": "Check you can apply", "hi": "देखें कि आप आवेदन कर सकते हैं"},
         "text": {"en": "You need your own roof (or the owner's consent), an electricity connection in your name, no solar "
                        "subsidy taken before for it, and about 10 m² of shade-free roof per kW.",
                  "hi": "आपको अपनी छत (या मालिक की सहमति), अपने नाम का बिजली कनेक्शन, उस पर पहले कोई सोलर सब्सिडी न ली हो, "
                        "और हर kW के लिए लगभग 10 m² बिना छाया की छत चाहिए।"},
         "docs": ["bill", "roof"]},
        {"id": "register", "who": "you", "time": {"en": "15 minutes", "hi": "15 मिनट"}, "link": PORTAL,
         "title": {"en": "Register on the national portal", "hi": "राष्ट्रीय पोर्टल पर पंजीकरण करें"},
         "text": {"en": "On pmsuryaghar.gov.in choose Consumer Login, enter your own mobile number and the OTP, then your "
                        "state, electricity company and the consumer number from your bill. Use your own email too.",
                  "hi": "pmsuryaghar.gov.in पर Consumer Login चुनें, अपना मोबाइल नंबर और OTP डालें, फिर अपना राज्य, बिजली "
                        "कंपनी और बिल पर लिखा उपभोक्ता नंबर। ईमेल भी अपना ही दें।"},
         "docs": ["bill", "contact"]},
        {"id": "apply", "who": "you", "time": {"en": "15 minutes", "hi": "15 मिनट"}, "link": PORTAL,
         "title": {"en": "Apply for rooftop solar", "hi": "रूफ़टॉप सोलर के लिए आवेदन करें"},
         "text": {"en": "Choose Apply for Solar Rooftop, pin your house on the map, and enter the roof area, monthly units "
                        "and the size you want (your SuryaWatch plan has all three). Note the application number.",
                  "hi": "Apply for Solar Rooftop चुनें, नक्शे पर अपना घर चुनें, और छत का क्षेत्रफल, महीने की यूनिट और "
                        "सिस्टम का साइज़ भरें (ये तीनों आपके SuryaWatch प्लान में हैं)। आवेदन नंबर लिख लें।"},
         "docs": ["bill"]},
        {"id": "feasibility", "who": "discom",
         "title": {"en": "The electricity company checks it", "hi": "बिजली कंपनी जाँच करती है"},
         "text": {"en": ("It checks your connection and the local supply, and emails a feasibility approval letter. "
                         if feas_delhi else "It checks your connection and the local supply. ") +
                        "Wait for its approval before anything is installed.",
                  "hi": ("यह आपका कनेक्शन और इलाके की सप्लाई जाँचती है, और ईमेल पर मंज़ूरी का पत्र भेजती है। "
                         if feas_delhi else "यह आपका कनेक्शन और इलाके की सप्लाई जाँचती है। ") +
                        "इसकी मंज़ूरी से पहले कुछ भी न लगवाएँ।"},
         "docs": []},
        {"id": "vendor", "who": "you", "time": {"en": "a few days", "hi": "कुछ दिन"}, "link": PORTAL,
         "title": {"en": "Choose a registered vendor and agree a price", "hi": "पंजीकृत वेंडर चुनें और कीमत तय करें"},
         "text": {"en": "Pick a vendor registered on the portal for your electricity company; ratings are on the portal. Get "
                        "two written quotes with the panel and inverter make, made-in-India (DCR) panels, warranty and price "
                        "per kW, and a promise that the vendor does the portal paperwork.",
                  "hi": "पोर्टल पर अपनी बिजली कंपनी के लिए पंजीकृत वेंडर चुनें; रेटिंग पोर्टल पर हैं। दो लिखित कोटेशन लें, "
                        "जिनमें पैनल और इन्वर्टर का ब्रांड, भारत में बने (DCR) पैनल, वारंटी और प्रति kW कीमत हो, और यह भी कि "
                        "पोर्टल का काम वेंडर करेगा।"},
         "docs": ["quote"]},
        {"id": "install", "who": "vendor",
         "title": {"en": "Installation and plant details", "hi": "इंस्टॉलेशन और प्लांट की जानकारी"},
         "text": {"en": "The vendor installs the system, uploads the plant details and geo-tagged photos, and applies for "
                        "the net meter. Check that the panel capacity and serial numbers match your quote.",
                  "hi": "वेंडर सिस्टम लगाता है, प्लांट की जानकारी और जियो-टैग फ़ोटो अपलोड करता है, और नेट मीटर के लिए आवेदन "
                        "करता है। देख लें कि पैनल की क्षमता और सीरियल नंबर कोटेशन से मिलते हैं।"},
         "docs": ["photos", "quote"]},
        {"id": "netmeter", "who": "discom",
         "title": {"en": "Inspection and net meter", "hi": "जाँच और नेट मीटर"},
         "text": {"en": "The electricity company inspects the system, signs the net-metering agreement with you and fits the "
                        "net meter. A commissioning certificate then appears in your portal account.",
                  "hi": "बिजली कंपनी सिस्टम की जाँच करती है, आपके साथ नेट मीटरिंग समझौता करती है और नेट मीटर लगाती है। "
                        "इसके बाद आपके पोर्टल खाते में कमीशनिंग सर्टिफ़िकेट आ जाता है।"},
         "docs": ["cert"]},
        {"id": "bank", "who": "you", "time": {"en": "15 minutes", "hi": "15 मिनट"}, "link": PORTAL,
         "title": {"en": "Add bank details and redeem the subsidy", "hi": "बैंक की जानकारी दें और सब्सिडी रिडीम करें"},
         "text": {"en": "Enter your bank account and upload a cancelled cheque or passbook page, then choose Redeem Subsidy. "
                        "The central subsidy comes to your account, the scheme says within 30 days of correct bank details. "
                        "With a solar loan, it goes to the loan account first.",
                  "hi": "अपना बैंक खाता भरें और कैंसल चेक या पासबुक का पन्ना अपलोड करें, फिर Redeem Subsidy चुनें। योजना के "
                        "अनुसार सही बैंक जानकारी के 30 दिन के अंदर केंद्र की सब्सिडी खाते में आती है। सोलर लोन हो तो पहले लोन "
                        "खाते में जाती है।"},
         "docs": ["bank", "cert"]},
    ]


def _state_step(st, income) -> dict | None:
    if st.key == "delhi":
        return {"id": "state", "who": "you", "time": {"en": "15 minutes", "hi": "15 मिनट"}, "link": DELHI_PORTAL,
                "title": {"en": "Claim Delhi's top-up", "hi": "दिल्ली की अतिरिक्त सब्सिडी लें"},
                "text": {"en": "Register on solar.delhi.gov.in and give your electricity company your bank details and a "
                               "cancelled cheque. Delhi's top-up (₹26,000 per kW up to 3 kW, at most ₹78,000) is adjusted "
                               "in your first bill after the net meter; anything left over is paid into your bank account. "
                               "Official pages describe the channel differently, so confirm it with your electricity company.",
                         "hi": "solar.delhi.gov.in पर पंजीकरण करें और बिजली कंपनी को अपने बैंक की जानकारी और कैंसल चेक दें। "
                               "दिल्ली की अतिरिक्त सब्सिडी (3 kW तक ₹26,000 प्रति kW, ज़्यादा से ज़्यादा ₹78,000) नेट मीटर के "
                               "बाद पहले बिल में जुड़ती है; बची रकम बैंक खाते में आती है। सरकारी पन्ने यह तरीका अलग-अलग बताते "
                               "हैं, इसलिए बिजली कंपनी से पक्का कर लें।"},
                "docs": ["bank", "cert"]}
    if st.key == "up":
        return {"id": "state", "who": "govt", "link": "https://upneda.org.in",
                "title": {"en": "UP's top-up from UPNEDA", "hi": "UPNEDA से उत्तर प्रदेश की अतिरिक्त सब्सिडी"},
                "text": {"en": "UPNEDA pays UP's ₹15,000 per kW (up to ₹30,000) into your bank account after the system is "
                               "commissioned. Keep the commissioning certificate and bank details ready, and follow up with "
                               "UPNEDA if it hasn't come.",
                         "hi": "सिस्टम कमीशन होने के बाद UPNEDA उत्तर प्रदेश की ₹15,000 प्रति kW (₹30,000 तक) सब्सिडी आपके बैंक "
                               "खाते में देता है। कमीशनिंग सर्टिफ़िकेट और बैंक की जानकारी तैयार रखें, और न आए तो UPNEDA से "
                               "पूछें।"},
                "docs": ["cert", "bank"]}
    if st.key == "haryana":
        if income == "above_3":
            return {"id": "state", "who": "you", "skip": True,
                    "title": {"en": "Haryana's state help", "hi": "हरियाणा की मदद"},
                    "text": {"en": "Haryana's help is only for families with income up to ₹3 lakh a year, so there is nothing "
                                   "more to claim for you.",
                             "hi": "हरियाणा की मदद सिर्फ़ ₹3 लाख तक सालाना आय वाले परिवारों के लिए है, इसलिए आपके लिए और कुछ "
                                   "लेने को नहीं है।"},
                    "docs": []}
        return {"id": "state", "who": "you", "link": "https://hareda.gov.in",
                "title": {"en": "Claim Haryana's income-based help", "hi": "हरियाणा की आय-आधारित मदद लें"},
                "text": {"en": "For families with income up to ₹3 lakh in their Parivar Pehchan Patra. Link your electricity "
                               "account to your family ID, then apply for the state help through your electricity company "
                               "(DHBVN or UHBVN) or HAREDA. Sources differ on the portal, so ask your electricity company "
                               "first. Reported conditions for the ₹50,000 help include no unpaid bills.",
                         "hi": "परिवार पहचान पत्र में ₹3 लाख तक आय वाले परिवारों के लिए। अपने बिजली खाते को फ़ैमिली ID से "
                               "जोड़ें, फिर अपनी बिजली कंपनी (DHBVN या UHBVN) या HAREDA के ज़रिए राज्य की मदद के लिए आवेदन "
                               "करें। पोर्टल के बारे में स्रोत अलग-अलग बताते हैं, इसलिए पहले बिजली कंपनी से पूछें। ₹50,000 की "
                               "मदद की शर्तों में कोई बकाया बिल न होना भी बताया गया है।"},
                "docs": ["ppp", "bill", "bank"]}
    if st.key == "punjab":
        return None
    return {"id": "state", "who": "you",
            "title": {"en": "Ask about a state top-up", "hi": "राज्य की अतिरिक्त सब्सिडी के बारे में पूछें"},
            "text": {"en": "Ask your state's renewable energy agency or electricity company whether your state adds a top-up "
                           "to PM Surya Ghar, and how to claim it.",
                     "hi": "अपने राज्य की अक्षय ऊर्जा एजेंसी या बिजली कंपनी से पूछें कि क्या राज्य PM सूर्य घर के ऊपर कुछ देता "
                           "है, और उसे कैसे लें।"},
            "docs": []}


WATCH_STEP = {"id": "watch", "who": "you", "time": {"en": "1 minute a day", "hi": "रोज़ 1 मिनट"},
              "title": {"en": "Start watching it in SuryaWatch", "hi": "SuryaWatch में निगरानी शुरू करें"},
              "text": {"en": "Add your system in the Watch tab and photograph the inverter display each evening, so you know "
                             "every day that it really delivers.",
                       "hi": "Watch टैब में अपना सिस्टम जोड़ें और हर शाम इन्वर्टर डिस्प्ले की फ़ोटो लें, ताकि रोज़ पता रहे कि "
                             "सिस्टम सच में पूरी बिजली बना रहा है।"},
              "docs": [], "tab": "watch"}


# ----------------------------------------------------------------------------------------------- routes
def _routes(st, units) -> list[dict]:
    out = []
    if st.key == "delhi":
        fits = units is None or units <= states.Delhi.FREE_ROUTE_UNITS
        out.append({"id": "free", "fits": fits, "link": DELHI_PORTAL,
                    "title": {"en": "Free rooftop solar (Delhi, up to 400 units a month)",
                              "hi": "मुफ़्त रूफ़टॉप सोलर (दिल्ली, महीने में 400 यूनिट तक)"},
                    "text": {"en": "A 2 or 3 kW system with nothing to pay upfront, from a vendor the government selects. On "
                                   "solar.delhi.gov.in give your consent with your CA number, electricity company and mobile OTP, "
                                   "and save the reference number. Vendor selection was still pending in November 2026. It is "
                                   "for homes that haven't taken a solar subsidy before.",
                             "hi": "2 या 3 kW का सिस्टम, पहले कुछ नहीं देना, सरकार द्वारा चुना गया वेंडर। solar.delhi.gov.in पर "
                                   "अपने CA नंबर, बिजली कंपनी और मोबाइल OTP से सहमति दें, और रेफ़रेंस नंबर संभालकर रखें। नवंबर "
                                   "2026 तक वेंडर चुने जाने बाकी थे। यह उन घरों के लिए है जिन्होंने पहले सोलर सब्सिडी नहीं ली।"}
                    if fits else
                    {"en": "Only for homes using up to 400 units a month, so it doesn't fit your use. The subsidy route below "
                           "is the one for you.",
                     "hi": "यह सिर्फ़ महीने में 400 यूनिट तक वाले घरों के लिए है, इसलिए आपकी खपत पर लागू नहीं। आपके लिए नीचे "
                           "वाला सब्सिडी का रास्ता है।"}})
    out.append({"id": "own", "fits": True, "link": PORTAL,
                "title": {"en": "Buy your own system with the subsidy", "hi": "सब्सिडी के साथ अपना सिस्टम ख़रीदें"},
                "text": {"en": "You choose the vendor and own the system from day one. The steps below are for this route.",
                         "hi": "वेंडर आप चुनते हैं और सिस्टम पहले दिन से आपका। नीचे के कदम इसी रास्ते के लिए हैं।"}})
    out.append({"id": "loan", "fits": True, "link": PORTAL,
                "title": {"en": "Pay in instalments with a solar loan", "hi": "सोलर लोन से किस्तों में भुगतान"},
                "text": {"en": "Banks offer collateral-free, low-interest loans for systems up to 3 kW, chosen on the portal "
                               "(through Jan Samarth). About 7% was announced in 2024; ask the bank for today's rate.",
                         "hi": "3 kW तक के सिस्टम के लिए बैंक बिना गारंटी, कम ब्याज के लोन देते हैं, जो पोर्टल पर (जन समर्थ "
                               "के ज़रिए) चुने जाते हैं। 2024 में लगभग 7% बताया गया था; आज की दर बैंक से पूछें।"}})
    society = 18000 + st.society_rate()
    out.append({"id": "society", "fits": True, "tab": "pool",
                "title": {"en": "Housing societies and shared roofs", "hi": "हाउसिंग सोसाइटी और साझा छत"},
                "text": {"en": f"A society's RWA applies on the same portal (category RWA) for its common areas: "
                               f"₹{society:,.0f} per kW" + (f" (₹18,000 central + ₹{st.society_rate():,.0f} from {st.name['en']})"
                                                           if st.society_rate() else " from PM Surya Ghar") +
                               ", up to 500 kW. For neighbours sharing one roof, use the Pool tab.",
                         "hi": f"सोसाइटी की RWA अपनी साझा जगहों के लिए इसी पोर्टल पर (RWA श्रेणी में) आवेदन करती है: "
                               f"₹{society:,.0f} प्रति kW" + (f" (केंद्र के ₹18,000 + {st.name['hi']} के ₹{st.society_rate():,.0f})"
                                                             if st.society_rate() else ", PM सूर्य घर से") +
                               ", 500 kW तक। एक छत साझा करने वाले पड़ोसियों के लिए पूल टैब देखें।"}})
    return out


PITFALLS = [
    {"en": "The vendor's mobile number or email used instead of yours: the application is rejected.",
     "hi": "आपकी जगह वेंडर का मोबाइल नंबर या ईमेल: आवेदन रद्द हो जाता है।"},
    {"en": "The names on the electricity connection and the bank account don't match: the application is rejected.",
     "hi": "बिजली कनेक्शन और बैंक खाते के नाम अलग: आवेदन रद्द हो जाता है।"},
    {"en": "Panels not made in India with Indian cells (non-DCR): no subsidy at all.",
     "hi": "पैनल भारत में बने और भारतीय सेल वाले (DCR) नहीं: कोई सब्सिडी नहीं।"},
    {"en": "Installing before the electricity company approves.",
     "hi": "बिजली कंपनी की मंज़ूरी से पहले सिस्टम लगवा लेना।"},
    {"en": "The subsidy counts panel capacity, not inverter size, and stops growing at 3 kW (₹78,000 central).",
     "hi": "सब्सिडी पैनल की क्षमता पर मिलती है, इन्वर्टर पर नहीं, और 3 kW के बाद नहीं बढ़ती (केंद्र के ₹78,000)।"},
    {"en": "Wrong bank details: payment is delayed. Check them before you redeem.",
     "hi": "बैंक की गलत जानकारी: भुगतान अटक जाता है। रिडीम करने से पहले जाँच लें।"},
]

HELP = {"en": "Stuck? Raise a grievance on pmsuryaghar.gov.in (you get a tracking ID; the scheme aims to answer within 30 "
              "days), or call your electricity company's customer care (the number is on your bill).",
        "hi": "अटक गए? pmsuryaghar.gov.in पर शिकायत दर्ज करें (ट्रैकिंग ID मिलती है; योजना 30 दिन में जवाब का लक्ष्य रखती "
              "है), या बिजली कंपनी के कस्टमर केयर को फ़ोन करें (नंबर आपके बिल पर है)।"}


# ----------------------------------------------------------------------------------------------- the guide
def guide(state=None, lang="en", kw: float | None = None, income=None, units: float | None = None,
          cost_per_kw: float | None = None) -> dict:
    st = states.get(state)
    L = "hi" if str(lang or "").startswith("hi") else "en"
    income = states.income_band(income)
    steps = _central_steps(st)
    extra = _state_step(st, income)
    if extra:
        steps.append(extra)
    steps.append(WATCH_STEP)

    doc_ids = ["bill", "contact", "bank", "roof", "aadhaar", "quote", "photos", "cert"]
    if st.key == "haryana" and income != "above_3":
        doc_ids.insert(3, "ppp")

    money = None
    if kw:
        gross = kw * (cost_per_kw or planner.DEFAULT_COST_PER_KW)
        central = planner.central_subsidy(kw)
        state_amt = min(st.subsidy(kw, income), max(gross - central, 0.0))
        money = {"kw": kw, "central": round(central), "state": round(state_amt), "total": round(central + state_amt),
                 "state_name": st.name[L]}

    state_note = None
    if st.key == "punjab":
        state_note = {"en": "Punjab has no state top-up for homes, so the central subsidy is all there is to claim.",
                      "hi": "पंजाब में घरों के लिए राज्य की कोई अतिरिक्त सब्सिडी नहीं है, इसलिए सिर्फ़ केंद्र की सब्सिडी लेनी है।"}[L]
    elif not st.known:
        state_note = {"en": "SuryaWatch doesn't have your state's rules yet: these are the national steps.",
                      "hi": "SuryaWatch में अभी आपके राज्य के नियम नहीं हैं: ये राष्ट्रीय कदम हैं।"}[L]

    return {
        "state": st.key, "state_name": st.name[L], "known": st.known, "checked": CHECKED[L], "lang": L,
        "money": money, "state_note": state_note,
        "routes": [{"id": r["id"], "fits": r["fits"], "title": _t(r["title"], L), "text": _t(r["text"], L),
                    "link": r.get("link"), "tab": r.get("tab")} for r in _routes(st, units)],
        "steps": [{"id": s["id"], "who": s["who"], "who_label": WHO[s["who"]][L], "title": _t(s["title"], L),
                   "text": _t(s["text"], L), "time": _t(s["time"], L) if s.get("time") else None,
                   "docs": [_t(DOCS[d]["title"], L) for d in s["docs"]], "link": s.get("link"),
                   "tab": s.get("tab"), "skip": bool(s.get("skip"))} for s in steps],
        "documents": [{"id": d, "title": _t(DOCS[d]["title"], L), "why": _t(DOCS[d]["why"], L)} for d in doc_ids],
        "pitfalls": [p[L] for p in PITFALLS],
        "help": HELP[L],
        "sources": SOURCES + STATE_SOURCES.get(st.key, []),
    }


def next_step(state=None, done=(), lang="en") -> dict | None:
    """The first step not yet done (for Surya): {'step': {...}, 'number': n, 'of': total} or None when finished."""
    g = guide(state, lang)
    todo = [s for s in g["steps"] if not s["skip"]]
    for i, s in enumerate(todo):
        if s["id"] not in set(done or ()):
            return {"step": s, "number": i + 1, "of": len(todo)}
    return None
