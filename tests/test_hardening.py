"""Offline tests for bad requests, photo checks and the weather cache."""
import base64
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import api      # noqa: E402
import store    # noqa: E402
import weather  # noqa: E402

HOME = {"lat": 28.61, "lon": 77.21, "roof_area_m2": 80, "monthly_units": 400, "state": "delhi"}
JPEG = b"\xff\xd8\xff" + b"0" * 2000


def call(path, body):
    raw = body if isinstance(body, str) else json.dumps(body)
    r = api.handler({"requestContext": {"http": {"method": "POST"}}, "rawPath": path, "body": raw}, None)
    return r["statusCode"], json.loads(r["body"])


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (mock.patch.object(store, "_LOCAL_DIR", self.tmp.name), mock.patch("builtins.print"),
                  mock.patch.object(api.planner, "monthly_ghi", lambda *_: (weather.DELHI_FALLBACK_GHI, "test")),
                  mock.patch.dict(os.environ, {"SURYAWATCH_MOCK_AI": "1"})):
            p.start()
            self.addCleanup(p.stop)

    def test_numbers_that_are_not_numbers_are_refused(self):
        for bad in ("NaN", "Infinity", "-Infinity", "1e999", '"nan"', '"inf"'):
            for key in ("lat", "monthly_units"):
                body = json.dumps({**HOME, key: 0}).replace(f'"{key}": 0', f'"{key}": {bad}')
                self.assertEqual(call("/plan", body)[0], 400, f"{key}={bad}")

    def test_plan_without_storage_has_no_id(self):
        self.assertTrue(call("/plan", HOME)[1]["plan_id"])
        with mock.patch.object(store, "put", side_effect=RuntimeError("down")):
            code, body = call("/plan", HOME)
        self.assertEqual((code, body["plan_id"]), (200, None))
        self.assertGreater(body["system_kw"], 0)

    def test_server_errors_do_not_show_internals(self):
        with mock.patch.object(api.planner, "plan", side_effect=RuntimeError("table arn:secret")), \
                mock.patch.object(api.traceback, "print_exc"):
            code, body = call("/plan", HOME)
        self.assertEqual(code, 500)
        self.assertEqual(list(body), ["error"])

    def test_only_real_photos_are_read_or_stored(self):
        sid = call("/systems", {"lat": 28.6, "lon": 77.2, "kwp": 3})[1]["system_id"]
        photo = lambda b: {"image_base64": base64.b64encode(b).decode()}
        with mock.patch.object(store, "save_photo", return_value="k") as save:
            for path in ("/bill", f"/systems/{sid}/photo"):
                self.assertEqual(call(path, photo(b"%PDF-1.7" + b"0" * 2000))[0], 400)
                self.assertEqual(call(path, {"image_base64": "A" * 6_000_000})[0], 400)
            save.assert_not_called()
            for good in (JPEG, b"\x89PNG\r\n\x1a\n" + b"0" * 2000, b"RIFF0000WEBP" + b"0" * 2000):
                self.assertEqual(call(f"/systems/{sid}/photo", photo(good))[0], 200)
            self.assertEqual(save.call_count, 3)


class WeatherCacheTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.fetched = []

        def urlopen(req, timeout=None):
            self.fetched.append(req.full_url)
            return io.BytesIO(json.dumps({"n": len(self.fetched)}).encode())

        for p in (mock.patch.object(weather, "_CACHE", {}), mock.patch.object(weather.time, "monotonic", lambda: self.now),
                  mock.patch.object(weather.urllib.request, "urlopen", urlopen)):
            p.start()
            self.addCleanup(p.stop)

    def test_answers_expire(self):
        self.assertEqual(weather._get_json("http://a")["n"], 1)
        self.assertEqual(weather._get_json("http://a")["n"], 1)
        self.now += weather.CACHE_SECONDS + 1
        self.assertEqual(weather._get_json("http://a")["n"], 2)

    def test_cache_stays_small_and_drops_the_oldest(self):
        for i in range(weather.CACHE_MAX + 5):
            weather._get_json(f"http://a/{i}")
        self.assertEqual(len(weather._CACHE), weather.CACHE_MAX)
        self.assertNotIn("http://a/0", weather._CACHE)

    def test_short_rain_list(self):
        answer = {"daily": {"time": ["d1", "d2"], "precipitation_sum": [3.0]}}
        with mock.patch.object(weather, "_get_json", return_value=answer):
            self.assertEqual([d["rain_mm"] for d in weather.rain_forecast(28, 77)], [3.0, None])


if __name__ == "__main__":
    unittest.main()
