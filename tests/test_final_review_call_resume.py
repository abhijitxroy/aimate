"""Exercise recovery through the production review generator and encrypted store."""
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from app.chatgpt import ChatGPT, PERMISSION
from app.final_review import run
from app.final_review_checkpoints import ReviewCheckpoint
from app.final_review_panel import capture, fingerprint, profiles, put_profile, save_preference
from app.store import Store
from test_app import fixture_config
from test_final_review import Model, panel, report, services


class FinalReviewCallResumeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        self.store = Store(self.directory)
        self.addCleanup(lambda: self.store.db.close())
        config = fixture_config()
        config["github"]["url"] = "https://api.github.com"
        self.store.save_config(config)
        panel(self.store)
        self.cid = self.store.new_conversation()
        self.calls = []
        self.question = "Review https://github.com/team/repo/pull/4"

    def reopen(self):
        self.store.db.close()
        self.store = Store(self.directory)

    def review(self, factory=None, *, chatgpt=None, source=None):
        return run(self.store, self.cid, self.question,
                   client_factory=factory or (lambda config: Model(config, self.calls)),
                   services_factory=lambda config: services(config, [], source or {}),
                   chatgpt=chatgpt, access_check=lambda: None)

    async def finish(self, factory=None, **options):
        return [event async for event in self.review(factory, **options)]

    def counts(self):
        return Counter(args["model"] for _, args in self.calls)

    async def test_cached_chatgpt_reviewer_and_lead_require_current_oauth_binding(self):
        class LocalChatGPT(ChatGPT):
            model_calls = 0

            async def response_events(self, payload, expected_account):
                await self.access_token(expected_account)
                self.model_calls += 1
                yield {"type": "response.completed", "response": {"status": "completed", "output": [
                    {"type": "message", "content": [{"type": "output_text", "text": json.dumps(report())}]}]}}

        selected = list(profiles(self.store))
        profile = profiles(self.store)[selected[-1]]
        profile["ai"] = {"provider": "chatgpt", "model": "fixture-chatgpt", "account": "first"}
        profile["verified"] = fingerprint(profile["ai"])
        put_profile(self.store, selected[-1], profile)
        connection = LocalChatGPT(self.store)
        account = {"access_token": "fixture-oauth", "scopes": [PERMISSION], "expires_at": time.time() + 3600}
        for change in ("none", "disconnect", "switch", "remove permission"):
            with self.subTest(change=change):
                self.cid = self.store.new_conversation()
                self.calls.clear()
                connection.model_calls = 0
                record = {"active": "first", "accounts": {"first": dict(account), "second": dict(account)}}
                connection.save(record)
                with patch.object(self.store, "save_turn", side_effect=RuntimeError("Interrupted transaction")):
                    with self.assertRaisesRegex(RuntimeError, "Interrupted transaction"):
                        await self.finish(chatgpt=connection)
                self.assertEqual(connection.model_calls, 2)
                if change == "disconnect":
                    await connection.disconnect()
                elif change == "switch":
                    record["active"] = "second"
                    connection.save(record)
                elif change == "remove permission":
                    record["accounts"]["first"]["scopes"] = []
                    connection.save(record)
                result = (await self.finish(chatgpt=connection))[-1]
                self.assertEqual(connection.model_calls, 2)
                self.assertEqual(result["completion"]["complete"], change == "none")
                self.assertEqual(result["final_review"]["lead_completed"], change == "none")
                self.assertEqual(bool(result["final_review"]["reviewers"][-1].get("report")), change == "none")

    async def test_empty_reviewer_and_lead_are_retried_after_interruption(self):
        for empty_role in ("reviewer", "lead"):
            with self.subTest(empty_role=empty_role):
                self.cid = self.store.new_conversation()
                self.calls.clear()

                class EmptyModel(Model):
                    async def create(self, **args):
                        response = await super().create(**args)
                        lead = "independent_reports" in json.loads(args["messages"][0]["content"])
                        if (empty_role == "lead" and lead
                                or empty_role == "reviewer" and not lead and args["model"] == "model-one"):
                            response.content[0].text = '{"summary":"   ","findings":[],"gaps":[]}'
                        return response

                with patch.object(self.store, "save_turn", side_effect=RuntimeError("Interrupted transaction")):
                    with self.assertRaisesRegex(RuntimeError, "Interrupted transaction"):
                        await self.finish(lambda config: EmptyModel(config, self.calls))
                self.assertEqual(len(self.store.rows("SELECT call FROM final_review_calls WHERE conversation=?",
                                                     (self.cid,))), 2)
                self.reopen()
                self.calls.clear()
                result = (await self.finish())[-1]
                self.assertTrue(result["completion"]["complete"])
                self.assertEqual(self.counts(), {"model-two": 1} if empty_role == "lead"
                                 else {"model-one": 1, "model-two": 1})

    async def test_mismatched_blob_blocks_all_model_calls_and_checkpoints(self):
        for source_resume in ("0", "1"):
            with self.subTest(source_resume=source_resume), patch.dict(
                    os.environ, {"AIMATE_FINAL_REVIEW_RESUME_ENABLED": source_resume}):
                with self.assertRaisesRegex(ValueError, "source bytes do not match"):
                    await self.finish(source={"blob": "c" * 40})
                self.assertEqual(self.calls, [])
                self.assertEqual(self.store.rows("SELECT call FROM final_review_calls"), [])

    async def test_committed_reviewers_and_lead_survive_turn_save_failure(self):
        selected = list(profiles(self.store))
        third = capture(self.store, {"name": "Third", "scope": "non-intel", "model": "model-three"})
        profile = profiles(self.store)[third["id"]]
        profile["verified"] = fingerprint(profile["ai"])
        put_profile(self.store, third["id"], profile)
        save_preference(self.store, {"reviewers": [*selected, third["id"]], "lead": selected[-1]})
        for enabled in (False, True):
            self.cid = self.store.new_conversation()
            self.calls.clear()
            with patch.dict(os.environ, {"AIMATE_FINAL_REVIEW_CALL_RESUME_ENABLED": "1" if enabled else "0"}):
                save = self.store.save_turn
                captured = []

                def interrupted(cid, messages, metadata, **kwargs):
                    captured.append(metadata["final_review"])
                    if enabled:
                        def before_commit():
                            kwargs["before_commit"]()
                            raise RuntimeError("Interrupted transaction")
                        return save(cid, messages, metadata, before_commit=before_commit)
                    raise RuntimeError("Interrupted transaction")

                with patch.object(self.store, "save_turn", side_effect=interrupted):
                    with self.assertRaisesRegex(RuntimeError, "Interrupted transaction"):
                        await self.finish()
                self.assertEqual(len(self.calls), 4)
                self.assertFalse(self.store.rows("SELECT id FROM turns WHERE conversation=?", (self.cid,)))
                self.reopen()
                self.calls.clear()
                events = await self.finish()
                self.assertEqual(len(self.calls), 0 if enabled else 4)
                self.assertEqual(events[-1]["final_review"]["comparison"], captured[0]["comparison"])
                self.assertEqual(events[-1]["final_review"]["reviewers"], captured[0]["reviewers"])
                self.assertFalse(self.store.rows("SELECT call FROM final_review_calls WHERE conversation=?",
                                                 (self.cid,)))

    async def test_after_reviewers_before_lead_only_lead_runs_on_resume(self):
        generator = self.review()
        try:
            async for event in generator:
                if event.get("name") == "Final review · lead comparison":
                    break
        finally:
            await generator.aclose()
        self.assertEqual(self.counts(), {"model-one": 1, "model-two": 1})
        self.reopen()
        self.calls.clear()
        await self.finish()
        self.assertEqual(self.counts(), {"model-two": 1})

    async def test_interrupted_peer_is_retried_and_committed_peer_is_reused(self):
        pending = asyncio.Event()

        def factory(config):
            return Model(config, self.calls, gate=pending if config["ai"]["model"] == "model-two" else None)

        generator = self.review(factory)
        try:
            async for event in generator:
                if event.get("event") == "tool_done" and event.get("name") == "Final review · First":
                    break
        finally:
            await generator.aclose()
        self.reopen()
        self.calls.clear()
        await self.finish()
        self.assertEqual(self.counts(), {"model-two": 2})

    async def test_invalid_report_retries_and_changed_lead_input_is_recomputed(self):
        def factory(config):
            return Model(config, self.calls, invalid=config["ai"]["model"] == "model-one")

        result = (await self.finish(factory))[-1]
        self.assertFalse(result["completion"]["complete"])
        self.assertEqual(len(self.calls), 3)
        self.reopen()
        self.calls.clear()
        result = (await self.finish())[-1]
        self.assertTrue(result["completion"]["complete"])
        self.assertEqual(self.counts(), {"model-one": 1, "model-two": 1})

    async def test_corrupt_checkpoint_is_ignored_and_live_lock_rejects_second_instance(self):
        original = self.review()
        try:
            async for event in original:
                if event.get("name") == "Final review · lead comparison":
                    break
            with self.assertRaisesRegex(ValueError, "already running"):
                await self.finish()
        finally:
            await original.aclose()
        self.store.execute("UPDATE final_review_calls SET encrypted='damaged'")
        self.reopen()
        self.calls.clear()
        await self.finish()
        self.assertEqual(len(self.calls), 3)

    def test_call_key_binds_prompt_contract_and_model_credentials(self):
        config = {"id": "profile", "scope": "non-intel", "ai": {"provider": "anthropic", "model": "one"}}
        original = ReviewCheckpoint.key("reviewer", config, "evidence", "system")
        self.assertNotEqual(original, ReviewCheckpoint.key("lead", config, "evidence", "system"))
        self.assertNotEqual(original, ReviewCheckpoint.key("reviewer", config, "new evidence", "system"))
        self.assertNotEqual(original, ReviewCheckpoint.key("reviewer", config, "evidence", "new system"))
        self.assertNotEqual(original, ReviewCheckpoint.key("reviewer", config, "evidence", "system", 512))
        config["ai"]["api_key"] = "rotated"
        self.assertNotEqual(original, ReviewCheckpoint.key("reviewer", config, "evidence", "system"))

    async def test_other_process_cannot_resume_while_lock_is_live(self):
        generator = self.review()
        try:
            self.assertEqual((await anext(generator))["event"], "model")
            command = """
import sys
from app.final_review_checkpoints import ReviewCheckpoint
from app.store import Store
directory, cid = sys.argv[1:]
store = Store(directory)
try:
    checkpoint = ReviewCheckpoint.start(store, cid, 'team/repo', 4, 'request', store.config(), lambda: None)
except ValueError:
    sys.exit(71)
checkpoint.close()
"""
            result = await asyncio.to_thread(
                subprocess.run, [sys.executable, "-c", command, self.directory, self.cid],
                cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=25)
            self.assertEqual(result.returncode, 71, result.stderr)
        finally:
            await generator.aclose()
        result = await asyncio.to_thread(
            subprocess.run, [sys.executable, "-c", command, self.directory, self.cid],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr)
