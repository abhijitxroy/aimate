"""Exercise recovery through the production review generator and encrypted store."""
import asyncio
from collections import Counter
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from app.final_review import run
from app.final_review_checkpoints import ReviewCheckpoint
from app.final_review_panel import capture, fingerprint, profiles, put_profile, save_preference
from app.store import Store
from test_app import fixture_config
from test_final_review import Model, panel, services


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

    def review(self, factory=None):
        return run(self.store, self.cid, self.question,
                   client_factory=factory or (lambda config: Model(config, self.calls)),
                   services_factory=lambda config: services(config, [], {}),
                   chatgpt=None, access_check=lambda: None)

    async def finish(self, factory=None):
        return [event async for event in self.review(factory)]

    def counts(self):
        return Counter(args["model"] for _, args in self.calls)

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
