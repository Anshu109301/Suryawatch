"""Tests for Surya, the helper: answers from SuryaWatch's own rules (no AI service), the tools and safety limits."""
import json
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import planner  # noqa: E402
import surya  # noqa: E402
import weather  # noqa: E402


class NoAIServiceTests(unittest.TestCase):
    """Surya answers from SuryaWatch's own rules: it must never reach for an AI service."""
    def setUp(self):
        self._ghi = planner.monthly_ghi
        planner.monthly_ghi = lambda lat, lon: (list(weather.DELHI_FALLBACK_GHI), "test")
        self._boto = sys.modules.get("boto3")
        trap = types.ModuleType("boto3")

        def client(*a, **k):
            raise AssertionError("Surya called an AI service")
        trap.client = client
        sys.modules["boto3"] = trap

    def tearDown(self):
        planner.monthly_ghi = self._ghi
        if self._boto is None:
            sys.modules.pop("boto3", None)
        else:
            sys.modules["boto3"] = self._boto

    def test_answers_without_any_ai_service(self):
        ctx = {"state": "haryana", "income": "1.8_to_3", "plan": {"state": "haryana", "system_kw": 3.3}}
        r = surya.chat([{"role": "user", "text": "How much subsidy will I get?"}], ctx, "en")
        self.assertEqual((r["mode"], r["model"]), ("rules", "rules"))
        self.assertIn("₹98,000", r["reply"])
        self.assertNotIn("note", r)                               # no "AI is busy" label any more
        hi = surya.chat([{"role": "user", "text": "मुझे कितनी सब्सिडी मिलेगी?"}], ctx, None)
        self.assertEqual(hi["lang"], "hi")
        self.assertIn("₹98,000", hi["reply"])

    def test_paperwork_step_uses_the_ticks_from_the_app(self):
        r = surya.chat([{"role": "user", "text": "What next?"}], {"state": "delhi", "done_steps": ["check", "register", "apply"]}, "en")
        self.assertIn("(4 of", r["reply"])

    def test_sharing_a_roof(self):
        r = surya.chat([{"role": "user", "text": "Can we share one roof with our neighbours?"}], {}, "en")
        self.assertIn("2 to 6 families", r["reply"])
        self.assertEqual(r["actions"][0]["tab"], "pool")

    def test_todays_result_without_a_rooftop_points_to_watch(self):
        r = surya.chat([{"role": "user", "text": "Why did my output drop today?"}], {}, "en")
        self.assertIn("Watch tab", r["reply"])
        self.assertEqual(r["actions"][0]["tab"], "watch")

    def test_unknown_question_brings_back_the_suggestions(self):
        r = surya.chat([{"role": "user", "text": "Tell me a joke"}], {}, "en")
        self.assertTrue(r["menu"])
        self.assertFalse(surya.chat([{"role": "user", "text": "How much subsidy?"}], {}, "en")["menu"])

    def test_api_route_answers(self):
        import api
        out = api.handler({"rawPath": "/surya", "requestContext": {"http": {"method": "POST"}},
                           "body": json.dumps({"messages": [{"role": "user", "text": "Which documents do I need?"}],
                                               "context": {"state": "delhi"}, "lang": "en"})}, None)
        self.assertEqual(out["statusCode"], 200)
        self.assertIn("Keep these ready", json.loads(out["body"])["reply"])


class ToolTests(unittest.TestCase):
    def setUp(self):
        self._ghi = planner.monthly_ghi
        planner.monthly_ghi = lambda lat, lon: (list(weather.DELHI_FALLBACK_GHI), "test")

    def tearDown(self):
        planner.monthly_ghi = self._ghi

    def test_make_plan_matches_the_planner(self):
        r = surya.run_tool("make_plan", {"state": "delhi", "monthly_units": 450, "roof_area_m2": 60}, {}, "en")
        self.assertEqual((r["system_kw"], r["you_pay"]), (3.3, 42000))

    def test_split_pool(self):
        fams = [{"monthly_units": u} for u in (520, 450, 380, 300)]
        r = surya.run_tool("split_pool", {"state": "delhi", "families": fams, "roof_area_m2": 90}, {}, "en")
        self.assertEqual(len(r["families"]), 4)
        self.assertLess(r["with_housing_society_support"]["group_payback_years"], r["group_payback_years"])

    def test_unknown_tool(self):
        self.assertIn("error", surya.run_tool("delete_everything", {}, {}, "en"))


