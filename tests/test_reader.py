"""Offline tests for the Bedrock model fallback in reader.py (boto3 is faked, nothing is called on AWS)."""
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import reader   # noqa: E402

GOOD = '{"power_kw": 1.2, "e_today_kwh": 5.4, "confidence": "high"}'
BROKEN = '{"power_kw": 1.2, oops}'
IMAGE = b"x" * 2000


class ClientError(Exception):
    pass


def reply(text):
    return {"output": {"message": {"content": [{"text": text}]}}}


class FallbackTests(unittest.TestCase):
    def ask(self, replies, read=reader.read_display):
        """Read a photo while Bedrock gives `replies` in turn; returns the result and the models tried."""
        self.tried = []
        queue = iter(replies)

        def converse(modelId, **_kwargs):
            self.tried.append(modelId)
            r = next(queue)
            if isinstance(r, Exception):
                raise r
            return r

        boto3 = types.ModuleType("boto3")
        boto3.client = lambda *_a, **_k: types.SimpleNamespace(converse=converse)
        botocore = types.ModuleType("botocore")
        exceptions = types.ModuleType("botocore.exceptions")
        exceptions.ClientError = ClientError
        exceptions.BotoCoreError = type("BotoCoreError", (Exception,), {})
        exceptions.NoCredentialsError = type("NoCredentialsError", (exceptions.BotoCoreError,), {})
        config = types.ModuleType("botocore.config")
        config.Config = lambda **_k: None
        modules = {"boto3": boto3, "botocore": botocore, "botocore.exceptions": exceptions, "botocore.config": config}
        with mock.patch.dict(sys.modules, modules), mock.patch.dict(os.environ), mock.patch("builtins.print"):
            os.environ.pop("SURYAWATCH_MOCK_AI", None)
            os.environ.pop("MODEL_ID", None)
            return read(IMAGE, "jpeg")

    def test_first_good_reply_is_used(self):
        r = self.ask([reply(GOOD)])
        self.assertEqual((r["power_kw"], r["model"]), (1.2, reader.DEFAULT_MODELS[0]))
        self.assertEqual(self.tried, reader.DEFAULT_MODELS[:1])

    def test_unreadable_reply_tries_the_next_model(self):
        for bad in (reply(BROKEN), reply("I cannot read this image."), {"output": {}}):
            with self.subTest(bad=bad):
                r = self.ask([bad, reply(GOOD)])
                self.assertEqual((r["power_kw"], r["model"]), (1.2, reader.DEFAULT_MODELS[1]))

    def test_bill_reading_falls_back_too(self):
        r = self.ask([reply('{"units": 300,'), reply('{"units": 300, "history": 5}'), reply('{"units": 300}')],
                     read=reader.read_bill)
        self.assertEqual((r["units"], r["model"]), (300, reader.DEFAULT_MODELS[2]))

    def test_aws_error_still_falls_back(self):
        r = self.ask([ClientError("busy"), reply(GOOD)])
        self.assertEqual(r["model"], reader.DEFAULT_MODELS[1])

    def test_all_unreadable_asks_the_owner_to_type(self):
        with self.assertRaises(reader.ReaderUnavailable) as caught:
            self.ask([reply(BROKEN)] * len(reader.DEFAULT_MODELS))
        self.assertEqual(self.tried, reader.DEFAULT_MODELS)
        self.assertIn("Type the numbers in", str(caught.exception))
        self.assertNotIn("JSONDecodeError", str(caught.exception))

    def test_negative_or_impossible_numbers_are_left_blank(self):
        r = reader.parse_reply('{"power_kw": -3, "e_today_kwh": "-2.5 kWh", "e_total_kwh": NaN}')
        self.assertEqual((r["power_kw"], r["e_today_kwh"], r["e_total_kwh"]), (None, None, None))
        b = reader.parse_bill('{"units": -40, "export_units": -5, "amount_rs": -310}')
        self.assertEqual((b["units"], b["monthly_units"], b["export_units"]), (None, None, None))
        self.assertEqual(b["amount_rs"], -310)      # a solar home's bill can be in credit


if __name__ == "__main__":
    unittest.main()
