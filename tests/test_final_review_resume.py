import asyncio
import base64
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx

from app.connectors import Services
from app.final_review_evidence import collect
from app.final_review_sources import fingerprint
from app.review import ReviewReader
from app.store import Store


REPO = "team/resume"
HEAD, BASE, NEW_HEAD = ("a" * 40, "b" * 40, "d" * 40)


class GitHubFixture:
    def __init__(self, count):
        self.files = {f"source-{i:02}.txt": f"line {i}\n" for i in range(count)}
        self.head = HEAD
        self.modified = set()
        self.downloads = []
        self.probes = []
        self.denied = False
        self.before_download = None

    async def respond(self, request):
        path = request.url.path
        if "/contents/" in path:
            name = path.split("/contents/", 1)[1]
            revision = request.url.params["ref"]
            self.downloads.append((name, revision))
            if self.before_download:
                status = await self.before_download(name)
                if status:
                    return httpx.Response(status)
            if self.denied:
                return httpx.Response(403)
            text = self.files[name] + ("changed content\n" if revision == NEW_HEAD else "")
            raw = text.encode()
            blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
            return httpx.Response(200, json={"type": "file", "encoding": "base64", "sha": blob,
                                            "content": base64.b64encode(raw).decode()})
        if "/git/commits/" in path:
            sha = path.rsplit("/", 1)[1]
            self.probes.append(sha)
            return httpx.Response(403) if self.denied else httpx.Response(200, json={"sha": sha})
        if path.endswith("/files"):
            start = (int(request.url.params["page"]) - 1) * 5
            return httpx.Response(200, json=[{"filename": name, "status": "modified" if name in self.modified else "added"}
                                           for name in list(self.files)[start:start + 5]])
        if "/pulls/" in path:
            return httpx.Response(200, json={"head": {"sha": self.head}, "base": {"sha": BASE},
                                            "changed_files": len(self.files)})
        if "/compare/" in path:
            return httpx.Response(200, json={"merge_base_commit": {"sha": BASE}})
        return httpx.Response(404)


class FinalReviewResumeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        self.store = Store(self.directory)
        self.addCleanup(lambda: self.store.db.close())
        self.store.save_config({"github": {"url": "https://api.github.com", "repos": [REPO], "token": "fixture"}})
        self.cid = self.store.new_conversation()

    def reopen(self):
        self.store.db.close()
        self.store = Store(self.directory)

    async def collect(self, fixture, *, store=None, cid=None):
        store = store or self.store
        config = store.config()
        services = Services(config, httpx.MockTransport(fixture.respond))
        return await collect(services, REPO, 7, config, lambda: None, store=store, cid=cid or self.cid)

    async def interrupt(self, coroutine, reached):
        task = asyncio.create_task(coroutine)
        try:
            await asyncio.wait_for(reached.wait(), timeout=15)
        finally:
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

    async def test_large_review_reopen_compares_baseline_and_resumed_downloads(self):
        measured = {}
        for enabled in (False, True):
            cid = self.store.new_conversation()
            fixture = GitHubFixture(60)
            reached = asyncio.Event()

            async def pause_after_fifteen(name):
                if name == "source-15.txt":
                    reached.set()
                    await asyncio.Future()

            fixture.before_download = pause_after_fifteen
            with patch.dict(os.environ, {"AIMATE_FINAL_REVIEW_RESUME_ENABLED": "1" if enabled else "0"}):
                await self.interrupt(self.collect(fixture, cid=cid), reached)
                self.assertEqual(len(fixture.downloads), 16)
                rows = self.store.rows("SELECT source FROM final_review_sources WHERE conversation=?", (cid,))
                self.assertEqual(len(rows), 15 if enabled else 0)
                self.assertEqual(self.store.history(cid), [])
                self.reopen()
                fixture.before_download = None
                fixture.downloads.clear()
                packet = await self.collect(fixture, cid=cid)
            measured[enabled] = (packet, list(fixture.downloads))
        baseline, downloads = measured[False]
        resumed, recovery = measured[True]
        self.assertEqual(baseline, resumed)
        self.assertTrue(resumed["coverage"]["complete_pr_read"])
        self.assertEqual(len(downloads), 60)
        self.assertEqual(len(recovery), 45)
        self.assertEqual([name for name, _ in recovery], list(GitHubFixture(60).files)[15:])
        print("60 pinned sources, interrupted after 15: retry downloaded 60 without checkpoints and 45 with them.")

    async def test_partial_unicode_source_resumes_at_first_unread_character(self):
        fixture = GitHubFixture(2)
        fixture.files["source-00.txt"] = "🧪" * 12_500 + "\ntail\n"
        observed, reached = [], asyncio.Event()
        original = ReviewReader.file

        async def pause_after_first_page(reader, args, **kwargs):
            result = await original(reader, args, **kwargs)
            data = result["data"]
            observed.append(data["next_column"])
            self.assertFalse(data["read_complete"])
            reached.set()
            await asyncio.Future()

        with patch.object(ReviewReader, "file", pause_after_first_page):
            await self.interrupt(self.collect(fixture), reached)
        self.assertGreater(observed[0], 0)
        self.reopen()
        fixture.downloads.clear()
        starts = []

        async def observe_resume(reader, args, **kwargs):
            result = await original(reader, args, **kwargs)
            if args["path"] == "source-00.txt":
                starts.append(args.get("start_column", 0))
            return result

        with patch.object(ReviewReader, "file", observe_resume):
            packet = await self.collect(fixture)
        self.assertEqual(starts[0], observed[0])
        self.assertEqual(fixture.downloads, [("source-01.txt", HEAD)])
        self.assertEqual(packet["sources"][0]["lines"], fixture.files["source-00.txt"].splitlines())

    async def test_failed_fetch_and_new_head_are_distinct_recovery_cases(self):
        fixture = GitHubFixture(3)

        async def fail_second(name):
            return 503 if name == "source-01.txt" else None

        fixture.before_download = fail_second
        with self.assertRaisesRegex(ValueError, "HTTP 503"):
            await self.collect(fixture)
        self.reopen()
        fixture.before_download = None
        fixture.downloads.clear()
        await self.collect(fixture)
        self.assertEqual(fixture.downloads, [("source-01.txt", HEAD), ("source-02.txt", HEAD)])
        fixture.head = NEW_HEAD
        fixture.downloads.clear()
        changed = await self.collect(fixture)
        self.assertEqual(fixture.downloads, [(name, NEW_HEAD) for name in fixture.files])
        self.assertTrue(all("changed content" in row["lines"] for row in changed["sources"]))

    async def test_head_move_keeps_only_sources_still_required_by_the_fresh_manifest(self):
        fixture = GitHubFixture(2)
        fixture.modified.add("source-00.txt")
        await self.collect(fixture)
        fixture.head = NEW_HEAD
        fixture.downloads.clear()
        packet = await self.collect(fixture)
        self.assertEqual(fixture.downloads, [(name, NEW_HEAD) for name in fixture.files])
        self.assertEqual([row["commit"] for row in packet["sources"]], [NEW_HEAD, BASE, NEW_HEAD])

    async def test_corrupt_expired_and_foreign_chat_checkpoints_are_not_reused(self):
        fixture = GitHubFixture(3)
        pristine = await self.collect(fixture)
        first, second, third = [fingerprint((REPO, name, HEAD)) for name in fixture.files]
        row = self.store.rows("SELECT encrypted FROM final_review_sources WHERE source=?", (first,))[0]
        value = json.loads(self.store.cipher.decrypt(row["encrypted"].encode()))
        value[1] = "damaged text"
        self.store.execute("UPDATE final_review_sources SET encrypted=? WHERE source=?",
                           (self.store.cipher.encrypt(json.dumps(value).encode()).decode(), first))
        self.store.execute("UPDATE final_review_sources SET updated=0 WHERE source=?", (second,))
        self.store.execute("UPDATE final_review_sources SET encrypted='broken ciphertext' WHERE source=?", (third,))
        fixture.downloads.clear()
        self.assertEqual(await self.collect(fixture), pristine)
        self.assertEqual(len(fixture.downloads), 3)
        fixture.downloads.clear()
        other = self.store.new_conversation()
        self.assertEqual(await self.collect(fixture, cid=other), pristine)
        self.assertEqual(len(fixture.downloads), 3)

    async def test_cached_sources_still_require_repository_contents_permission(self):
        fixture = GitHubFixture(1)
        await self.collect(fixture)
        fixture.denied = True
        fixture.downloads.clear()
        with self.assertRaisesRegex(ValueError, "HTTP 403"):
            await self.collect(fixture)
        self.assertEqual(fixture.probes, [HEAD])
        self.assertEqual(fixture.downloads, [("source-00.txt", HEAD)])

    async def test_abrupt_process_exit_during_write_preserves_last_committed_source(self):
        fixture = GitHubFixture(2)
        packet = await self.collect(fixture)
        child = """
import os, sys
from app.store import Store
store = Store(sys.argv[1])
store.db.execute("BEGIN IMMEDIATE")
store.db.execute("UPDATE final_review_sources SET encrypted='uncommitted'")
os._exit(71)
"""
        proc = await asyncio.to_thread(
            subprocess.run, [sys.executable, "-c", child, self.directory],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=25)
        self.assertEqual(proc.returncode, 71, proc.stderr)
        self.reopen()
        fixture.downloads.clear()
        self.assertEqual(await self.collect(fixture), packet)
        self.assertEqual(fixture.downloads, [])

    async def test_concurrent_resume_reuses_saved_prefix_and_commits_consistent_sources(self):
        fixture = GitHubFixture(3)

        async def suspend(name):
            return 503 if name == "source-01.txt" else None

        fixture.before_download = suspend
        with self.assertRaisesRegex(ValueError, "HTTP 503"):
            await self.collect(fixture)
        fixture.downloads.clear()
        barrier = asyncio.Event()
        pending = 0

        async def race(name):
            nonlocal pending
            if name == "source-01.txt":
                pending += 1
                if pending == 2:
                    barrier.set()
                await barrier.wait()

        fixture.before_download = race
        other = Store(self.directory)
        self.addCleanup(other.db.close)
        first, second = await asyncio.wait_for(asyncio.gather(
            self.collect(fixture), self.collect(fixture, store=other)), timeout=15)
        self.assertEqual(first, second)
        self.assertEqual(Counter(fixture.downloads)[("source-00.txt", HEAD)], 0)
        fixture.downloads.clear()
        self.assertEqual(await self.collect(fixture), first)
        self.assertEqual(fixture.downloads, [])
        self.assertEqual(len(self.store.rows("SELECT source FROM final_review_sources")), 3)
