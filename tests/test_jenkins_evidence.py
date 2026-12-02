import asyncio
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx

from app.connectors import Services
from app.jenkins_evidence import Checkpoints, tools
from app.store import Store


JOB = "team/build"
LOG = {"job": JOB, "build": 12, "kind": "log"}
REPORT = {**LOG, "kind": "report"}
PREFIX = "x" * 23_999
BODY = (PREFIX + "🧪" + "y" * 24_000 + "\nFinished\n").encode()
SUITES = [{"name": f"Suite {i}", "cases": [{"name": "test", "status": "PASSED"}]} for i in range(7)]


def fixture_config(url="https://jenkins.example"):
    return {"jenkins": {"url": url, "token": "fixture-token", "username": "reader",
                        "access": "selected", "jobs": [JOB]}}


class JenkinsFixture:
    def __init__(self):
        self.body = BODY
        self.timestamp = 1733000000000
        self.active = False
        self.invalid_cursor = False
        self.repeat_report_page = False
        self.calls = []

    def response(self, url):
        build = int(re.search(r"/build/([0-9]+)", url.path)[1])
        if url.path.endswith(f"/{build}/api/json"):
            return httpx.Response(200, json={"number": build, "timestamp": self.timestamp, "building": self.active})
        if url.path.endswith("/progressiveText"):
            start = int(url.params["start"])
            self.calls.append((build, "log", start))
            return httpx.Response(200, content=self.body[start:],
                                  headers={"content-type": "text/plain; charset=utf-8",
                                           "x-text-size": str(start - 1 if self.invalid_cursor else len(self.body))})
        start, end = map(int, re.search(r"\{(\d+),(\d+)\}$", url.params["tree"]).groups())
        self.calls.append((build, "report", start))
        rows = SUITES[:5] if self.repeat_report_page else SUITES[start:end]
        return httpx.Response(200, json={"totalCount": len(SUITES), "failCount": 0, "skipCount": 0, "suites": rows})


CHILD = """
import asyncio, json, os, sys
from unittest.mock import patch
from urllib.parse import urlsplit

from app.connectors import Services
from app.jenkins_evidence import Checkpoints
from app.store import Store

directory, cid, action = sys.argv[1:]
store = Store(directory)
if action == "crash-during-write":
    store.db.execute("BEGIN IMMEDIATE")
    store.db.execute("UPDATE jenkins_checkpoints SET encrypted = 'uncommitted'")
    os._exit(71)

config = store.config()
def local_only(url):
    assert urlsplit(url).hostname == "127.0.0.1"
    return url

async def run():
    reader = Checkpoints(store, cid, config, Services(config))
    results = {}
    for kind in ("log", "report"):
        args = {"job": "team/build", "build": 12, "kind": kind}
        if action == "replay-committed-page":
            args["start"] = 0
        results[kind] = await reader.read(args)
    return results

with patch("app.connectors.valid_base", local_only):
    print(json.dumps(asyncio.run(run())), flush=True)
os._exit(0)
"""


class JenkinsCheckpointProcessTests(unittest.TestCase):
    def test_committed_pages_survive_process_exit_and_uncommitted_write_rolls_back(self):
        fixture = JenkinsFixture()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urlsplit(self.path)
                params = {key: val[0] for key, val in parse_qs(parts.query).items()}
                response = fixture.response(httpx.URL("http://localhost" + parts.path, params=params))
                self.send_response(response.status_code)
                for key, value in response.headers.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(response.content)

            def log_message(self, *_):
                pass

        with (tempfile.TemporaryDirectory() as directory,
              ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, ExitStack() as cleanup):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            cleanup.callback(thread.join)
            cleanup.callback(server.shutdown)
            store = Store(directory)
            cid = store.new_conversation()
            store.save_config(fixture_config(f"http://127.0.0.1:{server.server_port}"))
            store.db.close()

            def boot(action="read", code=0):
                env = {**os.environ, "NO_PROXY": "127.0.0.1", "PYTHONIOENCODING": "utf-8"}
                process = subprocess.run(
                    [sys.executable, "-c", CHILD, directory, cid, action],
                    cwd=Path(__file__).resolve().parents[1], env=env, encoding="utf-8",
                    capture_output=True, timeout=30, check=False,
                )
                self.assertEqual(process.returncode, code, process.stderr)
                return json.loads(process.stdout) if code == 0 else None

            first = boot()
            self.assertEqual(first["log"]["data"]["text"], PREFIX)
            self.assertEqual(first["log"]["checkpoint"]["next_start"], len(PREFIX))
            self.assertEqual(first["report"]["checkpoint"]["next_start"], 5)
            boot("crash-during-write", code=71)
            self.assertEqual(boot("replay-committed-page"), first)
            second = boot()
            third = boot()
            self.assertEqual(second["log"]["checkpoint"]["page_start"], len(PREFIX))
            self.assertTrue(third["log"]["checkpoint"]["complete"])
            joined = "".join(run["log"]["data"]["text"] for run in (first, second, third))
            self.assertTrue(joined.encode() == BODY)
            self.assertEqual(second["report"]["data"]["suites"], SUITES[5:])
            self.assertTrue(second["report"]["checkpoint"]["complete"])
            self.assertIsNone(third["report"]["data"])
            self.assertEqual(third["report"]["checkpoint"]["page_starts"], [0, 5])
            self.assertIn((12, "log", 0), fixture.calls[2:])
            store = Store(directory)
            self.assertEqual(store.rows("SELECT count(*) AS n FROM turns")[0]["n"], 0)
            self.assertEqual(store.rows("SELECT count(*) AS n FROM jenkins_checkpoints")[0]["n"], 2)
            store.db.close()


class JenkinsCheckpointTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(directory.name)
        self.addCleanup(self.store.db.close)
        self.store.save_config(fixture_config())
        self.cid = self.store.new_conversation()
        self.fixture = JenkinsFixture()

    def reader(self, store=None, cid=None, handler=None):
        store = store or self.store
        config = store.config()
        transport = httpx.MockTransport(handler or (lambda req: self.fixture.response(req.url)))
        return Checkpoints(store, cid or self.cid, config, Services(config, transport))

    async def test_retry_mismatch_corruption_and_build_reuse(self):
        first = await self.reader().read(LOG)
        with self.assertRaisesRegex(ValueError, "saved page start"):
            await self.reader().read({**LOG, "start": 24_000})
        original = self.fixture.body
        self.fixture.body = b"z" + original[1:]
        with self.assertRaisesRegex(ValueError, "changed at a saved page"):
            await self.reader().read(LOG)
        self.fixture.body = original
        replay = await self.reader().read({**LOG, "start": 0})
        self.assertEqual(first, replay)
        other = await self.reader().read({**LOG, "build": 13})
        self.assertEqual(other["checkpoint"]["page_start"], 0)
        self.fixture.timestamp += 1
        reset = await self.reader().read(LOG)
        self.assertTrue(reset["checkpoint"]["restarted_at_zero"])
        self.assertEqual(reset["checkpoint"]["page_start"], 0)
        self.store.execute("UPDATE jenkins_checkpoints SET encrypted=?", ("corrupt",))
        with self.assertRaisesRegex(ValueError, "could not be verified"):
            await self.reader().read(LOG)

    async def test_cancelled_read_and_concurrent_writers(self):
        await self.reader().read(LOG)
        entered = asyncio.Event()

        async def stalled(req):
            if req.url.path.endswith("/progressiveText") and int(req.url.params["start"]) > 0:
                entered.set()
                await asyncio.Future()
            return self.fixture.response(req.url)

        pending = asyncio.create_task(self.reader(handler=stalled).read(LOG))
        await asyncio.wait_for(entered.wait(), timeout=5)
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await pending

        count = 0
        both_ready = asyncio.Event()
        async def racing(req):
            nonlocal count
            if req.url.path.endswith("/progressiveText") and int(req.url.params["start"]) > 0:
                count += 1
                if count == 2:
                    both_ready.set()
                await both_ready.wait()
            return self.fixture.response(req.url)

        other_store = Store(self.store.directory)
        self.addCleanup(other_store.db.close)
        first, second = await asyncio.wait_for(asyncio.gather(
            self.reader(handler=racing).read(LOG),
            self.reader(store=other_store, handler=racing).read(LOG),
            return_exceptions=True), timeout=5)
        self.assertEqual(sum(isinstance(v, dict) for v in (first, second)), 1)
        failure = next(v for v in (first, second) if isinstance(v, ValueError))
        self.assertIn("checkpoint or connection changed", str(failure))
        final = await self.reader().read(LOG)
        self.assertEqual(final["checkpoint"]["pages_saved"], 3)
        self.assertTrue(final["checkpoint"]["complete"])

    async def test_empty_logs_active_builds_and_repeated_report_page(self):
        self.fixture.active = True
        with self.assertRaisesRegex(ValueError, "completed numbered build"):
            await self.reader().read(LOG)
        self.fixture.active = False
        self.fixture.body = b""
        empty = await self.reader().read(LOG)
        self.assertEqual(empty["data"]["text"], "")
        self.assertTrue(empty["checkpoint"]["complete"])
        self.assertIsNone((await self.reader().read(LOG))["data"])
        self.fixture.invalid_cursor = True
        with self.assertRaisesRegex(ValueError, "verifiable log cursor"):
            await self.reader().read({**LOG, "build": 13})
        self.fixture.repeat_report_page = True
        self.assertEqual((await self.reader().read(REPORT))["checkpoint"]["next_start"], 5)
        with self.assertRaisesRegex(ValueError, "repeated a suite page"):
            await self.reader().read(REPORT)
        self.fixture.repeat_report_page = False
        self.assertTrue((await self.reader().read(REPORT))["checkpoint"]["complete"])

    async def test_partial_and_inconsistent_log_responses_leave_the_cursor_unchanged(self):
        first = await self.reader().read(LOG)
        prefix_end = first["checkpoint"]["next_start"]
        prior = self.store.rows("SELECT encrypted FROM jenkins_checkpoints")

        class InterruptedBody(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b"partial log"
                raise httpx.ReadError("fixture interrupted connection")

        def respond(req):
            response = self.fixture.response(req.url)
            if not req.url.path.endswith("/progressiveText") or int(req.url.params["start"]) == 0:
                return response
            if issue == "status":
                return httpx.Response(206, content=response.content, headers=response.headers)
            if issue == "range":
                response.headers["content-range"] = "bytes 4-12/13"
            elif issue == "cursor":
                response.headers["x-text-size"] = str(len(BODY) + 50)
            elif issue == "stalled":
                return httpx.Response(200, content=b"", headers={
                    "x-more-data": "true", "x-text-size": str(prefix_end)})
            elif issue == "interrupted":
                return httpx.Response(200, stream=InterruptedBody(), headers=response.headers)
            elif issue == "invalid_utf8":
                return httpx.Response(200, content=b"\xe2", headers={
                    "x-text-size": str(prefix_end + 1)})
            return response

        for issue in ("status", "range", "cursor", "stalled", "interrupted", "invalid_utf8"):
            with self.subTest(issue=issue), self.assertRaises((ValueError, httpx.ReadError)):
                await self.reader(handler=respond).read(LOG)
            self.assertEqual(self.store.rows("SELECT encrypted FROM jenkins_checkpoints"), prior)
        reader = self.reader()
        resumed = await reader.read(LOG)
        final = await reader.read(LOG)
        self.assertEqual(resumed["checkpoint"]["page_start"], prefix_end)
        self.assertEqual("".join(result["data"]["text"] for result in (first, resumed, final)).encode(), BODY)
        for _ in range(2):
            poll = await reader.read(LOG)
            self.assertTrue(poll["checkpoint"]["complete"])
            self.assertIsNone(poll["data"])

    async def test_report_endpoint_is_limited_to_authorized_checkpoint_reads(self):
        reader = self.reader()
        path = "/job/team/job/build/12/testReport/api/json"
        with self.assertRaises(ValueError):
            await reader.services.read("jenkins", path)
        with self.assertRaisesRegex(ValueError, "bounded Jenkins"):
            await reader.services.read("jenkins", path, {"depth": 10}, jenkins_checkpoint=True)
        self.assertEqual(self.fixture.calls, [])
        self.assertEqual((await reader.read(REPORT))["checkpoint"]["next_start"], 5)

    async def test_scope_switch_and_feature_switch(self):
        await self.reader().read(LOG)
        config = self.store.config()
        config["jenkins"]["token"] = "rotated"
        self.store.save_config(config)
        self.assertTrue((await self.reader().read(LOG))["checkpoint"]["restarted_at_zero"])
        with self.assertRaisesRegex(ValueError, "outside your configured scope"):
            await self.reader().read({**LOG, "job": "other/job"})
        with patch.dict(os.environ, {"AIMATE_JENKINS_CHECKPOINTS_ENABLED": "0"}):
            self.assertEqual(tools(config), [])
            with self.assertRaisesRegex(ValueError, "unavailable"):
                await self.reader().read(LOG)
        self.assertEqual(tools({**config, "_private": True}), [])
        self.assertEqual(tools({**config, "_public_showcase": True}), [])

    async def test_chat_tool_commits_before_source_event(self):
        from app.agent import run_turn
        from test_app import FakeAI, FakeBlock, FakeStream, fixture_config as ai_fixture_config

        config = {**ai_fixture_config(), **fixture_config()}
        self.store.save_config(config)

        class FirstCall(FakeStream):
            async def get_final_message(self):
                message = await super().get_final_message()
                message.content = [FakeBlock(type="tool_use", id="jenkins1",
                                             name="read_jenkins_build_evidence", input=LOG)]
                return message

        class Provider(FakeAI):
            def stream(provider, **kwargs):
                self.assertIn("read_jenkins_build_evidence", {tool["name"] for tool in kwargs["tools"]})
                return FirstCall(0)

        transport = httpx.MockTransport(lambda req: self.fixture.response(req.url))
        stream = run_turn(self.store, self.cid, "Read the full Jenkins log for team/build #12.",
                          model_mode="standard", client_factory=Provider,
                          services_factory=lambda cfg: Services(cfg, transport))
        try:
            async for event in stream:
                if event["event"] == "source" and event["url"].endswith("/progressiveText"):
                    row = self.store.rows("SELECT encrypted FROM jenkins_checkpoints WHERE conversation=?", (self.cid,))
                    self.assertEqual(len(row), 1)
                    self.assertEqual(self.store.history(self.cid), [])
                    break
            else:
                self.fail("The chat did not read from the Jenkins checkpoint tool")
        finally:
            await stream.aclose()
