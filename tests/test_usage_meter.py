import asyncio
from contextlib import closing
import tempfile
import datetime as dt
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from app.store import Store
from app.usage import report, save_rate, save_budget, monthly, reconcile
from app.usage_meter import MeteredClient, Call, responses


class MeterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(self.temp.name)
        self.cfg = {"ai": {"provider": "bedrock"}}
        save_rate(self.store, {"model":"fixture","input":2,"output":10,"cache_read":1,"cache_write":3})

    def tearDown(self):
        self.store.db.close()
        self.temp.cleanup()

    def test_connection_test_cache_tokens_and_incomplete_cost_are_separate(self):
        class Client:
            def __init__(self): self.messages = self
            async def create(self, **args):
                return SimpleNamespace(model="fixture", usage=SimpleNamespace(
                    input_tokens=100,output_tokens=10,cache_read_input_tokens=50,cache_creation_input_tokens=20))
        asyncio.run(MeteredClient(Client(),self.store,self.cfg,"Connection test").create(model="fixture"))
        with Call(self.store,self.cfg,"fixture","Chat"):
            pass
        data=report(self.store)
        self.assertEqual(data["totals"]["requests"],1)
        self.assertAlmostEqual(data["totals"]["estimated_usd"],.00041)
        self.assertEqual(data["calls"][0]["status"],"incomplete")
        self.assertEqual(data["calls"][1]["origin"],"Connection test")
        self.assertNotIn("prompt", str(self.store.rows("SELECT * FROM usage_calls")))

    def test_budget_blocks_new_request_and_invoice_replaces_model_month(self):
        with Call(self.store,self.cfg,"fixture","Chat") as call:
            call.complete({"model":"fixture","usage":{"input_tokens":1000000,"output_tokens":0}})
        save_budget(self.store,{"monthly_usd":1,"mode":"stop"})
        with self.assertRaisesRegex(ValueError,"budget reached"):
            with Call(self.store,self.cfg,"fixture","Chat"): pass
        self.assertEqual(len(self.store.rows("SELECT * FROM usage_calls")),1)
        save_budget(self.store,{"monthly_usd":1,"mode":"warn"})
        with Call(self.store,self.cfg,"fixture","Chat"): pass
        current=monthly(self.store)["month"]
        reconcile(self.store,{"month":current,"model":"fixture","amount":3})
        reconcile(self.store,{"month":current,"model":"fixture","amount":4})
        data=monthly(self.store)
        self.assertEqual(len(data["invoices"]),1)
        self.assertEqual(data["invoices"][0]["estimated_usd"],2)
        self.assertIsNone(data["invoices"][0]["difference_usd"])
        self.assertEqual(data["missing_usage_calls"], 1)
        for body in ({"monthly_usd":float("nan"),"mode":"stop"},{"monthly_usd":1,"mode":"other"}):
            with self.assertRaises(ValueError): save_budget(self.store,body)
        with self.assertRaises(ValueError): reconcile(self.store,{"month":"2026-13","model":"x","amount":1})

    def test_dashboard_and_stop_budget_use_one_snapshot_during_completion(self):
        other = Store(self.temp.name)
        save_budget(self.store, {"monthly_usd": 1, "mode": "stop"})
        with closing(other.db), Call(other, self.cfg, "fixture", "Chat") as call:
            read = self.store.rows

            def complete_after_events_are_read(sql, args=()):
                rows = read(sql, args)
                if "FROM usage_events" in sql and not call.reported:
                    call.complete({"usage": {"input_tokens": 1_000_000, "output_tokens": 0}})
                return rows

            with patch.object(self.store, "rows", side_effect=complete_after_events_are_read):
                during = report(self.store)
            self.assertTrue(call.reported)
            self.assertEqual(during["totals"]["missing_usage_calls"], 1)
            self.assertIsNone(during["totals"]["estimated_usd"])
            self.assertEqual(during["monthly"]["budget_status"], "coverage_unknown")
            self.assertIsNone(during["monthly"]["estimated_usd"])
            self.assertEqual(monthly(self.store)["estimated_usd"], 2)
            with self.assertRaisesRegex(ValueError, "budget reached"):
                with Call(self.store, self.cfg, "fixture", "Chat"):
                    self.fail("A new call must be blocked after known spend exceeds the budget")

    def test_failed_reservation_update_rolls_back_ledger_and_can_retry(self):
        with Call(self.store, self.cfg, "fixture", "Chat") as call:
            self.store.execute("CREATE TEMP TRIGGER fail_completion BEFORE UPDATE ON usage_calls "
                               "BEGIN SELECT RAISE(ABORT, 'fixture write failure'); END")
            response = {"usage": {"input_tokens": 1_000_000, "output_tokens": 0}}
            from app.database import driver
            with self.assertRaisesRegex(driver.IntegrityError, "fixture write failure"):
                call.complete(response)
            self.assertFalse(call.reported)
            self.assertEqual(self.store.rows("SELECT id FROM usage_events"), [])
            self.assertEqual(self.store.rows("SELECT status FROM usage_calls")[0]["status"], "incomplete")
            self.store.execute("DROP TRIGGER fail_completion")
            call.complete(response)
            call.complete(response)
            self.assertEqual(monthly(self.store)["estimated_usd"], 2)
            self.assertEqual(self.store.rows("SELECT status FROM usage_calls")[0]["status"], "reported")

    def test_chatgpt_missing_usage_and_failure_are_visible(self):
        async def source(*args, **kwargs):
            yield {"type":"response.completed","response":{"model":"fixture","usage":{
                "input_tokens":100,"output_tokens":10,"input_tokens_details":{"cached_tokens":40}}}}
        async def run():
            return [e async for e in responses(self.store,{"ai":{"provider":"chatgpt"}},"Chat",source,None,{"model":"fixture"})]
        asyncio.run(run())
        with self.assertRaises(RuntimeError):
            with Call(self.store,self.cfg,"fixture","Chat"): raise RuntimeError("synthetic failure")
        data=report(self.store)
        self.assertEqual(data["totals"]["cache_read_input_tokens"],40)
        self.assertEqual(data["totals"]["input_tokens"],60)
        self.assertEqual(data["totals"]["unpriced_requests"],1)
        self.assertTrue(any(r["status"]=="failed / usage unavailable" for r in data["calls"]))

    def test_past_invoice_is_visible_without_changing_current_month_budget(self):
        self.store.execute("INSERT INTO usage_events VALUES (?,?,?,?,?,?)",
            ("past",dt.datetime(2020,1,12,tzinfo=dt.timezone.utc).timestamp(),"bedrock","fixture",
             json.dumps({"input_tokens":1000000,"output_tokens":100}),"Historical fixture"))
        reconcile(self.store,{"month":"2020-01","model":"fixture","amount":5})
        data=report(self.store)
        self.assertEqual(data["monthly"]["estimated_usd"],0)
        self.assertAlmostEqual(data["bill_comparisons"][0]["estimated_usd"],2.001)
        self.assertAlmostEqual(data["bill_comparisons"][0]["difference_usd"],2.999)


    def test_missing_usage_stays_unpriced_and_explicit_zero_is_reported(self):
        with Call(self.store, self.cfg, "fixture", "Chat") as call:
            call.complete({"usage": {"input_tokens": 0}})
        with Call(self.store, self.cfg, "fixture", "Chat") as call:
            call.complete({"usage": {"input_tokens": True, "output_tokens": -1}})
        data = report(self.store)
        self.assertEqual(data["totals"]["unpriced_requests"], 2)
        self.assertEqual(data["totals"]["missing_usage_calls"], 0)
        self.assertIsNone(data["totals"]["estimated_usd"])
        self.assertIsNone(data["monthly"]["estimated_usd"])
        self.assertIsNone(data["daily"][0]["estimated_usd"])
        self.assertIsNone(data["models"][0]["estimated_usd"])
        with Call(self.store, self.cfg, "fixture", "Chat") as call:
            call.complete({"usage": {"input_tokens": 0, "output_tokens": 0}})
        data = report(self.store)
        self.assertEqual(data["totals"]["requests"], 3)
        self.assertEqual(data["totals"]["estimated_usd"], 0)
        self.assertEqual(data["totals"]["unpriced_requests"], 2)

    def test_legacy_ambiguous_zero_cannot_prove_complete_usage(self):
        usage = {"input_tokens": 0, "output_tokens": 50, "cache_read_input_tokens": 0}
        self.store.execute("INSERT INTO usage_events VALUES (?,?,?,?,?,?)",
            ("legacy", dt.datetime.now(dt.timezone.utc).timestamp(), "bedrock", "fixture", json.dumps(usage), "Chat"))
        data = report(self.store)
        self.assertEqual(data["totals"]["output_tokens"], 50)
        self.assertEqual(data["totals"]["unpriced_requests"], 1)
        self.assertIsNone(data["totals"]["estimated_usd"])


    def test_adapters_preserve_partial_usage_through_ledger(self):
        from app.gemini_vertex import message as gemini
        from app.opencode_bedrock import message as gateway
        from app.ollama_local import result as ollama

        with Call(self.store, {"ai": {"provider": "gemini"}}, "fixture", "Chat") as call:
            call.complete(gemini("fixture", [{"text": "ok"}], {"promptTokenCount": 100}, "STOP"))
        with Call(self.store, {"ai": {"provider": "opencode"}}, "fixture", "Chat") as call:
            call.complete(gateway("fixture", "ok", [], {"completion_tokens": None, "prompt_tokens": "invalid"}))
        with Call(self.store, {"ai": {"provider": "opencode"}}, "fixture", "Chat") as call:
            call.complete(gateway("fixture", "ok", [], {"completion_tokens": 0, "prompt_tokens": 0}))
        with Call(self.store, {"ai": {"provider": "ollama"}}, "fixture", "Chat") as call:
            call.complete(ollama("fixture", "ok", [], {"done": True, "eval_count": 4}))
        self.assertTrue(call.reported)
        records = [json.loads(row["tokens"]) for row in self.store.rows("SELECT tokens FROM usage_events ORDER BY created")]
        self.assertNotIn("output_tokens", records[0])
        self.assertEqual(records[0]["input_tokens"], 100)
        self.assertEqual(records[1]["_incomplete"], {"input_tokens": "invalid", "output_tokens": "null", "cache_partition": "missing"})
        self.assertEqual((records[2]["input_tokens"], records[2]["output_tokens"]), (0, 0))
        self.assertNotIn("input_tokens", records[3])
        self.assertEqual(report(self.store)["totals"]["cost_coverage"], "partial")

    def test_responses_bridge_and_anthropic_sdk_do_not_fill_unset_fields(self):
        from anthropic.types import Usage
        from app.opencode_bedrock import message
        from app.opencode_responses import result
        from app.usage_fields import raw

        response = {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "ok"}]}],
                    "usage": {"output_tokens": 6}}
        self.assertEqual(raw(result(response, "fixture", message).usage), {"output_tokens": 6})
        sdk = Usage.model_construct(input_tokens=5)
        self.assertEqual(raw(sdk), {"input_tokens": 5})
        with Call(self.store, self.cfg, "fixture", "Chat") as call:
            call.complete({"usage": sdk})
        data = report(self.store)["totals"]
        self.assertEqual(data["input_tokens"], 5)
        self.assertIsNone(data["estimated_usd"])


    def test_cache_partition_mixed_invoice_and_known_only_budget(self):
        from app.usage import enforce_budget

        config = {"ai": {"provider": "bedrock-openai"}}
        with Call(self.store, config, "fixture", "Chat") as call:
            call.complete({"usage": {"input_tokens": 1_000_000, "output_tokens": 0,
                                    "input_tokens_details": {"cached_tokens": 0}}})
        with Call(self.store, config, "fixture", "Chat") as call:
            call.complete({"usage": {"input_tokens": 50, "output_tokens": 2,
                                    "input_tokens_details": {"cached_tokens": None}}})
        with Call(self.store, config, "alias", "Chat") as call:
            call.complete({"model": "fixture", "usage": None})
        current = monthly(self.store)["month"]
        reconcile(self.store, {"month": current, "model": "fixture", "amount": 5})
        save_budget(self.store, {"monthly_usd": 2.01, "mode": "stop"})
        data = report(self.store)
        for row in (data["totals"], data["daily"][0], data["models"][0], data["monthly"]):
            self.assertEqual((row["estimated_usd"], row["cost_coverage"]), (2, "partial"))
            self.assertEqual((row["unpriced_requests"], row["missing_usage_calls"]), (1, 1))
        self.assertEqual(data["monthly"]["budget_status"], "coverage_unknown")
        self.assertIsNone(data["bill_comparisons"][0]["difference_usd"])
        enforce_budget(self.store)
        save_budget(self.store, {"monthly_usd": 2, "mode": "stop"})
        self.assertEqual(monthly(self.store)["budget_status"], "reached")
        with self.assertRaisesRegex(ValueError, "budget reached"):
            enforce_budget(self.store)


    def test_responses_partition_provenance_and_cost_coverage_by_bucket(self):
        for provider in ("chatgpt", "bedrock-openai"):
            cfg = {"ai": {"provider": provider}}
            samples = [({"input_tokens": 0, "output_tokens": 0}, {"cache_partition": "missing"}),
                       ({"input_tokens": 5, "output_tokens": None}, {"output_tokens": "null", "cache_partition": "missing"}),
                       ({"input_tokens": 3}, {"output_tokens": "missing", "cache_partition": "missing"}),
                       ({"input_tokens": 9, "output_tokens": 1, "cache_read_input_tokens": 7,
                         "input_tokens_details": {"cached_tokens": 2}}, None)]
            for incoming, reason in samples:
                with Call(self.store, cfg, provider, "fixture") as meter:
                    meter.complete({"usage": incoming})
                row = self.store.rows("SELECT tokens FROM usage_events WHERE provider=? ORDER BY created DESC LIMIT 1",
                                      (provider,))[0]
                tokens = json.loads(row["tokens"])
                self.assertEqual(tokens.get("_incomplete"), reason)
                if reason is None:
                    self.assertEqual((tokens["input_tokens"], tokens["cache_read_input_tokens"]), (7, 2))
        result = report(self.store)
        for row in (result["totals"], result["daily"][0], *result["models"]):
            multiplier = 1 if "model" in row else 2
            self.assertEqual(row["input_tokens"] + row["cache_read_input_tokens"], 17 * multiplier)
            self.assertEqual(row["output_tokens"], multiplier)
            self.assertIsNone(row["estimated_usd"])
        self.assertEqual(result["monthly"]["unpriced_requests"], 8)

    def test_cache_provenance_distinguishes_missing_null_malformed_and_zero(self):
        from app.opencode_bedrock import message

        for details, expected in (({}, "missing"), (None, "null"), ([], "invalid"), ({"cached_tokens": 0}, None)):
            with self.subTest(expected=expected):
                response = {"prompt_tokens": 3, "completion_tokens": 2, "prompt_tokens_details": details}
                with Call(self.store, {"ai": {"provider": "opencode"}}, "fixture", "Chat") as call:
                    call.complete(message("fixture", "ok", [], response))
                row = self.store.rows("SELECT tokens FROM usage_events ORDER BY created DESC LIMIT 1")[0]
                tokens = json.loads(row["tokens"])
                self.assertEqual(tokens.get("_incomplete", {}).get("cache_partition"), expected)
                if expected is None:
                    self.assertEqual(tokens["cache_read_input_tokens"], 0)
