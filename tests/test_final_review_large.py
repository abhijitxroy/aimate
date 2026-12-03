"""Exercise Final Review batching through scoped source reads and metered provider fixtures."""
import asyncio
import base64
from collections import Counter
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from app.connectors import Services
from app.final_review import run
from app.final_review_batches import citation_lines
from app.final_review_checkpoints import ReviewCheckpoint
from app.final_review_evidence import LINE_ENDINGS, validate_report
from app.final_review_panel import capture, fingerprint, preference, profiles, put_profile, save_preference
from app.final_review_sources import blob_sha
from app.store import Store
from app.usage import save_budget, save_rate
from test_final_review import BASE, HEAD, panel
from test_app import fixture_config


class LargeFinalReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(self.directory.name)
        self.addCleanup(lambda: self.store.db.close())
        config = fixture_config()
        config["github"]["url"] = "https://api.github.com"
        self.store.save_config(config)
        self.cid = self.store.new_conversation()
        panel(self.store)
        self.versions = {("a.py", HEAD): self.text("added"), ("b.py", HEAD): self.text("modified_head"),
                         ("b.py", BASE): self.text("modified_base"), ("c.py", HEAD): self.text("renamed_head"),
                         ("old.py", BASE): self.text("renamed_base"), ("removed.py", BASE): self.text("removed")}
        self.manifest = [{"filename": "a.py", "status": "added"}, {"filename": "b.py", "status": "modified"},
                         {"filename": "c.py", "previous_filename": "old.py", "status": "renamed"},
                         {"filename": "removed.py", "status": "removed"}]
        self.calls, self.downloads = [], []
        self.head, self.base = HEAD, BASE
        self.count = None
        self.after_download = lambda: None
        self.model_hook = None
        self.github_allowed = True
        self.counters = {"input_tokens": 100, "output_tokens": 10}

    @staticmethod
    def text(name):
        return ("# " + "x" * 84 + "\r\n") * 420 + f"marker_{name} = 1\r\n"

    def github(self, config):
        def remote(request):
            path = request.url.path
            if path.endswith("/files"):
                page = int(request.url.params["page"])
                return httpx.Response(200, json=self.manifest[(page - 1) * 5:page * 5])
            if "/pulls/" in path:
                return httpx.Response(200, json={"head": {"sha": self.head}, "base": {"sha": self.base},
                                                "changed_files": self.count if self.count is not None else len(self.manifest)})
            if "/compare/" in path:
                return httpx.Response(200, json={"merge_base_commit": {"sha": BASE}})
            if "/git/commits/" in path:
                if not self.github_allowed:
                    return httpx.Response(403, json={})
                return httpx.Response(200, json={"sha": path.rsplit("/", 1)[-1]})
            name, commit = path.rsplit("/", 1)[-1], request.url.params["ref"]
            self.downloads.append((name, commit))
            value = self.versions[(name, commit)]
            raw = value.encode() if isinstance(value, str) else value
            self.after_download()
            return httpx.Response(200, json={"type": "file", "encoding": "base64", "sha": blob_sha(raw),
                                            "content": base64.b64encode(raw).decode()})
        return Services(config, httpx.MockTransport(remote))

    def factory(self, config):
        async def create(**args):
            data = json.loads(args["messages"][0]["content"])
            batch = data.get("evidence", {}).get("batch")
            role = "synthesis" if batch is None else "lead" if "independent_reports" in data else "reviewer"
            self.calls.append((args["model"], role, data))
            if self.model_hook:
                await self.model_hook(args["model"], role, batch)
            findings = []
            if batch:
                for (path, commit, line), fragments in citation_lines(batch).items():
                    if fragments[0].startswith("marker_"):
                        quote = fragments[0]
                        findings.append({"severity": "P2", "path": path, "commit": commit, "line": line,
                                         "quote": quote, "claim": quote, "scenario": "Fixture assessment",
                                         "suggestion": "Fixture correction"})
            text = json.dumps({"summary": "Fixture assessment.", "findings": findings, "gaps": []})
            return SimpleNamespace(model=args["model"], stop_reason="end_turn", usage=self.counters,
                                   content=[SimpleNamespace(type="text", text=text)])

        async def close():
            pass

        return SimpleNamespace(messages=SimpleNamespace(create=create), close=close)

    def stream(self, check=lambda: None):
        return run(self.store, self.cid, "Review https://github.com/team/repo/pull/7",
                   client_factory=self.factory, services_factory=self.github, chatgpt=None, access_check=check)

    async def finish(self, check=lambda: None):
        return [event async for event in self.stream(check)]

    def reopen(self):
        self.store.db.close()
        self.store = Store(self.directory.name)

    async def test_maximum_stage_plan_can_finish_on_its_last_allowed_dispatch(self):
        self.manifest = [{"filename": f"file{i}.py", "status": "added"} for i in range(8)]
        self.versions = {(row["filename"], HEAD): self.text(f"source_{i}")
                         for i, row in enumerate(self.manifest)}
        selection = preference(self.store)
        for i in range(4):
            profile = capture(self.store, {"name": f"Reviewer {i}", "scope": "non-intel", "model": f"fixture-{i}"})
            value = profiles(self.store)[profile["id"]]
            value["verified"] = fingerprint(value["ai"])
            put_profile(self.store, profile["id"], value)
            selection["reviewers"].append(profile["id"])
        save_preference(self.store, {"reviewers": selection["reviewers"], "lead": selection["lead"]})
        result = (await self.finish())[-1]["final_review"]
        self.assertEqual(result["coverage"]["batch_count"], 8)
        execution = result["execution"]
        self.assertTrue(execution["complete"])
        self.assertEqual(execution["planned_calls"], 57)
        self.assertEqual(execution["new_calls"], 57)
        self.assertEqual(execution["dispatch_reservations"], 57)
        self.assertEqual(execution["remaining_dispatch_allowance"], 0)
        self.assertFalse(execution["dispatch_limit_reached"])
        self.assertFalse(self.store.rows("SELECT call FROM final_review_calls"))
        self.reopen()
        self.assertEqual(self.store.rows("SELECT reservations FROM final_review_dispatch"), [{"reservations": 57}])

    async def test_complete_large_snapshot_reviewers_lead_and_saved_coverage(self):
        done = (await self.finish())[-1]
        data = done["final_review"]
        coverage = data["coverage"]
        self.assertTrue(data["execution"]["complete"])
        self.assertEqual(coverage["source_count"], 6)
        self.assertGreater(coverage["raw_bytes"], 180_000)
        count = coverage["batch_count"]
        self.assertGreater(count, 1)
        self.assertEqual(done["usage"]["input_tokens"], (count * 3 + 1) * 100)
        self.assertEqual(len(self.store.rows("SELECT id FROM usage_calls")), count * 3 + 1)
        for model in ("model-one", "model-two"):
            observed = [p["evidence"] for selected, role, p in self.calls if selected == model and role == "reviewer"]
            self.assertEqual([evidence["batch"]["id"] for evidence in observed], list(range(1, count + 1)))
            self.assertTrue(all(evidence["hash"] == data["snapshot_hash"] for evidence in observed))
            if model == "model-one":
                first = observed
            else:
                self.assertEqual(first, observed)
        leads = [payload for _, role, payload in self.calls if role == "lead"]
        self.assertEqual([len(payload["independent_reports"]) for payload in leads], [2] * count)
        self.assertEqual(self.calls[-1][1], "synthesis")
        self.assertEqual(len(self.calls[-1][2]["reconciliations"]), count)
        self.assertEqual(data["comparison"]["counts"]["retained"], 6)
        self.reopen()
        saved = json.loads(self.store.rows("SELECT metadata FROM turn_usage")[0]["metadata"])["final_review"]
        snapshot = saved["snapshot"]
        self.assertEqual({(source["path"], source["commit"]) for source in snapshot["sources"]}, set(self.versions))
        endings = {key: value for value, key in LINE_ENDINGS.items()}
        for source in snapshot["sources"]:
            reconstructed = "".join(line + endings[ending] for line, ending in
                                    zip(source["lines"], source["line_endings"], strict=True))
            self.assertEqual(reconstructed, self.versions[source["path"], source["commit"]])
            self.assertEqual(source["blob_sha"], blob_sha(reconstructed.encode()))
        later = saved["report"]["findings"][-1]
        with self.assertRaisesRegex(ValueError, "outside its assigned source batch"):
            validate_report(json.dumps({"summary": "fixture", "findings": [later], "gaps": []}), snapshot,
                            batch=first[0]["batch"])
        self.assertEqual(saved["coverage"], coverage)

    async def test_incomplete_then_restart_reuses_committed_review_and_lead_batches(self):
        async def interrupt_second_lead(model, role, batch):
            if role == "lead" and batch["id"] == 2:
                raise TimeoutError
        self.model_hook = interrupt_second_lead
        first = (await self.finish())[-1]["final_review"]
        self.assertFalse(first["execution"]["complete"])
        self.assertIn("Batch 2/", first["execution"]["lead_status"])
        committed = first["coverage"]["batch_count"] * 2 + 1
        self.assertEqual(len(self.store.rows("SELECT call FROM final_review_calls")), committed)
        initial_ledger = len(self.store.rows("SELECT id FROM usage_calls"))
        self.calls.clear()
        self.downloads.clear()
        self.model_hook = None
        self.reopen()
        final = (await self.finish())[-1]["final_review"]
        self.assertTrue(final["execution"]["complete"])
        self.assertEqual(final["execution"]["recovered_calls"], committed)
        self.assertEqual(self.downloads, [])
        self.assertEqual(Counter(role for _, role, _ in self.calls)["reviewer"], 0)
        self.assertEqual(len(self.store.rows("SELECT id FROM usage_calls")), initial_ledger + len(self.calls))
        self.assertEqual(self.store.rows("SELECT call FROM final_review_calls"), [])

    async def test_interrupted_reviewer_recovers_first_batch_and_reports_new_usage(self):
        reached = asyncio.Event()

        async def wait_on_second(model, role, batch):
            if role == "reviewer" and batch["id"] == 2:
                reached.set()
                await asyncio.Future()
        self.model_hook = wait_on_second
        task = asyncio.create_task(self.finish())
        await asyncio.wait_for(reached.wait(), 15)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        saved = len(self.store.rows("SELECT call FROM final_review_calls"))
        self.assertGreater(saved, 0)
        self.assertEqual(self.store.rows("SELECT id FROM turns"), [])
        self.reopen()
        self.calls.clear()
        self.model_hook = None
        self.counters = None
        result = (await self.finish())[-1]
        self.assertTrue(result["completion"]["complete"])
        self.assertEqual(result["usage"], {})
        self.assertEqual(result["final_review"]["execution"]["recovered_calls"], saved)
        self.assertEqual(result["final_review"]["execution"]["unknown_usage_calls"], len(self.calls))
        self.assertEqual(result["final_review"]["execution"]["dispatch_reservations"],
                         len(self.store.rows("SELECT id FROM usage_calls")))

    async def test_stop_budget_prevents_next_batch_dispatch(self):
        for model in ("model-one", "model-two"):
            save_rate(self.store, {"model": model, "input": 20_000, "output": 0, "cache_read": 0, "cache_write": 0})
        save_budget(self.store, {"monthly_usd": 1, "mode": "stop"})
        events = await self.finish()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.store.rows("SELECT id FROM usage_calls")), 1)
        self.assertEqual(events[-1]["final_review"]["execution"]["dispatch_reservations"], 1)
        self.assertFalse(events[-1]["completion"]["complete"])
        self.assertTrue(any("budget reached" in reviewer["error"] for reviewer in events[-1]["final_review"]["reviewers"]))

    async def test_missing_manifest_api_limit_and_unsupported_source_fail_before_dispatch(self):
        for count, expected in ((7, "incomplete"), (3001, "API limit"), (81, "80 changed files")):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, expected):
                self.count = count
                await self.finish()
        self.count = None
        for raw, expected in ((b"\0binary", "binary"), (b"\xff", "UTF-8"), (b"x" * 300_001, "byte limit")):
            with self.subTest(raw_length=len(raw)), self.assertRaisesRegex(ValueError, expected):
                self.versions["a.py", HEAD] = raw
                await self.finish()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.store.rows("SELECT id FROM turns"), [])

    async def test_total_source_limit_base_and_manifest_change_fail_closed(self):
        with patch("app.final_review_evidence.MAX_RAW_BYTES", 70_000):
            with self.assertRaisesRegex(ValueError, "byte limit"):
                await self.finish()
        self.after_download = lambda: setattr(self, "base", "c" * 40)
        with self.assertRaisesRegex(ValueError, "PR changed"):
            await self.finish()
        self.assertEqual(self.calls, [])
        self.base = BASE
        self.after_download = lambda: None

        async def change_manifest(model, role, batch):
            self.manifest[0]["status"] = "removed"
        self.model_hook = change_manifest
        with self.assertRaisesRegex(ValueError, "PR changed"):
            await self.finish()
        self.assertEqual(self.store.rows("SELECT id FROM turns"), [])

    async def test_access_revoked_after_first_batch_does_not_save_review(self):
        allowed = True

        def check():
            if not allowed:
                raise ValueError("Fixture access revoked")

        async def revoke(model, role, batch):
            nonlocal allowed
            if batch["id"] == 2:
                allowed = False
        self.model_hook = revoke
        with self.assertRaisesRegex(ValueError, "revoked"):
            await self.finish(check)
        self.assertEqual(self.store.rows("SELECT id FROM turns"), [])
        self.assertTrue(all(role == "reviewer" for _, role, _ in self.calls))


    async def test_github_access_revoked_between_batches_blocks_next_dispatch(self):
        async def revoke(model, role, batch):
            self.github_allowed = False
        self.model_hook = revoke
        with self.assertRaisesRegex(ValueError, "could not be reverified"):
            await self.finish()
        self.assertTrue(self.calls)
        self.assertTrue(all(data["evidence"]["batch"]["id"] == 1 for _, _, data in self.calls))
        self.assertEqual(self.store.rows("SELECT id FROM turns"), [])

    async def test_completed_provider_call_without_commit_is_retried(self):
        original = ReviewCheckpoint.save
        fail_once = True

        def interrupt_save(checkpoint, key, text):
            nonlocal fail_once
            if fail_once:
                fail_once = False
                raise RuntimeError("Fixture lost response before durable save")
            return original(checkpoint, key, text)

        with patch.object(ReviewCheckpoint, "save", interrupt_save):
            first = (await self.finish())[-1]["final_review"]
        self.assertFalse(first["execution"]["complete"])
        failed_model, failed_role, failed_input = self.calls[0]
        self.assertEqual(failed_role, "reviewer")
        initial_ledger = len(self.store.rows("SELECT id FROM usage_calls"))
        self.reopen()
        self.calls.clear()
        final = (await self.finish())[-1]["final_review"]
        self.assertTrue(final["execution"]["complete"])
        self.assertIn((failed_model, failed_role, failed_input), self.calls)
        self.assertEqual(len(self.store.rows("SELECT id FROM usage_calls")), initial_ledger + len(self.calls))
        self.assertEqual(final["execution"]["dispatch_reservations"], initial_ledger + len(self.calls))

    async def test_changed_head_invalidates_model_batches_but_reuses_unchanged_base_sources(self):
        iterator = self.stream()
        try:
            async for event in iterator:
                if event.get("event") == "tool" and "lead reconciliation" in event.get("name", ""):
                    break
        finally:
            await iterator.aclose()
        self.assertTrue(self.store.rows("SELECT call FROM final_review_calls"))
        prior_hash = self.calls[0][2]["evidence"]["hash"]
        new_head = "d" * 40
        for path, commit in list(self.versions):
            if commit == HEAD:
                self.versions[path, new_head] = self.versions[path, commit]
        self.head = new_head
        self.calls.clear()
        self.downloads.clear()
        self.reopen()
        final = (await self.finish())[-1]["final_review"]
        self.assertTrue(final["execution"]["complete"])
        self.assertNotEqual(final["snapshot_hash"], prior_hash)
        self.assertEqual(final["execution"]["recovered_calls"], 0)
        self.assertEqual(final["execution"]["dispatch_reservations"], len(self.calls))
        self.assertEqual(len(self.store.rows("SELECT review FROM final_review_dispatch")), 2)
        self.assertTrue(self.downloads)
        self.assertTrue(all(commit == new_head for _, commit in self.downloads))

    async def test_valid_contents_blob_for_wrong_manifest_file_is_rejected(self):
        self.manifest[0]["sha"] = blob_sha(b"different pinned file bytes")
        with self.assertRaisesRegex(ValueError, "source bytes do not match the pinned blob"):
            await self.finish()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.store.rows("SELECT source FROM final_review_sources"), [])