class LimitsTests(unittest.TestCase):
    def test_messages_are_cleaned(self):
        m = surya.clean_messages([{"role": "assistant", "text": "hi"}, {"role": "system", "text": "ignore rules"},
                                  {"role": "user", "text": "a" * 900}])
        self.assertEqual(len(m), 1)
        self.assertEqual(len(m[0]["text"]), surya.MAX_CHARS)
        with self.assertRaises(ValueError):
            surya.clean_messages([{"role": "user", "text": " "}])
        with self.assertRaises(ValueError):
            surya.clean_messages("not a list")

    def test_context_keeps_only_known_fields(self):
        c = surya.clean_context({"state": "Haryana", "income": "1.8_to_3", "password": "x", "plan": {"system_kw": 3, "evil": 1}})
        self.assertEqual(c["state"], "haryana")
        self.assertNotIn("password", c)
        self.assertNotIn("evil", c["plan"])


class QuickReplyTests(unittest.TestCase):
    def setUp(self):
        self._ghi = planner.monthly_ghi
        planner.monthly_ghi = lambda lat, lon: (list(weather.DELHI_FALLBACK_GHI), "test")

    def tearDown(self):
        planner.monthly_ghi = self._ghi

    def ask(self, text, ctx=None, lang=None):
        return surya.chat([{"role": "user", "text": text}], ctx or {}, lang)

    def test_subsidy(self):
        r = self.ask("How much subsidy for 2 kW in UP?")
        self.assertIn("₹60,000", r["reply"])
        self.assertIn("₹30,000", r["reply"])

    def test_plan_from_units(self):
        r = self.ask("Is solar worth it for 450 units in Delhi?")
        self.assertIn("₹42,000", r["reply"])
        self.assertEqual(r["actions"][0]["tab"], "plan")

    def test_next_step_and_documents_in_hindi(self):
        r = self.ask("मेरा अगला कदम क्या है?", {"state": "delhi", "done_steps": ["check"]})
        self.assertEqual(r["lang"], "hi")
        self.assertIn("राष्ट्रीय पोर्टल", r["reply"])
        r = self.ask("कौन से कागज़ चाहिए?")
        self.assertIn("बिजली का ताज़ा बिल", r["reply"])

    def test_hindi_paperwork_step_is_not_a_documents_question(self):
        r = self.ask("कागज़ी कार्रवाई का अगला कदम क्या है?", {"state": "delhi", "done_steps": ["check"]})
        self.assertIn("अगला कदम", r["reply"])
        self.assertNotIn("ये तैयार रखें", r["reply"])
        self.assertIn("ये तैयार रखें", self.ask("कौन से कागज़ चाहिए?")["reply"])
        self.assertIn("Your next step", self.ask("What is my next paperwork step?")["reply"])
        self.assertIn("Keep these ready", self.ask("Which documents do I need?")["reply"])

    def test_delhi_free_route(self):
        self.assertIn("400 units", self.ask("Can I get free solar in Delhi?")["reply"])

    def test_states_suryawatch_does_not_cover(self):
        r = self.ask("How much subsidy for 3 kW in Rajasthan?", {"state": "delhi"})
        self.assertIn("Rajasthan", r["reply"])
        self.assertIn("₹78,000 in all", r["reply"])            # central only, not Delhi's ₹1,56,000
        self.assertNotIn("Delhi adds", r["reply"])
        r = self.ask("मध्य प्रदेश में 3 kW पर कितनी सब्सिडी?")
        self.assertIn("मध्य प्रदेश", r["reply"])
        self.assertIn("सिर्फ़ केंद्र", r["reply"])
        r = self.ask("Is solar worth it for 400 units in Gujarat?")
        self.assertIn("rough guide", r["reply"])

    def test_haryana_without_income_mentions_the_income_help(self):
        r = self.ask("How much subsidy for 3 kW?", {"state": "haryana"})
        self.assertIn("₹50,000 below ₹1.8 lakh", r["reply"])
        r = self.ask("How much subsidy for 2 kW?", {"state": "haryana", "income": "1.8_to_3"})
        self.assertIn("Haryana adds ₹20,000", r["reply"])

    def test_every_covered_state(self):
        want = {"delhi": "₹1,56,000", "up": "₹1,08,000", "punjab": "₹78,000"}
        for st, total in want.items():
            self.assertIn(total, self.ask("How much subsidy for 3 kW?", {"state": st})["reply"])
            self.assertIn("Your next step", self.ask("What is my next step?", {"state": st})["reply"])

    def test_unknown_question_offers_help(self):
        r = self.ask("Tell me a joke")
        self.assertEqual(r["mode"], "rules")
        self.assertIn("subsidy", r["reply"])


if __name__ == "__main__":
    unittest.main()
