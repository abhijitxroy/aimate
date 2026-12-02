import asyncio
import tempfile
import time
import unittest
from types import SimpleNamespace

from test_app import Store, create_app, fixture_config, FakeBlock
from app.access import issue
from app.access_lease import lease
from app.agent import propose, run_turn
from app.connectors import Services
import httpx


class AccessLeaseTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(self.directory.name)
        self.store.save_config(fixture_config())
        self.grant = issue(self.store, {"name": "Synthetic developer", "role": "developer"})
        self.session = {"token": "synthetic-session", "created": time.time(),
                        "role": "developer", "grant": self.grant["id"]}
        self.sessions = {self.session["token"]: self.session}
        self.check = lease(self.store, self.sessions, self.session)

    def tearDown(self):
        if hasattr(self, "workspaces"):
            self.workspaces.close()
        self.store.db.close()
        self.directory.cleanup()

    def test_revocation_role_change_expiry_and_logout_stop_existing_lease(self):
        self.check()
        for column, value, message in [
            ("role", "viewer", "role changed"), ("revoked", 1, "revoked"),
            ("expires", time.time() - 1, "expired")]:
            self.store.execute(f"UPDATE access_grants SET {column}=? WHERE id=?", (value, self.grant["id"]))
            with self.assertRaisesRegex(ValueError, message):
                self.check()
            self.store.execute("UPDATE access_grants SET role='developer',revoked=0,expires=? WHERE id=?",
                               (time.time() + 1000, self.grant["id"]))
        self.sessions.clear()
        with self.assertRaisesRegex(ValueError, "Session ended"):
            self.check()

    def test_role_downgrade_during_model_call_prevents_following_tool_read(self):
        store, grant = self.store, self.grant
        reads = []
        closed = []

        class Source:
            def __init__(self, config): pass
            async def read(self, *args):
                reads.append(args)
                return {"source": "https://example.test", "data": "private evidence"}
            async def aclose(self): closed.append("source")

        class Stream:
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
            @property
            def text_stream(self):
                async def chunks():
                    if False: yield ""
                return chunks()
            async def get_final_message(self):
                store.execute("UPDATE access_grants SET role='viewer' WHERE id=?", (grant["id"],))
                return SimpleNamespace(content=[FakeBlock(type="tool_use", id="read", name="api_read",
                    input={"service": "github", "path": "/repos/team/repo"})],
                    usage=SimpleNamespace(input_tokens=10, output_tokens=5))

        class AI:
            def __init__(self, config): self.messages = self
            def stream(self, **kwargs): return Stream()
            async def close(self): closed.append("model")

        cid = store.new_conversation()
        async def run():
            return [event async for event in run_turn(store, cid, "Read the repo",
                client_factory=AI, services_factory=Source, model_mode="standard",
                role="developer", access_check=self.check)]
        with self.assertRaisesRegex(ValueError, "role changed"):
            asyncio.run(run())
        self.assertEqual(reads, [])
        self.assertEqual(store.history(cid), [])
        self.assertIn("source", closed)
        self.assertIn("model", closed)

    def test_revocation_during_http_call_blocks_result_and_following_request(self):
        calls = []
        def response(request):
            calls.append(request.url.path)
            self.store.execute("UPDATE access_grants SET revoked=1 WHERE id=?", (self.grant["id"],))
            return httpx.Response(200, json={"private": "should not be forwarded"})

        async def run():
            source = Services(fixture_config(), transport=httpx.MockTransport(response))
            source.access_check = self.check
            try:
                for _ in range(2):
                    with self.assertRaisesRegex(ValueError, "revoked"):
                        await source.read("github", "/repos/team/repo")
            finally:
                await source.aclose()
        asyncio.run(run())
        self.assertEqual(len(calls), 1)

    def test_confirmed_action_rechecks_role_after_preflight(self):
        asyncio.run(self.race_confirmation("preflight"))

    def test_revocation_after_write_submission_records_unknown_without_replay(self):
        asyncio.run(self.race_confirmation("submitted"))

    async def race_confirmation(self, boundary):
        reached, resume = asyncio.Event(), asyncio.Event()
        writes = []

        async def wait_at_boundary():
            reached.set()
            await asyncio.wait_for(resume.wait(), 5)

        async def remote(request):
            writes.append(request.method)
            await wait_at_boundary()
            return httpx.Response(200, json={"id": "synthetic-write"})

        class PausedServices(Services):
            def __init__(self, config):
                super().__init__(config, httpx.MockTransport(remote))

            async def prepare(self, service, operation, payload):
                if boundary == "preflight":
                    await wait_at_boundary()
                return self.plan(service, operation, payload)

        app = create_app(self.store, services_factory=PausedServices)
        self.workspaces = app.state.workspaces
        transport = httpx.ASGITransport(app=app)
        grant_id = self.grant["id"]
        async with (httpx.AsyncClient(transport=transport, base_url="http://testserver") as owner,
                    httpx.AsyncClient(transport=transport, base_url="http://testserver") as developer):
            owner_login = await owner.post("/api/login", json={"password": self.store.password})
            owner_headers = {"X-CSRF-Token": owner_login.json()["csrf"]}
            login = await developer.post("/api/access/login", json={"role": "developer", "code": self.grant["code"]})
            self.assertEqual(login.status_code, 200)
            headers = {"X-CSRF-Token": login.json()["csrf"]}
            personal, _ = app.state.workspaces.select(grant_id)
            personal.save_config(fixture_config())
            config = personal.config()
            conversation = personal.new_conversation()
            card = await propose(personal, config, Services(config), conversation,
                                 {"service": "jira", "operation": "comment_issue",
                                  "payload": {"issue": "DEMO-123", "body": "Reviewed comment"}})
            url = f"/api/actions/{card['id']}/confirm"
            confirmation = asyncio.create_task(developer.post(url, headers=headers))
            try:
                await asyncio.wait_for(reached.wait(), 5)
                if boundary == "preflight":
                    change = await owner.patch(f"/api/access/grants/{grant_id}", headers=owner_headers,
                                               json={"role": "viewer"})
                else:
                    change = await owner.delete(f"/api/access/grants/{grant_id}", headers=owner_headers)
                self.assertEqual(change.status_code, 200)
            finally:
                resume.set()
                result = await asyncio.wait_for(confirmation, 5)
            saved = personal.action(card["id"])
            if boundary == "preflight":
                self.assertEqual(result.status_code, 403)
                self.assertEqual(saved["status"], "pending")
                self.assertEqual(writes, [])
            else:
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()["status"], "unknown")
                self.assertEqual(saved["status"], "unknown")
                replay = await developer.post(url, headers=headers)
                self.assertIn(replay.status_code, (401, 403))
                # Simulate restoring the same grant so the action replay guard is
                # exercised separately from the revoked session check.
                self.store.execute("UPDATE access_grants SET revoked=0 WHERE id=?", (grant_id,))
                relogin = await developer.post("/api/access/login",
                                               json={"role": "developer", "code": self.grant["code"]})
                replay = await developer.post(url, headers={"X-CSRF-Token": relogin.json()["csrf"]})
                self.assertEqual(replay.status_code, 409)
                self.assertEqual(writes, ["POST"])

    def test_jenkins_revocation_during_crumb_fetch_prevents_write(self):
        methods = []

        def response(request):
            methods.append(request.method)
            self.store.execute("UPDATE access_grants SET revoked=1 WHERE id=?", (self.grant["id"],))
            return httpx.Response(200, json={"crumbRequestField": "Jenkins-Crumb", "crumb": "fixture"})

        async def run():
            services = Services(fixture_config(), transport=httpx.MockTransport(response))
            services.access_check = self.check
            try:
                plan = services.plan("jenkins", "build_job", {"job": "team/build"})
                with self.assertRaisesRegex(ValueError, "revoked"):
                    await services.execute(plan)
            finally:
                await services.aclose()

        asyncio.run(run())
        self.assertEqual(methods, ["GET"])
