"""CHAT-02 admission and durable alternative-reply regression tests."""
import asyncio
import json
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import chat_limits
from app.main import create_app
from app.store import Store


class ChatPolicyTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(self.directory.name)
        self.addCleanup(self.store.db.close)
        self.app = create_app(self.store, demo=False)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.csrf(self.client)
        self.cid = self.store.new_conversation()

    def csrf(self, client):
        login = client.post("/api/login", json={"password": self.store.password})
        self.assertEqual(login.status_code, 200)
        client.headers["X-CSRF-Token"] = login.json()["csrf"]

    def save_limits(self, **overrides):
        return self.client.put("/api/admin/chat-limits", json={**chat_limits.DEFAULTS, **overrides})

    def test_limits_at_boundaries_and_preserved_on_config_save(self):
        self.assertEqual(self.client.get("/api/state").json()["chat_limits"], chat_limits.DEFAULTS)
        self.assertEqual(self.save_limits(parallel=True).status_code, 400)
        self.assertEqual(self.save_limits(question_chars=30001).status_code, 400)
        self.assertEqual(self.save_limits(attachments=1, images=2).status_code, 400)
        self.assertEqual(self.save_limits(question_chars=5, body_bytes=1024, history_turns=0,
                                          attachments=1, images=0).status_code, 200)
        self.store.save_turn(self.cid, [{"role": "user", "content": "Keep my history"}])
        self.assertEqual(self.store.history(self.cid), [])
        self.assertEqual(self.client.put("/api/settings", json={}).status_code, 200)
        self.assertEqual(self.client.get("/api/state").json()["chat_limits"]["question_chars"], 5)
        self.assertEqual(len(self.store.rows("SELECT id FROM turns")), 1)

        async def answer(*args, **kwargs):
            yield {"event": "done"}

        with patch("app.main.run_turn", answer):
            for question, status in (("abcd", 200), ("abcde", 200), ("abcdef", 400)):
                result = self.client.post("/api/chat", json={"conversation": self.cid, "question": question})
                self.assertEqual(result.status_code, status, result.text)
            body = json.dumps({"conversation": self.cid, "question": "abcde"})
            for size, status in ((1023, 200), (1024, 200), (1025, 413)):
                result = self.client.post("/api/chat", content=body.ljust(size))
                self.assertEqual(result.status_code, status, result.text)
            result = self.client.post("/api/chat", json={"conversation": self.cid, "question": "abcde",
                "attachments": [{"name": "one.txt", "size": 1}, {"name": "two.txt", "size": 1}]})
            self.assertEqual(result.status_code, 400)
        with patch.dict("os.environ", {"AIMATE_CHAT_LIMIT_SETTINGS_ENABLED": "0"}):
            self.assertEqual(self.save_limits(parallel=1).status_code, 404)
            self.assertEqual(self.client.get("/api/state").json()["chat_limits"], chat_limits.DEFAULTS)
        self.store.save_config({chat_limits.KEY: {"parallel": 0}})
        self.assertEqual(self.client.get("/api/state").json()["chat_limits"], chat_limits.DEFAULTS)

    def test_alternative_preserves_attachment_original_and_usage_on_replay(self):
        from app.documents import MANIFEST_PREFIX, read, save
        files = [{"name": "notes.txt", "size": 5, "kind": "text", "text": "notes", "notice": ""}]
        manifest = save(self.store, self.cid, files)
        other = save(self.store, self.cid, [{**files[0], "name": "private.txt"}])
        original = [{"role": "user", "content": "Original question" + MANIFEST_PREFIX + json.dumps(manifest)},
                    {"role": "assistant", "content": "Original answer"}]
        self.store.save_turn(self.cid, original, {"usage": {"input_tokens": 3}})
        turn_id = self.store.rows("SELECT id FROM turns")[0]["id"]
        body = {"conversation": self.cid, "regeneration": {"turn_id": turn_id, "id": "a" * 32}}
        calls = []

        async def answer(store, cid, question, **kwargs):
            calls.append(question)
            self.assertEqual(kwargs["role"], "viewer")
            self.assertFalse(kwargs["vault_access"]())
            self.assertFalse(kwargs["local_access"])
            self.assertFalse(store.config()["allow_writes"])
            self.assertEqual(read(store, cid, {"id": manifest[0]["id"]})["text"], "notes")
            with self.assertRaises(ValueError):
                read(store, cid, {"id": other[0]["id"]})
            store.save_turn(cid, [{"role": "assistant", "content": "Alternative"}],
                            {"model": "fixture", "usage": {"input_tokens": 2}})
            yield {"event": "done"}

        with patch("app.main.run_turn", answer):
            result = self.client.post("/api/chat", json=body)
            self.assertIn('"event": "done"', result.text)
            self.assertEqual(self.client.post("/api/chat", json=body).status_code, 409)
            self.assertEqual(self.client.post("/api/chat", json={**body, "question": "override"}).status_code, 400)
        self.assertEqual(calls, [original[0]["content"]])
        turns = self.client.get(f"/api/conversations/{self.cid}").json()["turns"]
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]["messages"], original)
        self.assertEqual(turns[0]["usage"]["usage"]["input_tokens"], 3)
        attempt = turns[0]["usage"]["regenerations"]["a" * 32]
        self.assertEqual((attempt["text"], attempt["status"], attempt["usage"]["usage"]["input_tokens"]), ("Alternative", "saved", 2))
        self.assertEqual(len(self.store.rows("SELECT id FROM documents")), 2)

    def test_interruption_concurrency_and_lost_save_do_not_replay_id(self):
        self.store.save_turn(self.cid, [{"role": "user", "content": "Question"},
                                       {"role": "assistant", "content": "Original"}])
        ident = self.store.rows("SELECT id FROM turns")[0]["id"]

        async def exercise():
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                login = await client.post("/api/login", json={"password": self.store.password})
                client.headers["X-CSRF-Token"] = login.json()["csrf"]
                entered, release = asyncio.Event(), asyncio.Event()
                calls = []

                async def interrupted(store, cid, question, **kwargs):
                    calls.append(question)
                    entered.set()
                    yield {"event": "text", "delta": "Partial"}
                    await release.wait()
                    raise httpx.ReadTimeout("uncertain provider outcome")

                def body(key):
                    return {"conversation": self.cid, "regeneration": {"turn_id": ident, "id": key * 32}}

                with patch("app.main.run_turn", interrupted):
                    running = asyncio.create_task(client.post("/api/chat", json=body("b")))
                    try:
                        await asyncio.wait_for(entered.wait(), 5)
                        self.assertEqual((await client.post("/api/chat", json=body("c"))).status_code, 409)
                    finally:
                        release.set()
                    self.assertIn('"event": "error"', (await running).text)
                    self.assertEqual((await client.post("/api/chat", json=body("b"))).status_code, 409)
                    self.assertEqual(len(calls), 1)

                async def answer(store, cid, question, **kwargs):
                    store.save_turn(cid, [{"role": "assistant", "content": "Alternative"}])
                    yield {"event": "done"}

                with patch("app.main.run_turn", answer), patch("app.reply_regeneration.Regeneration.finish", side_effect=OSError):
                    self.assertIn('"event": "error"', (await client.post("/api/chat", json=body("d"))).text)
                    self.assertEqual((await client.post("/api/chat", json=body("d"))).status_code, 409)
                self.assertTrue((await client.post("/api/logout")).is_success)
                self.assertIn((await client.post("/api/chat", json=body("f"))).status_code, {401, 403})
                rows = self.store.rows("SELECT metadata FROM turn_usage")
                self.assertEqual(set(json.loads(rows[0]["metadata"])["regenerations"]), {"b" * 32, "d" * 32})

        asyncio.run(exercise())
