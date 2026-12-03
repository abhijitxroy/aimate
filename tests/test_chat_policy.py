"""CHAT-02 admission and durable alternative-reply regression tests."""
import asyncio
from contextlib import asynccontextmanager, contextmanager, ExitStack
import json
import tempfile
import unittest
from types import SimpleNamespace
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
        from app.reply_regeneration import Capture
        Capture(self.store, self.cid, {}, "Original question", manifest, files, [], [], [], "Original question").save_turn(
            self.cid, original, {"usage": {"input_tokens": 3}})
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

    def save_replayable_text_turn(self, question, answer):
        from app.reply_regeneration import Capture

        Capture(self.store, self.cid, {}, question, [], [], [], [], [], question).save_turn(self.cid,
            [{"role": "user", "content": question}, {"role": "assistant", "content": answer}])

    def test_interruption_concurrency_and_lost_save_do_not_replay_id(self):
        self.save_replayable_text_turn("Question", "Original")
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

    def test_saved_chat_mutation_and_regeneration_share_the_dispatch_lock(self):
        from app.reply_regeneration import Regeneration

        dispatches = []

        class Provider:
            def __init__(self, config):
                self.messages = self

            @asynccontextmanager
            async def stream(self, **payload):
                dispatches.append(payload["messages"][-1]["content"])

                async def text():
                    yield "Alternative"

                async def final():
                    from anthropic.types import TextBlock
                    return SimpleNamespace(content=[TextBlock(type="text", text="Alternative")],
                                           usage={"input_tokens": 2, "output_tokens": 1})

                yield SimpleNamespace(text_stream=text(), get_final_message=final)

            async def close(self):
                pass

        second_store = Store(self.directory.name)
        self.addCleanup(second_store.db.close)
        self.store.save_config({"ai": {"provider": "anthropic", "model": "fixture"}})
        with TestClient(create_app(self.store, client_factory=Provider, services_factory=lambda _: None,
                                   demo=False)) as replay_client, \
                TestClient(create_app(second_store, demo=False)) as mutation_client:
            self.csrf(replay_client)
            self.csrf(mutation_client)
            claim = Regeneration.claim

            for operation in ("delete", "edit"):
                for replay_wins in (False, True):
                    with self.subTest(operation=operation, replay_wins=replay_wins):
                        self.cid = self.store.new_conversation()
                        self.save_replayable_text_turn("Original prompt", "Original answer")
                        turn_id = self.store.rows("SELECT id FROM turns WHERE conversation=?", (self.cid,))[0]["id"]
                        path = f"/api/conversations/{self.cid}"
                        dispatches.clear()

                        def mutate():
                            if operation == "delete":
                                return mutation_client.delete(path)
                            return mutation_client.post(f"{path}/edit", json={"turn_id": turn_id, "question": "Edited"})

                        def arrange_order(regeneration):
                            # The immutable input has already been loaded. Pause at
                            # the claim boundary, before any provider dispatch.
                            if replay_wins:
                                claim(regeneration)
                            result = mutate()
                            self.assertEqual(result.status_code, 409 if replay_wins else 200)
                            self.assertEqual(dispatches, [])
                            if not replay_wins:
                                claim(regeneration)

                        with patch.object(Regeneration, "claim", arrange_order):
                            response = replay_client.post("/api/chat", json={"conversation": self.cid,
                                "regeneration": {"turn_id": turn_id, "id": "a" * 32}, "model_mode": "standard"})
                        if replay_wins:
                            self.assertIn('"event": "done"', response.text)
                            self.assertEqual(dispatches, ["Original prompt"])
                            self.assertEqual(mutate().status_code, 200)
                        else:
                            self.assertEqual(response.status_code, 409)
                            self.assertEqual(dispatches, [])

    def test_replay_attachment_preflight_and_literal_prompt_limit(self):
        from app.documents import MANIFEST_PREFIX, save
        from app.reply_regeneration import Capture, REPLAY_KEY

        prompt = "Explain this literal quote" + MANIFEST_PREFIX + "example"
        document = {"name": "notes.txt", "size": 5, "kind": "text", "text": "notes", "notice": ""}
        manifest = save(self.store, self.cid, [document])
        capture = Capture(self.store, self.cid, {}, prompt, manifest, [document], [], [], [], prompt)
        capture.save_turn(self.cid, [{"role": "user", "content": prompt}, {"role": "assistant", "content": "Answer"}])
        row = self.store.rows("SELECT * FROM turn_usage")[0]
        request = {"conversation": self.cid, "regeneration": {"turn_id": row["turn"], "id": "e" * 32}}
        def send():
            return self.client.post("/api/chat", json=request)
        document_id = manifest[0]["id"]
        with patch("app.main.run_turn") as dispatch:
            self.assertEqual(self.save_limits(question_chars=30).status_code, 200)
            self.assertEqual(send().status_code, 400)
            self.assertEqual(self.save_limits().status_code, 200)
            original = self.store.rows("SELECT encrypted FROM documents WHERE id=?", (document_id,))[0]["encrypted"]
            for value in ("invalid ciphertext", self.store.cipher.encrypt(b"changed").decode()):
                self.store.execute("UPDATE documents SET encrypted=? WHERE id=?", (value, document_id))
                self.assertEqual(send().status_code, 409)
            other = self.store.new_conversation()
            self.store.execute("UPDATE documents SET encrypted=?, conversation=? WHERE id=?", (original, other, document_id))
            self.assertEqual(send().status_code, 409)
            self.assertEqual(self.client.post("/api/chat", json={**request, "conversation": other}).status_code, 404)
            self.store.execute("UPDATE documents SET conversation=? WHERE id=?", (self.cid, document_id))
            metadata = json.loads(row["metadata"])
            metadata[REPLAY_KEY]["manifest"].append(manifest[0])
            self.store.execute("UPDATE turn_usage SET metadata=? WHERE turn=?", (json.dumps(metadata), row["turn"]))
            self.assertEqual(send().status_code, 409)
            self.store.execute("UPDATE turn_usage SET metadata=? WHERE turn=?", (row["metadata"], row["turn"]))
            self.store.execute("DELETE FROM documents WHERE id=?", (document_id,))
            self.assertEqual(send().status_code, 409)
            self.store.execute("UPDATE turn_usage SET metadata=? WHERE turn=?", (json.dumps({"attachments": [document]}), row["turn"]))
            self.assertEqual(send().status_code, 409)
            dispatch.assert_not_called()

    def test_ordinary_chat_and_deletion_serialize_at_provider_dispatch(self):
        from app.conversation_lifecycle import hold

        dispatches = []

        class Provider:
            def __init__(self, config):
                self.messages = self

            @asynccontextmanager
            async def stream(self, **payload):
                prompt = payload["messages"][-1]["content"]
                dispatches.append(prompt)
                assert_delete_blocked()

                async def text():
                    yield "Answer"
                    assert_delete_blocked()
                    if prompt == "Failing prompt":
                        raise RuntimeError("Fixture provider failed")

                async def final():
                    from anthropic.types import TextBlock
                    return SimpleNamespace(content=[TextBlock(type="text", text="Answer")],
                                           usage={"input_tokens": 2, "output_tokens": 1})

                yield SimpleNamespace(text_stream=text(), get_final_message=final)

            async def close(self):
                pass

        second_store = Store(self.directory.name)
        self.addCleanup(second_store.db.close)
        self.store.save_config({"ai": {"provider": "anthropic", "model": "fixture"}})
        with TestClient(create_app(self.store, client_factory=Provider, services_factory=lambda _: None,
                                   demo=False)) as chat_client, \
                TestClient(create_app(second_store, demo=False)) as mutation_client:
            self.csrf(chat_client)
            self.csrf(mutation_client)

            def mutate():
                return mutation_client.delete(f"/api/conversations/{self.cid}")

            def assert_delete_blocked():
                self.assertEqual(mutate().status_code, 409)

            @contextmanager
            def delete_before_lock(store, cid):
                if store.db is self.store.db:
                    # The first conversation lookup passed before this deletion.
                    self.assertEqual(mutate().status_code, 200)
                with hold(store, cid):
                    yield

            body = {"conversation": self.cid, "question": "Ordinary prompt", "model_mode": "standard"}
            with patch("app.main.hold_conversation", delete_before_lock):
                self.assertEqual(chat_client.post("/api/chat", json=body).status_code, 400)
            self.assertEqual(dispatches, [])

            self.cid = self.store.new_conversation()
            body["conversation"] = self.cid
            with patch("app.documents.save", side_effect=ValueError("Input setup failed")):
                self.assertEqual(chat_client.post("/api/chat", json=body).status_code, 400)
            self.assertEqual(dispatches, [])
            result = chat_client.post("/api/chat", json=body)
            self.assertIn('"event": "done"', result.text)
            self.assertEqual(dispatches, ["Ordinary prompt"])
            self.assertEqual(mutate().status_code, 200)

            self.cid = self.store.new_conversation()
            body.update(conversation=self.cid, question="Failing prompt")
            self.assertIn('"event": "error"', chat_client.post("/api/chat", json=body).text)
            self.assertEqual(dispatches, ["Ordinary prompt", "Failing prompt"])
            self.assertEqual(mutate().status_code, 200)

    def test_chat_response_releases_resources_when_stream_is_cancelled_before_iteration(self):
        from app.main import ChatResponse, StreamingResponse

        resources = ExitStack()
        released = []
        resources.callback(released.append, True)

        async def events():
            self.fail("The cancelled response must not start the stream")
            yield

        response = ChatResponse(events(), resources)
        with patch.object(StreamingResponse, "__call__", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(response({}, None, None))
        self.assertEqual(released, [True])

    def test_metered_regeneration_commits_counters_once_and_retries_failed_transaction(self):
        from app.reply_regeneration import Regeneration
        from app.usage_meter import Call, record

        self.save_replayable_text_turn("Question", "Original")
        turn = self.store.rows("SELECT id FROM turns")[0]["id"]
        replay = Regeneration(self.store, self.cid, {"turn_id": turn, "id": "d" * 32})
        response = {"model": "fixture", "usage": {"input_tokens": 5, "output_tokens": 7}}

        def interrupted(*args):
            record(*args)
            raise OSError("interrupted before ledger transaction committed")

        with Call(replay, replay.config(), "fixture", "Reply regeneration") as call:
            with patch("app.usage_meter.record", interrupted), self.assertRaises(OSError):
                call.complete(response)
            self.assertEqual(self.store.rows("SELECT * FROM usage_events"), [])
            self.assertEqual(self.store.rows("SELECT status FROM usage_calls")[0]["status"], "incomplete")
            call.complete(response)
            reopened = Regeneration(self.store, self.cid, {"turn_id": turn, "id": "d" * 32})
            another = Call(reopened, reopened.config(), "fixture", "Reply regeneration")
            self.assertEqual(another.ident, call.ident)
            another.complete(response)
            self.assertEqual(len(self.store.rows("SELECT id FROM usage_events")), 1)
        with Call(replay, replay.config(), "fixture", "Reply regeneration") as distinct:
            distinct.complete(response)
        self.assertEqual(len(self.store.rows("SELECT id FROM usage_events")), 2)
        self.assertEqual({row["status"] for row in self.store.rows("SELECT status FROM usage_calls")}, {"reported"})

    def test_corrupt_or_missing_image_is_rejected_before_dispatch(self):
        import base64
        from io import BytesIO
        from PIL import Image

        raw = BytesIO()
        Image.new("RGB", (2, 2)).save(raw, "PNG")

        async def answer(store, cid, question, **options):
            self.assertEqual(len(options["images"]), 1)
            store.save_turn(cid, [{"role": "user", "content": question}, {"role": "assistant", "content": "Answer"}])
            yield {"event": "done"}

        with patch("app.main.run_turn", answer):
            response = self.client.post("/api/chat", json={"conversation": self.cid, "question": "Original",
                "images": [{"name": "tiny.png", "data": base64.b64encode(raw.getvalue()).decode()}]})
            self.assertIn('"event": "done"', response.text)
            turn = self.store.rows("SELECT id FROM turns")[0]["id"]
        stored = self.store.rows("SELECT encrypted FROM attachment_previews WHERE turn=?", (turn,))[0]["encrypted"]
        for preview in ("bad Fernet token", self.store.cipher.encrypt(b"[]").decode()):
            self.store.execute("UPDATE attachment_previews SET encrypted=? WHERE turn=?", (preview, turn))
            with patch("app.main.run_turn") as dispatch:
                response = self.client.post("/api/chat", json={"conversation": self.cid,
                    "regeneration": {"turn_id": turn, "id": "3" * 32}})
                self.assertEqual(response.status_code, 409)
                dispatch.assert_not_called()
        self.store.execute("UPDATE attachment_previews SET encrypted=? WHERE turn=?", (stored, turn))
        result = self.client.get(f"/api/conversations/{self.cid}").json()["turns"][0]
        self.assertNotIn("edit_data", result["attachment_previews"][0])
        self.assertNotIn("_reply_input", result["usage"])

    def test_ledger_survives_failed_completion_and_distinct_attempt_can_dispatch(self):
        from app.usage_meter import Call

        self.save_replayable_text_turn("Original", "Answer")
        turn = self.store.rows("SELECT id FROM turns")[0]["id"]
        calls = []

        async def answer(store, cid, question, **kwargs):
            with Call(store, store.config(), "fixture", "Reply regeneration") as call:
                calls.append(call.ident)
                call.complete({"usage": {"input_tokens": 2, "output_tokens": 3}})
            store.save_turn(cid, [{"role": "assistant", "content": "Alternative"}])
            yield {"event": "done"}

        def request(ident):
            return self.client.post("/api/chat", json={"conversation": self.cid,
                "regeneration": {"turn_id": turn, "id": ident * 32}})

        with patch("app.main.run_turn", answer):
            with patch("app.reply_regeneration.Regeneration.finish", side_effect=OSError):
                self.assertIn('"event": "error"', request("7").text)
            self.assertEqual(request("7").status_code, 409)
            self.assertIn('"event": "done"', request("8").text)
        self.assertEqual(len(set(calls)), 2)
        self.assertEqual(len(self.store.rows("SELECT * FROM usage_events")), 2)
        self.assertEqual(len(self.store.rows("SELECT * FROM turns")), 1)


    def test_concurrent_store_instances_complete_same_usage_reservation_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from app.reply_regeneration import Regeneration
        from app.usage_meter import Call

        self.save_replayable_text_turn("Question", "Answer")
        turn = self.store.rows("SELECT id FROM turns")[0]["id"]
        other_store = Store(self.directory.name)
        self.addCleanup(other_store.db.close)
        request = {"turn_id": turn, "id": "f" * 32}
        first, second = (Regeneration(store, self.cid, request) for store in (self.store, other_store))
        response = {"usage": {"input_tokens": 5, "output_tokens": 7}}
        with Call(first, first.config(), "fixture", "Reply regeneration") as reservation:
            duplicate = Call(second, second.config(), "fixture", "Reply regeneration")
            self.assertEqual(reservation.ident, duplicate.ident)
            with ThreadPoolExecutor(2) as workers:
                list(workers.map(lambda call: call.complete(response), (reservation, duplicate)))
        self.assertEqual(len(self.store.rows("SELECT id FROM usage_events")), 1)
        self.assertEqual(self.store.rows("SELECT status FROM usage_calls")[0]["status"], "reported")


    def test_replay_tool_scope_cannot_expand_after_settings_change(self):
        from app.agent import tools_for

        self.save_replayable_text_turn("Question", "Answer")
        from app.reply_regeneration import Regeneration
        turn_id = self.store.rows("SELECT id FROM turns")[0]["id"]
        replay = Regeneration(self.store, self.cid, {"turn_id": turn_id, "id": "4" * 32})
        config = {**replay.config(), "_role": "admin", "_local_access": True,
                  "_vault_ai_access": True, "allow_writes": True}
        self.assertEqual({tool["name"] for tool in tools_for(config)}, {"read_attachment"})
